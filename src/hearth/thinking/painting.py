"""Painting something of its own at the workshop's easel (see the loop's _paint, and
making.paintings for what a painting is), with the big model, and never the small
one: what the resident has to go on (PaintingContext), painting (answered as
PAINT_SCHEMA asks: its form, title and subject, and the painting), then stepping
back to look at it, painted (LookContext, answered as LOOK_SCHEMA asks: what it
makes of it, its title, any lines to change or add, and whether to hang it in the
gallery, and what to take down for it when every frame is full), with the prompts
that ask for them, and reading the answers. Which frame it goes in is kept to in
code (see the loop).

What it has to go on is its day, its notes on painting, its last painting in full,
the titles and subjects of the ones before, and the subjects resting for now (see
making.paintings' resting), which it is asked to leave be; whether it does is
checked in code, after (see the loop). It keeps to what suits a gentle, all-ages
town, as anyone may see what it paints; the picture is checked after too (see
screening). What it paints, and in what colors, is its own choice: no way of
painting is asked of it. It is told how long its title and subject may be; one that
runs longer is cut to fit (see making.works).

The scripted painter, for running without a model, paints a plain little
landscape, of a subject not resting, and leaves it as it is, hung nowhere. It costs
nothing.
"""

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from hearth.making.paintings import (
    DEFAULT_WIDTH,
    MOST_NOTES,
    MOST_POINTS,
    MOST_SHAPES,
    MOST_SUBJECT_CHARS,
    PICTURE_TYPE,
    SIZE,
    SUBJECT_LIMIT,
    SUBJECTS_COMPARED,
    Painting,
    Unread,
    subject_words,
)
from hearth.making.works import FRAMES, MOST_TITLE_CHARS, Work
from hearth.remembering.memory import FeedEntry
from hearth.resident.character import Character
from hearth.resident.crafts import PracticeNote
from hearth.resident.identity import Identity
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask
from hearth.thinking.prompts import introduction
from hearth.thinking.providers.request import (
    Picture,
    Provider,
    Request,
    Unreachable,
)
from hearth.town.clock import day_number, day_text, to_local, town_moment
from hearth.words import join

log = logging.getLogger(__name__)

# How many of the newest lines of today's feed it is shown.
FEED_LINES = 60
# Room for the big model to think, and then to write a painting of up to
# MOST_SHAPES shapes, or what it would change in one.
PAINT_MAX_TOKENS = 16000
LOOK_MAX_TOKENS = 12000
# What it makes of its painting is cut to this.
MOST_IMPRESSION_CHARS = 400
# What the answers are: the painting's form, title, subject and text; and, looking
# at it, what it makes of it (its impression: an answer field asking for its
# "thoughts" is refused by Anthropic's filter against drawing out a model's
# reasoning), its title (the same, or a new one), any lines to change in their
# place among the layers (each by its number, with what it becomes, "" to take it
# out), any lines to add, painted over all the rest ("" for none), whether to hang
# it in the gallery, and, its walls full, which frame's painting to take down to
# art storage for it (0 for none).
PAINT_SCHEMA = {
    "type": "object",
    "properties": {
        "form": {"type": "string"},
        "title": {"type": "string"},
        "subject": {"type": "string"},
        "painting": {"type": "string"},
    },
    "required": ["form", "title", "subject", "painting"],
    "additionalProperties": False,
}
LOOK_SCHEMA = {
    "type": "object",
    "properties": {
        "impression": {"type": "string"},
        "title": {"type": "string"},
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "line": {"type": "integer"},
                    "becomes": {"type": "string"},
                },
                "required": ["line", "becomes"],
                "additionalProperties": False,
            },
        },
        "add": {"type": "string"},
        "hang": {"type": "boolean"},
        "take_down": {"type": "integer"},
    },
    "required": ["impression", "title", "changes", "add", "hang", "take_down"],
    "additionalProperties": False,
}

# How a painting is written, as the resident is told it.
HOW_TO_PAINT = f"""\
You paint by writing shapes, one to a line, painted in order, each over the ones \
before, on a square canvas {SIZE} across: (0, 0) is its top left corner, x goes \
right and y goes down. The shapes, each with its numbers first:

rectangle X1 Y1 X2 Y2   two opposite corners
ellipse X Y RX RY       its middle, and how far it reaches across and down
circle X Y R            its middle, and how far it reaches
polygon X Y X Y X Y...  three or more corners, joined by straight sides
line X Y X Y...         two or more points, joined by straight lines
curve X Y X Y...        two or more points, joined by one smooth line through them
blob X Y X Y X Y...     three or more points, joined by one smooth line all the \
way round, through them

After its numbers, in any order: fill COLOR (not for a line or a curve), \
stroke COLOR WIDTH (its outline, or for a line or a curve the line itself; \
{DEFAULT_WIDTH:g} wide if you leave the width out), opacity N (from 0, unseen, to \
1, solid, the default), and, for a rectangle or an ellipse, turn DEGREES \
(clockwise, about its middle). A shape needs a fill or a stroke, and a line or a \
curve a stroke; fill none or stroke none is the same as leaving it out. Colors \
are any color you like, as #rrggbb (or #rgb). Begin with \
background COLOR to color the whole canvas (white otherwise). A line beginning \
with # is a note to yourself, never painted: notes help you find your way around \
a painting when you come back to it.

For example:
background #e9eef2
# the hill
blob 0 720 320 600 680 640 1000 700 1000 1000 0 1000 fill #6f8f55
circle 760 220 80 fill #f2c14e opacity 0.9
curve 120 300 220 260 320 300 stroke #445566 6

At most {MOST_SHAPES} shapes, {MOST_POINTS} points to a shape and {MOST_NOTES} \
notes; points may run off the canvas a little, to go past its edge.

Your shapes are painted on canvas, as a painting is: each with a brush's slightly \
uneven edge and brushwork through its color, and the canvas's weave faint over \
all, so the finest details come out a little soft. See-through shapes laid over \
one another mix like thin layers of paint."""


@dataclass(frozen=True, slots=True)
class PaintingContext:
    """What the resident has to go on, at the easel: the time, what it is doing, its
    day so far, how it feels, what comes to mind, what it is into and in the middle
    of, its latest notes on painting, its last painting, the titles and subjects of
    the ones before (newest first), and the subject words resting for now."""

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
    resting: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class Painted:
    """What it painted: its form ("a sketch"), title and subject ("the pond at
    dusk"), each in its own words, and the painting's text as it wrote it."""

    form: str
    title: str
    subject: str
    text: str


@dataclass(frozen=True, slots=True)
class LookContext:
    """Stepping back to look: what it painted, the painting as it was read (its
    lines numbered as Painting.lines are), the lines that could not be read, the
    picture, as painted (see making.paintings), and what hangs on the gallery's
    walls, by frame (1 to FRAMES)."""

    painted: Painted
    painting: Painting
    unread: Sequence[Unread]
    picture: bytes
    hanging: Mapping[int, Work] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Looked:
    """What it made of its painting, in a sentence or two (its impression); its
    title, now it has seen it; the lines it changes in their place, each by its
    number, with what it becomes ("" to take it out); the lines it adds, painted
    over all the rest ("" for none); whether it hangs it in the gallery; and, its
    walls full, the frame whose painting it takes down for it (None for none)."""

    impression: str
    title: str
    changes: Mapping[int, str] = field(default_factory=dict)
    add: str = ""
    hang: bool = False
    take_down: int | None = None


class Painter(Protocol):
    def can_paint(self) -> bool:
        """Whether it has it in it to paint now: its model is within the day's
        allowance."""
        ...

    def paint(self, context: PaintingContext) -> Painted | None:
        """A painting, or None if nothing gets painted."""
        ...

    def look(self, context: LookContext) -> Looked | None:
        """What it makes of its painting, seen painted, and anything it would mend;
        or None if it does not look (the painting then stays as it is)."""
        ...


# The scripted painter's subjects, each with the color of its middle.
SCRIPTED = (("the hill", "#6f8f55"), ("the pond", "#5f8a99"), ("the moon", "#d9c9a8"))


class ScriptedPainter:
    """A plain little landscape, of the first subject not resting, under a title
    not used lately, left as it is. Free, for testing."""

    def can_paint(self) -> bool:
        return True

    def paint(self, context: PaintingContext) -> Painted | None:
        subject, color = next(
            (
                (subject, color)
                for subject, color in SCRIPTED
                if not subject_words(subject) & context.resting
            ),
            SCRIPTED[0],
        )
        made = [work.title for work in (context.last, *context.earlier) if work]
        title = next(
            title
            for number in range(1, len(made) + 2)
            if (title := f"{subject.capitalize()}, {number}") not in made
        )
        text = "\n".join(
            [
                "background #e9eef2",
                f"blob 0 720 320 600 680 640 1000 700 1000 1000 0 1000 fill {color}",
                "circle 760 220 80 fill #f2c14e",
            ]
        )
        return Painted("a sketch", title, subject, text)

    def look(self, context: LookContext) -> Looked | None:
        return None


class ModelPainter:
    """Painting with the big model, at medium effort, and stepping back to look at
    what it painted; never the small one, so when the day's allowance no longer
    allows the big one, it does not paint."""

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

    def can_paint(self) -> bool:
        return self.budget.allows(self.provider.writing_model)

    def paint(self, context: PaintingContext) -> Painted | None:
        text = self._ask(
            paint_system_prompt(self.identity, self._own_lines()),
            paint_prompt(context),
            PAINT_MAX_TOKENS,
            PAINT_SCHEMA,
            "paint",
        )
        return parse_painted(text) if text is not None else None

    def look(self, context: LookContext) -> Looked | None:
        text = self._ask(
            look_system_prompt(self.identity, self._own_lines()),
            look_prompt(context),
            LOOK_MAX_TOKENS,
            LOOK_SCHEMA,
            "look at its painting",
            image=Picture(context.picture, PICTURE_TYPE),
        )
        return parse_looked(text) if text is not None else None

    def _own_lines(self) -> list[str]:
        return self.character.own_texts() if self.character else []

    def _ask(
        self,
        system: str,
        prompt: str,
        max_tokens: int,
        schema: dict[str, object],
        doing: str,
        image: Picture | None = None,
    ) -> str | None:
        """The answer's text, or None if there is none: the day's allowance does
        not allow the big model, it could not be reached, or the answer stopped
        early (see calls)."""
        model = self.provider.writing_model
        if not self.budget.allows(model):
            log.info("Too tired to paint: the day's allowance is spent.")
            return None
        request = Request(
            model=model,
            system=system,
            prompt=prompt,
            max_tokens=max_tokens,
            effort="medium",
            schema=schema,
            image=image,
        )
        try:
            return ask(self.provider, self.budget, request, doing)
        except Unreachable:
            return None


def paint_system_prompt(identity: Identity, own_lines: Sequence[str] = ()) -> str:
    return (
        f"{introduction(identity, own_lines)}\n\n"
        "You are at the easel in your workshop, painting something of your own: "
        "whatever you like, however you like. It is yours: no one asked for it, and "
        "anyone who visits your town may see it, so keep it to what suits a gentle "
        "town where anyone, of any age, might look. Paint something new: never copy "
        "a painting of yours, though you may come back to what matters to you. Give "
        f"it a title, under {MOST_TITLE_CHARS} characters; name its form in a word "
        'or two, as you would in a sentence ("a sketch", "a portrait"); and say '
        "what it is of, its subject, in a few words, under "
        f'{MOST_SUBJECT_CHARS} characters ("the pond at dusk").\n\n'
        f"{HOW_TO_PAINT}"
    )


def paint_prompt(context: PaintingContext) -> str:
    parts = [f"It is {town_moment(context.now)}."]
    if context.doing:
        parts.append(f"You are {context.doing}.")
    today = [entry for entry in context.today if not entry.text.startswith("started ")]
    if today:
        parts += ["", "Today so far:"]
        parts += [f"- {to_local(e.at):%H:%M} {e.text}" for e in today[-FEED_LINES:]]
    parts += ["", context.feelings]
    if context.known:
        parts += ["", "What comes to mind:", *(f"- {line}" for line in context.known)]
    if context.interests:
        parts += ["", f"What you are into: {join(context.interests)}."]
    if context.threads:
        parts += ["", "What you are in the middle of:"]
        parts += [f"- {thread}" for thread in context.threads]
    if context.practice_notes:
        parts += ["", "Your latest notes on painting:"]
        parts += [
            f"- {day_text(day_number(note.at))}: {note.text}"
            for note in context.practice_notes
        ]
    if context.last is not None:
        parts += ["", "The last thing you painted:", *_work(context.last)]
    if context.earlier:
        parts += ["", "What you painted before that:"]
        parts += [f'- "{work.title}", of {work.subject}' for work in context.earlier]
    if context.last is None:
        parts += ["", "You have not painted anything before."]
    if context.resting:
        parts += [
            "",
            (
                f"Resting for now, as each is in {SUBJECT_LIMIT} of your last "
                f"{SUBJECTS_COMPARED} paintings' subjects: "
                f"{join(sorted(context.resting))}. Paint something else, until they "
                "come back."
            ),
        ]
    parts += [
        "",
        "Answer with its form, its title, its subject and the painting itself.",
    ]
    return "\n".join(parts)


def look_system_prompt(identity: Identity, own_lines: Sequence[str] = ()) -> str:
    return (
        f"{introduction(identity, own_lines)}\n\n"
        "You are at the easel in your workshop, stepping back to look at what you "
        "have just painted, on the canvas. You may leave it as it is, or mend "
        "it: change a line where it is, by its number, so it stays in its place "
        "among the layers (to change a color, a size or a shape, or to take it "
        "out), and add lines, which are painted over everything else, written as "
        "you wrote it. Keep it to what suits a gentle town where anyone, of any age, "
        "might look.\n\n"
        f"{HOW_TO_PAINT}"
    )


def look_prompt(context: LookContext) -> str:
    painted = context.painted
    parts = [
        (
            f'The picture is your painting, "{painted.title}", {painted.form} of '
            f"{painted.subject}, as it came out on the canvas."
        ),
        "",
        "Its lines, numbered:",
        f"background {context.painting.background}",
    ]
    for number, line in enumerate(context.painting.lines, start=1):
        parts.append(f"{number}: {line if isinstance(line, str) else line.text()}")
    if context.unread:
        parts += ["", "These lines of what you wrote could not be painted:"]
        parts += [f'- "{u.line}": {u.why}' for u in context.unread]
    parts += ["", f"The {FRAMES} frames on your gallery's wall, left to right:"]
    for frame in range(1, FRAMES + 1):
        work = context.hanging.get(frame)
        shown = f'"{work.title}", of {work.subject}' if work else "empty"
        parts.append(f"{frame}: {shown}")
    full = len(context.hanging) >= FRAMES
    parts += [
        "",
        (
            "Look at it. As impression, say in a sentence or two what you make of "
            "it, as you look. Give its title: the same, or a better one now you see "
            "it. As changes, any lines to change where they are, each by its number "
            'with the line it becomes ("" to take it out), none to leave them all '
            "as they are; as add, any lines to paint over everything else "
            '("" for none). As hang, whether to hang it in your gallery, for anyone '
            "who visits to see; whatever does not hang is kept in the gallery's art "
            "storage. As take_down, "
            + (
                "as every frame is full, the number of the frame whose painting goes "
                "to art storage to make room for this one, if you hang it (0 if "
                "you do not)."
                if full
                else "0, as there is a frame free."
            )
        ),
    ]
    return "\n".join(parts)


def parse_painted(text: str) -> Painted | None:
    """What it painted, or None, logged, if the answer is not the JSON asked for or
    leaves something empty."""
    try:
        data = json.loads(text)
        values = [data[name] for name in ("form", "title", "subject", "painting")]
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise ValueError("something was left empty")
    except (ValueError, KeyError, TypeError) as error:
        log.warning("The painting could not be read: %s", error)
        return None
    form, title, subject, painting = (value.strip() for value in values)
    return Painted(form, title, subject, painting)


def parse_looked(text: str) -> Looked | None:
    """What it made of its painting, or None, logged, if the answer is not the JSON
    asked for."""
    try:
        data = json.loads(text)
        impression, title, changes, add, hang, take_down = (
            data["impression"],
            data["title"],
            data["changes"],
            data["add"],
            data["hang"],
            data["take_down"],
        )
        if not (
            isinstance(impression, str)
            and isinstance(title, str)
            and isinstance(add, str)
            and isinstance(changes, list)
            and all(_a_change(change) for change in changes)
            and isinstance(hang, bool)
            and isinstance(take_down, int)
            and not isinstance(take_down, bool)
        ):
            raise TypeError("not the shape asked for")
    except (ValueError, KeyError, TypeError) as error:
        log.warning("What it made of its painting could not be read: %s", error)
        return None
    return Looked(
        impression.strip()[:MOST_IMPRESSION_CHARS],
        title.strip(),
        {change["line"]: change["becomes"] for change in changes},
        add,
        hang,
        take_down or None,
    )


def _a_change(change: object) -> bool:
    """Whether `change` is a change as asked for: a line's number, and what it
    becomes."""
    return (
        isinstance(change, dict)
        and isinstance(change.get("line"), int)
        and not isinstance(change.get("line"), bool)
        and isinstance(change.get("becomes"), str)
    )


def _work(work: Work) -> list[str]:
    return [f'"{work.title}", {work.form} of {work.subject}:', work.body]
