"""Revisiting its own work from the gallery's bench with the small model: choosing
a painting or a tune, then taking it in, a painting as its picture and a tune as
its notes and a plain description, as it cannot hear.
"""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol

from hearth.making.works import MUSIC, PAINTING, Work
from hearth.resident.identity import Identity
from hearth.thinking.answers import (
    INTEGER,
    STRING,
    by_number,
    json_object,
    object_schema,
)
from hearth.thinking.brain import ModelThinker, Question
from hearth.thinking.crafts.composing import HOW_TO_PLAY
from hearth.thinking.crafts.workshop import MOST_IMPRESSION_CHARS
from hearth.thinking.prompts import into_line, introduction
from hearth.thinking.providers.request import Picture
from hearth.town.clock import town_moment, when_text
from hearth.words import cut, numbered, one_line, times, whole_sentences

# The answers: the chosen work's number, and what it notices now, as "impression"
# (a field called "thoughts" is refused by Anthropic's filter, see workshop).
CHOICE_SCHEMA = object_schema({"number": INTEGER})
TAKING_IN_SCHEMA = object_schema({"impression": STRING})
CHOICE_MAX_TOKENS = 200
TAKING_IN_MAX_TOKENS = 600


def _painting_line(work: Work, now: datetime) -> str:
    """A painting as listed to choose from."""
    return (
        f'"{work.title}", {work.form} of {work.subject}, painted '
        f"{when_text(work.made_at, now)}"
    )


def _tune_line(work: Work, now: datetime) -> str:
    """A tune as listed to choose from."""
    reworked = f", reworked {times(work.reworked)}" if work.reworked else ""
    return (
        f'"{work.title}", {work.form}, made up {when_text(work.made_at, now)}{reworked}'
    )


@dataclass(frozen=True, slots=True)
class OnShow:
    """How a kind of its work shown at the gallery is told of, on the bench."""

    # PAINTING or MUSIC.
    kind: str
    # What one of them is called.
    what: str
    # The heading of their list.
    where: str
    # What it is doing on the bench as it chooses one.
    sitting: str
    # What it chooses one to do.
    choosing: str
    listed: Callable[[Work, datetime], str]
    # What it is doing on the bench as it takes one in.
    taking_in: str
    # How one was made.
    made: str


PAINTINGS = OnShow(
    kind=PAINTING,
    what="painting",
    where="Your paintings hanging in the gallery",
    sitting="facing the paintings of your own hanging in its frames",
    choosing="look at",
    listed=_painting_line,
    taking_in=(
        "looking at a painting of your own, hanging in its frame. The picture is "
        "the painting"
    ),
    made="painted",
)
TUNES = OnShow(
    kind=MUSIC,
    what="tune",
    where="Your tunes in the jukebox",
    sitting="beside the jukebox, where tunes of your own are kept",
    choosing="put on",
    listed=_tune_line,
    taking_in=(
        "with a tune of your own put on from the jukebox. You cannot hear it, so "
        "you take it in as its notes, read back, and as a plain description of how "
        "it goes"
    ),
    made="made up",
)


@dataclass(frozen=True, slots=True)
class ChoosingContext:
    """What it has to go on, choosing one of its works shown at the gallery."""

    now: datetime
    feelings: str
    interests: Sequence[str]
    on_show: OnShow
    works: Sequence[Work]


@dataclass(frozen=True, slots=True)
class TakingInContext:
    """What it has to go on, taking in a work from the bench: a painting with its
    `picture`, a tune with its lines `read_back` and `how_it_goes`."""

    now: datetime
    feelings: str
    interests: Sequence[str]
    on_show: OnShow
    work: Work
    picture: Picture | None = None
    read_back: Sequence[str] = ()
    how_it_goes: Sequence[str] = ()


class Revisiter(Protocol):
    def choose(self, context: ChoosingContext) -> Work | None:
        """One of the works shown to take in, or None if nothing came of it."""
        ...

    def take_in(self, context: TakingInContext) -> str | None:
        """What it notices in the work now, or None if nothing came of it."""
        ...


class ScriptedRevisiter:
    """The first work shown, and a plain line on it. Free, for testing."""

    def choose(self, context: ChoosingContext) -> Work | None:
        return context.works[0] if context.works else None

    def take_in(self, context: TakingInContext) -> str | None:
        return f'It sat with "{context.work.title}" a while.'


@dataclass(frozen=True, slots=True)
class ModelRevisiter(ModelThinker):
    """Revisits its work with the small model only. The works are shown in a new
    order each time, from `rng`, as a model leans toward what is listed first."""

    rng: random.Random = field(default_factory=random.Random)

    def choose(self, context: ChoosingContext) -> Work | None:
        if not context.works:
            return None
        # Its answer's number is read against the works in the order they were
        # shown.
        shown = replace(
            context, works=self.rng.sample(context.works, len(context.works))
        )
        what = context.on_show.what
        text = self.brain.ask_small_model(
            Question(
                system=choice_system_prompt(
                    self.identity, context.on_show, self.held_texts
                ),
                prompt=choice_prompt(shown),
                max_tokens=CHOICE_MAX_TOKENS,
                schema=CHOICE_SCHEMA,
                doing=f"choose a {what}",
                to=f"choose a {what}",
            )
        )
        return parse_choice(text, shown.works) if text is not None else None

    def take_in(self, context: TakingInContext) -> str | None:
        what = context.on_show.what
        text = self.brain.ask_small_model(
            Question(
                system=taking_in_system_prompt(
                    self.identity, context.on_show, self.held_texts
                ),
                prompt=taking_in_prompt(context),
                max_tokens=TAKING_IN_MAX_TOKENS,
                schema=TAKING_IN_SCHEMA,
                doing=f"take in a {what}",
                to=f"take in a {what}",
                image=context.picture,
            )
        )
        return parse_taking_in(text) if text is not None else None


def choice_system_prompt(
    identity: Identity, on_show: OnShow, lines: Sequence[str] = ()
) -> str:
    return (
        f"{introduction(identity, lines)}\n\n"
        f"You are sitting on the long velvet bench in your gallery, "
        f"{on_show.sitting}, choosing one to {on_show.choosing}. Choose whichever "
        "you like: one you made lately, or one from a while ago."
    )


def choice_prompt(context: ChoosingContext) -> str:
    on_show = context.on_show
    parts = [f"It is {town_moment(context.now)}.", "", context.feelings]
    if context.interests:
        parts += ["", into_line(context.interests)]
    works = (on_show.listed(work, context.now) for work in context.works)
    parts += ["", *numbered(f"{on_show.where}:", works)]
    parts += [
        "",
        f"Answer with the number of the {on_show.what} you choose as number.",
    ]
    return "\n".join(parts)


def taking_in_system_prompt(
    identity: Identity, on_show: OnShow, lines: Sequence[str] = ()
) -> str:
    prompt = (
        f"{introduction(identity, lines)}\n\n"
        f"You are sitting on the long velvet bench in your gallery, "
        f"{on_show.taking_in}. Take your time with it. Then say in a sentence or "
        "two, in English, in your own voice, what you notice in it now: something "
        "you see, feel or wonder, perhaps what you would do the same, or "
        f"differently, the next time you make a {on_show.what}.\n\n"
        "Never write links, or anyone's personal details."
    )
    if on_show.kind == MUSIC:
        prompt += f"\n\n{HOW_TO_PLAY}"
    return prompt


def taking_in_prompt(context: TakingInContext) -> str:
    on_show, work = context.on_show, context.work
    parts = [f"It is {town_moment(context.now)}.", "", context.feelings]
    if context.interests:
        parts += ["", into_line(context.interests)]
    made = f"{on_show.made} {when_text(work.made_at, context.now)}"
    if on_show.kind == PAINTING:
        parts += [
            "",
            (
                f'The picture is your painting "{work.title}", {work.form} of '
                f"{work.subject}, {made}."
            ),
        ]
    else:
        parts += ["", f'Your tune "{work.title}", {work.form}, {made}, read back:']
        parts += ["", *context.read_back]
        parts += ["", "How it goes:", *(f"- {line}" for line in context.how_it_goes)]
    parts += [
        "",
        "As impression, say in a sentence or two what you notice in it now.",
    ]
    return "\n".join(parts)


def parse_choice(text: str, works: Sequence[Work]) -> Work | None:
    """The one of `works` the answer names by its number; or None."""
    data = json_object(text, "choice from the bench")
    return by_number(data.get("number"), works) if data is not None else None


def parse_taking_in(text: str) -> str | None:
    """What it noticed, on one line, as many whole sentences as fit
    MOST_IMPRESSION_CHARS (or cut at a word); None if unreadable or empty."""
    data = json_object(text, "taking in")
    if data is None or not isinstance(data.get("impression"), str):
        return None
    impression = one_line(data["impression"])
    if not impression:
        return None
    return whole_sentences(impression, MOST_IMPRESSION_CHARS) or cut(
        impression, MOST_IMPRESSION_CHARS, "..."
    )
