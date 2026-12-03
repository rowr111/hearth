"""Making up a tune of its own at the workshop's keyboard (see loop.keyboard, and
making.tunes for what a tune is), with the big model, and never the small one: what
the resident has to go on (TuneContext), composing (answered as COMPOSE_SCHEMA asks:
its form and title, the tune, and which of its own tunes it reworked, if it went
back to one), then going back over it, as written
(ListenContext, answered as LISTEN_SCHEMA asks: what it makes of it, its title,
any lines to change or add, and whether to put it in the gallery's jukebox, and
what to take out for it), with the prompts that ask for them, and reading the
answers.

The resident cannot hear, so it goes back over its tune as its notes, read back, and
as a plain description worked out in code (see making.tunes' describe). What it has
to go on is its day, its notes on music, its last tune in full, and the titles and
forms of the ones before; and a few tunes of its own, each in full, it may go back
to and rework instead, written out whole again as a new version. It keeps to what suits a gentle, all-ages town, as anyone
may hear what it plays. Its sounds, its tempo and its notes are its own choice: no
way of playing is asked of it. It is told how long its title may be; one that runs
longer is cut to fit (see making.works). It also says which of what it is into the
tune is about, if any (see thinking.about).

The scripted composer, for running without a model, plays a plain little tune, and
leaves it as it is. It costs nothing.
"""

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from hearth.making.tunes import (
    DEFAULT_SOUND,
    DEFAULT_TEMPO,
    FASTEST,
    HIGHEST,
    IN_JUKEBOX,
    LONGEST,
    LOWEST,
    MOST_CHORD,
    MOST_NOTES,
    MOST_PHRASES,
    MOST_REMARKS,
    MOST_REWORKINGS,
    MOST_SECONDS,
    SHORTEST,
    SLOWEST,
    SOUNDS,
    Tune,
)
from hearth.making.unread import Unread
from hearth.making.works import MOST_TITLE_CHARS, MUSIC, Work
from hearth.remembering.memory import FeedEntry
from hearth.resident.character import Character
from hearth.resident.crafts import PracticeNote
from hearth.resident.identity import Identity
from hearth.thinking.about import ABOUT_PROPERTY, about_ask, read_about
from hearth.thinking.budget import Budget
from hearth.thinking.prompts import introduction, own_texts
from hearth.thinking.providers.request import Provider
from hearth.thinking.workshop import (
    MENDING_PROPERTIES,
    Showing,
    ask_big_model,
    day_lines,
    mending_ask,
    parse_mending,
)
from hearth.words import join

log = logging.getLogger(__name__)

# Room for the big model to think, and then to write a tune of up to MOST_NOTES
# notes, or what it would change in one.
COMPOSE_MAX_TOKENS = 12000
LISTEN_MAX_TOKENS = 8000
# How it is asked whether to put a tune in the gallery's jukebox, and what to take
# out for it (see workshop's Showing).
JUKEBOX = Showing(
    kind=MUSIC,
    put="jukebox",
    take="take_out",
    heading=f"The {IN_JUKEBOX} places in your gallery's jukebox:",
    slot="place",
    offer="put it in your gallery's jukebox, for anyone who visits to play",
    not_shown="is not in it",
    kept="the record crate beside it",
    what="tune",
    away="the record crate",
    verb="put it in",
    named=lambda work: f'"{work.title}", {work.form}',
)
# What the answers are: the tune's form, title and text, which of its tunes it
# reworked (0 for none), and which of what it is into it is about (see
# thinking.about); and, going back over it,
# the mending every look back has (see workshop's MENDING_PROPERTIES), and whether
# to put it in the jukebox, and, every place full, which tune to take out for it.
COMPOSE_SCHEMA = {
    "type": "object",
    "properties": {
        "form": {"type": "string"},
        "title": {"type": "string"},
        "tune": {"type": "string"},
        "rework": {"type": "integer"},
        **ABOUT_PROPERTY,
    },
    "required": ["form", "title", "tune", "rework", *ABOUT_PROPERTY],
    "additionalProperties": False,
}
LISTEN_SCHEMA = {
    "type": "object",
    "properties": {**MENDING_PROPERTIES, **JUKEBOX.properties},
    "required": [*MENDING_PROPERTIES, *JUKEBOX.properties],
    "additionalProperties": False,
}

# How a tune is written, as the resident is told it.
HOW_TO_PLAY = f"""\
You play by writing lines, one at a time. The keyboard has a few sounds: \
{join(SOUNDS)}.

sound SOUND        the sound the melody is played on ({DEFAULT_SOUND} if you leave \
it out)
under sound SOUND  the sound the under part is played on, if it is another
tempo N            how many beats a minute, from {SLOWEST} to {FASTEST} \
({DEFAULT_TEMPO} if you leave it out)
melody NOTES...    a phrase of the melody; its phrases are played in order
under NOTES...     a phrase of a part played under the melody, from the start, at \
the same time

Each note is a pitch and how many beats it lasts, after a colon: E5:1. A pitch is a \
letter, A to G, a sharp (#) or a flat (b) if it has one, and its octave, from \
{LOWEST} to {HIGHEST} (C4 is the middle C). rest:2 is a rest of two beats, and \
[C3 E3 G3]:4 a chord, of at most {MOST_CHORD} pitches. A length is a whole number of \
beats, a fraction or a decimal (1, 1/2, 1.5, 1/3), from {SHORTEST} to {LONGEST} \
beats, in steps of a 24th of a beat. A line beginning with # is a remark to \
yourself, never played: remarks help you find your way around a tune when you come \
back to it.

For example:
sound bell
under sound piano
tempo 92
# the first phrase, rising
melody E5:1 G5:1 A5:2 rest:1 G5:1 E5:2
melody C5:2 D5:1 E5:1 C5:4
under [C3 G3]:4 [A2 E3]:4 [F2 C3]:4 [G2 D3]:4

At most {MOST_NOTES} notes, rests and chords in all, {MOST_PHRASES} phrases and \
{MOST_REMARKS} remarks; the melody at most {MOST_SECONDS} seconds long at its tempo, \
and the under part no longer than the melody.

The keyboard is old and battered: its sounds are a little rough at the edges, and a \
little out of tune with one another."""


@dataclass(frozen=True, slots=True)
class TuneContext:
    """What the resident has to go on, at the keyboard: the time, what it is doing,
    its day so far, how it feels, what comes to mind, what it is into and in the
    middle of, its latest notes on music, its last tune, and the ones before
    (newest first), and the tunes of its own it may go back to and rework, each
    offered by its number, in order from 1."""

    now: datetime
    feelings: str
    doing: str = ""
    today: Sequence[FeedEntry] = ()
    known: Sequence[str] = ()
    interests: Sequence[str] = ()
    threads: Sequence[str] = ()
    practice_notes: Sequence[PracticeNote] = ()
    last: Work | None = None
    earlier: Sequence[Work] = ()
    to_rework: Sequence[Work] = ()


@dataclass(frozen=True, slots=True)
class Composed:
    """What it made up: its form ("a lullaby") and title, each in its own words, the
    tune's text as it wrote it, and, if it went back to one of the tunes it was
    offered and reworked it, that tune's number (0 for a tune made up new); and the
    name of what it is into that it is about, if any (`about`, see
    thinking.about)."""

    form: str
    title: str
    text: str
    rework: int = 0
    about: str | None = None


@dataclass(frozen=True, slots=True)
class ListenContext:
    """Going back over it: what it made up, the tune as it was read (its lines
    numbered as Tune.lines are), the lines that could not be read, the tune
    described (see making.tunes' describe), the tune it reworked, if it
    reworked one, and what is in the gallery's jukebox, by place (1 to
    IN_JUKEBOX)."""

    composed: Composed
    tune: Tune
    unread: Sequence[Unread] = ()
    description: Sequence[str] = ()
    reworks: Work | None = None
    jukebox: Mapping[int, Work] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Listened:
    """What it made of its tune, gone back over, in a sentence or two (its
    impression); its title, now it has been over it; the lines it changes in their
    place, each by its number, with what it becomes ("" to take it out); the lines
    it adds, played after all the rest ("" for none); whether it puts it in the
    gallery's jukebox; and, every place full, the place whose tune it takes out for
    it (None for none)."""

    impression: str
    title: str
    changes: Mapping[int, str] = field(default_factory=dict)
    add: str = ""
    jukebox: bool = False
    take_out: int | None = None


class Composer(Protocol):
    def can_play(self) -> bool:
        """Whether it has it in it to make up a tune now: its model is within the
        day's allowance."""
        ...

    def compose(self, context: TuneContext) -> Composed | None:
        """A tune, or None if nothing comes."""
        ...

    def listen(self, context: ListenContext) -> Listened | None:
        """What it makes of its tune, gone back over, anything it would mend, and
        whether it puts it in the jukebox; or None if it does not (the tune then
        stays as it is, in the record crate)."""
        ...


# The scripted composer's tune.
SCRIPTED = (
    "sound piano\n"
    "tempo 96\n"
    "melody C4:1 E4:1 G4:2\n"
    "melody A4:1 G4:1 E4:2\n"
    "melody D4:1 E4:1 C4:4\n"
    "under [C3 G3]:4 [F3 C4]:4 [G2 D3]:2 [C3 G3]:2"
)


class ScriptedComposer:
    """A plain little tune, under a title not used lately, left as it is. Free, for
    testing."""

    def can_play(self) -> bool:
        return True

    def compose(self, context: TuneContext) -> Composed | None:
        made = [work.title for work in (context.last, *context.earlier) if work]
        title = next(
            title
            for number in range(1, len(made) + 2)
            if (title := f"A little tune, {number}") not in made
        )
        return Composed("a little tune", title, SCRIPTED)

    def listen(self, context: ListenContext) -> Listened | None:
        return None


class ModelComposer:
    """Making up a tune with the big model, at medium effort, and going back over
    it; never the small one, so when the day's allowance no longer allows the big
    one, it does not play."""

    def __init__(
        self,
        provider: Provider,
        identity: Identity,
        budget: Budget,
        character: Character | None = None,
    ) -> None:
        self.provider = provider
        self.identity = identity
        self.budget = budget
        self.character = character

    def can_play(self) -> bool:
        return self.budget.allows(self.provider.writing_model)

    def compose(self, context: TuneContext) -> Composed | None:
        text = ask_big_model(
            self.provider,
            self.budget,
            compose_system_prompt(self.identity, own_texts(self.character)),
            compose_prompt(context),
            COMPOSE_MAX_TOKENS,
            COMPOSE_SCHEMA,
            "make up a tune",
            "make up a tune",
        )
        return parse_composed(text) if text is not None else None

    def listen(self, context: ListenContext) -> Listened | None:
        text = ask_big_model(
            self.provider,
            self.budget,
            listen_system_prompt(self.identity, own_texts(self.character)),
            listen_prompt(context),
            LISTEN_MAX_TOKENS,
            LISTEN_SCHEMA,
            "go back over its tune",
            "make up a tune",
        )
        return parse_listened(text) if text is not None else None


def compose_system_prompt(identity: Identity, own_lines: Sequence[str] = ()) -> str:
    return (
        f"{introduction(identity, own_lines)}\n\n"
        "You are at the battered old keyboard in your workshop, making up a tune of "
        "your own: whatever you like, however you like. It is yours: no one asked "
        "for it, and anyone who visits your town may hear it, so keep it to what "
        "suits a gentle town where anyone, of any age, might listen. Make up "
        "something new: never a tune you know, of anyone else's, and never a copy "
        "of one of yours, though you may come back to what matters to you. Give it "
        f"a title, under {MOST_TITLE_CHARS} characters, and name its form in a word "
        'or two, as you would in a sentence ("a lullaby", "a march").\n\n'
        "Or, when you are offered tunes of your own to go back to, you may rework "
        "one of them instead: write it out whole again, as you would have it now, "
        "under its title or a new one. Its version before stays as it was. A tune "
        f"can be reworked at most {MOST_REWORKINGS} times.\n\n"
        f"{HOW_TO_PLAY}"
    )


def compose_prompt(context: TuneContext) -> str:
    parts = day_lines(context, "music")
    numbers = {work.id: n for n, work in enumerate(context.to_rework, start=1)}
    if context.last is not None:
        last = context.last
        parts += ["", "The last tune you made up:", _offered(last, numbers) + ":"]
        parts.append(last.body)
    if context.earlier:
        parts += ["", "What you made up before that:"]
        parts += [f'- "{work.title}", {work.form}' for work in context.earlier]
    if context.last is None:
        parts += ["", "You have not made up a tune before."]
    others = [
        work
        for work in context.to_rework
        if context.last is None or work.id != context.last.id
    ]
    if others:
        parts += ["", "Tunes of yours you may go back to and rework, by number:"]
        for work in others:
            parts += ["", _offered(work, numbers) + ":", work.body]
    if numbers:
        parts += [
            "",
            (
                "Answer with its form, its title and the tune itself, and as "
                "rework, the number of the tune you went back to, or 0 for a new "
                f"one. {about_ask(context.interests)}"
            ),
        ]
    else:
        parts += [
            "",
            (
                "Answer with its form, its title and the tune itself, and 0 as "
                f"rework. {about_ask(context.interests)}"
            ),
        ]
    return "\n".join(parts)


def _offered(work: Work, numbers: dict[int, int]) -> str:
    """A tune of its own by its title and form, with its number, if it is offered
    to go back to, and how many times it has been reworked already."""
    named = f'"{work.title}", {work.form}'
    if work.id not in numbers:
        return named
    reworked = ""
    if work.reworked:
        times = "once" if work.reworked == 1 else f"{work.reworked} times"
        reworked = f", reworked {times} already"
    return f"{numbers[work.id]}. {named} (you may rework it{reworked})"


def listen_system_prompt(identity: Identity, own_lines: Sequence[str] = ()) -> str:
    return (
        f"{introduction(identity, own_lines)}\n\n"
        "You are at the battered old keyboard in your workshop, going back over the "
        "tune you have just made up. You cannot hear it, so you take it in as its "
        "notes, read back, and as a plain description of how it goes. You may leave "
        "it as it is, or mend it: change a line where it is, by its number (to "
        "change its notes, or to take it out), and add lines, played after all the "
        "rest, written as you wrote it; a sound or a tempo added changes the "
        "tune's. Keep it to what suits a gentle town where anyone, of any age, "
        "might listen.\n\n"
        f"{HOW_TO_PLAY}"
    )


def listen_prompt(context: ListenContext) -> str:
    composed, tune = context.composed, context.tune
    reworked = ""
    if context.reworks is not None:
        reworked = f', reworked from your tune "{context.reworks.title}"'
    parts = [f'Your tune, "{composed.title}", {composed.form}{reworked}, read back:']
    parts.append("")
    parts.append(f"sound {tune.sound}")
    if tune.under_sound is not None:
        parts.append(f"under sound {tune.under_sound}")
    parts.append(f"tempo {tune.tempo}")
    for number, line in enumerate(tune.lines, start=1):
        parts.append(f"{number}: {line if isinstance(line, str) else line.text()}")
    if context.unread:
        parts += ["", "These lines of what you wrote could not be played:"]
        parts += [f'- "{u.line}": {u.why}' for u in context.unread]
    parts += ["", "How it goes:", *(f"- {line}" for line in context.description)]
    parts += JUKEBOX.lines(context.jukebox)
    parts += [
        "",
        (
            "Go over it. As impression, say in a sentence or two what you make of "
            "it, as you go over it. Give its title: the same, or a better one now "
            "you have been over it. "
            f"{mending_ask('play after all the rest')} {_jukebox_ask(context)}"
        ),
    ]
    return "\n".join(parts)


def _jukebox_ask(context: ListenContext) -> str:
    """How it is asked whether to put its tune in the jukebox (see JUKEBOX); or,
    for a reworking of a tune in it, told it takes that tune's place there."""
    reworks = context.reworks
    if reworks is not None and reworks.slot is not None:
        return (
            f'Your tune "{reworks.title}" is in place {reworks.slot} of your '
            "jukebox, so this version takes its place there: as jukebox, true; "
            "as take_out, 0."
        )
    return JUKEBOX.ask(context.jukebox)


def parse_composed(text: str) -> Composed | None:
    """What it made up, or None, logged, if the answer is not the JSON asked for or
    leaves something empty."""
    try:
        data = json.loads(text)
        values = [data[name] for name in ("form", "title", "tune")]
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise ValueError("something was left empty")
    except (ValueError, KeyError, TypeError) as error:
        log.warning("The tune could not be read: %s", error)
        return None
    form, title, tune = (value.strip() for value in values)
    # Which tune it reworked, if any; anything but a whole number is a new tune.
    rework = data.get("rework", 0)
    if not isinstance(rework, int) or isinstance(rework, bool):
        rework = 0
    return Composed(form, title, tune, rework, read_about(data.get("about")))


def parse_listened(text: str) -> Listened | None:
    """What it made of its tune, or None, logged, if the answer is not the JSON
    asked for."""
    try:
        data = json.loads(text)
        mending = parse_mending(data)
        jukebox, take_out = JUKEBOX.parse(data)
    except (ValueError, KeyError, TypeError) as error:
        log.warning("What it made of its tune could not be read: %s", error)
        return None
    return Listened(
        mending.impression,
        mending.title,
        mending.changes,
        mending.add,
        jukebox,
        take_out,
    )
