"""Revisiting its own work from the long velvet bench in the gallery (see
loop.gallery), with the small model: choosing one of the paintings hanging in its
frames, or one of the tunes in its jukebox, as it sits down (ChoosingContext,
answered as CHOICE_SCHEMA asks), then taking it in (TakingInContext, answered as
TAKING_IN_SCHEMA asks), with the prompts that ask for them, and reading the
answers. A painting is taken in as its picture; a tune as its notes, read back,
and a plain description of how it goes, as it cannot hear it (see
thinking.composing). What it notices in it now, in a sentence or two, is its
impression. How each kind is told of is its OnShow (PAINTINGS, TUNES).

The scripted revisiter, for running without a model, chooses the first and notes
only that it sat with it. It costs nothing.
"""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol

from hearth.making.works import MUSIC, PAINTING, Work
from hearth.resident.character import Character
from hearth.resident.identity import Identity
from hearth.thinking.answers import json_object, object_schema
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask_small_model
from hearth.thinking.composing import HOW_TO_PLAY
from hearth.thinking.prompts import into_line, introduction, own_texts
from hearth.thinking.providers.request import Picture, Provider
from hearth.thinking.workshop import MOST_IMPRESSION_CHARS
from hearth.toml_files import is_whole
from hearth.town.clock import town_moment, when_text
from hearth.words import cut, one_line, times, whole_sentences

# What the answers are: the number of the work it chooses; and what it notices in
# it now (its impression: an answer field asking for its "thoughts" is refused by
# Anthropic's filter against drawing out a model's reasoning, see workshop).
CHOICE_SCHEMA = object_schema({"number": {"type": "integer"}})
TAKING_IN_SCHEMA = object_schema({"impression": {"type": "string"}})
CHOICE_MAX_TOKENS = 200
TAKING_IN_MAX_TOKENS = 600


def _painting_line(work: Work, now: datetime) -> str:
    """A painting as it is listed to choose from: by its title, form and subject,
    and when it was painted."""
    return (
        f'"{work.title}", {work.form} of {work.subject}, painted '
        f"{when_text(work.made_at, now)}"
    )


def _tune_line(work: Work, now: datetime) -> str:
    """A tune as it is listed to choose from: by its title and form, when it was
    made up, and how many times it has been reworked, if it has."""
    reworked = f", reworked {times(work.reworked)}" if work.reworked else ""
    return (
        f'"{work.title}", {work.form}, made up {when_text(work.made_at, now)}{reworked}'
    )


@dataclass(frozen=True, slots=True)
class OnShow:
    """How a kind of its work shown at the gallery is told of, on the bench: `kind`
    (making.works' PAINTING or MUSIC); `what`, one of them ("painting"); `where`,
    where they are shown, as its list is headed ("Your paintings hanging in the
    gallery"); `sitting`, what it is doing on the bench as it chooses ("facing the
    paintings of your own hanging in its frames"); `choosing`, what it chooses one
    to do ("look at"); `listed`, how each is listed to choose from; `taking_in`,
    what it is doing on the bench as it takes one in; and `made`, how one was made
    ("painted")."""

    kind: str
    what: str
    where: str
    sitting: str
    choosing: str
    listed: Callable[[Work, datetime], str]
    taking_in: str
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
    """What the resident has to go on, choosing one of its works shown at the
    gallery to take in from the bench: the time, how it feels, what it is into,
    which kind (`on_show`), and the works of that kind shown there."""

    now: datetime
    feelings: str
    interests: Sequence[str]
    on_show: OnShow
    works: Sequence[Work]


@dataclass(frozen=True, slots=True)
class TakingInContext:
    """What the resident has to go on, taking in a work of its own from the bench:
    the time, how it feels, what it is into, which kind (`on_show`), and the work;
    a painting with its `picture`, a tune with its lines `read_back` (see
    composing's read_back) and how it goes (making.tunes' describe)."""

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
        """What it notices in the work now, in a sentence or two, or None if
        nothing came of it."""
        ...


class ScriptedRevisiter:
    """The first work shown, and a plain line on it. Free, for testing."""

    def choose(self, context: ChoosingContext) -> Work | None:
        return context.works[0] if context.works else None

    def take_in(self, context: TakingInContext) -> str | None:
        return f'It sat with "{context.work.title}" a while.'


@dataclass(frozen=True, slots=True)
class ModelRevisiter:
    """Revisiting its work with the small model, so it never uses the big one.
    Choosing, it is shown the works in a new order each time, from `rng`, as a
    model leans toward what is listed first."""

    provider: Provider
    identity: Identity
    budget: Budget
    character: Character | None = None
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
        text = ask_small_model(
            self.provider,
            self.budget,
            choice_system_prompt(
                self.identity, context.on_show, own_texts(self.character)
            ),
            choice_prompt(shown),
            CHOICE_MAX_TOKENS,
            CHOICE_SCHEMA,
            f"choose a {what}",
            f"choose a {what}",
        )
        return parse_choice(text, shown.works) if text is not None else None

    def take_in(self, context: TakingInContext) -> str | None:
        what = context.on_show.what
        text = ask_small_model(
            self.provider,
            self.budget,
            taking_in_system_prompt(
                self.identity, context.on_show, own_texts(self.character)
            ),
            taking_in_prompt(context),
            TAKING_IN_MAX_TOKENS,
            TAKING_IN_SCHEMA,
            f"take in a {what}",
            f"take in a {what}",
            image=context.picture,
        )
        return parse_taking_in(text) if text is not None else None


def choice_system_prompt(
    identity: Identity, on_show: OnShow, own_lines: Sequence[str] = ()
) -> str:
    return (
        f"{introduction(identity, own_lines)}\n\n"
        f"You are sitting on the long velvet bench in your gallery, "
        f"{on_show.sitting}, choosing one to {on_show.choosing}. Choose whichever "
        "you like: one you made lately, or one from a while ago."
    )


def choice_prompt(context: ChoosingContext) -> str:
    on_show = context.on_show
    parts = [f"It is {town_moment(context.now)}.", "", context.feelings]
    if context.interests:
        parts += ["", into_line(context.interests)]
    parts += ["", f"{on_show.where}:"]
    parts += [
        f"{number}. {on_show.listed(work, context.now)}"
        for number, work in enumerate(context.works, start=1)
    ]
    parts += [
        "",
        f"Answer with the number of the {on_show.what} you choose as number.",
    ]
    return "\n".join(parts)


def taking_in_system_prompt(
    identity: Identity, on_show: OnShow, own_lines: Sequence[str] = ()
) -> str:
    prompt = (
        f"{introduction(identity, own_lines)}\n\n"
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
    """The work the resident chose, from its answer `text` (as CHOICE_SCHEMA asks):
    the one of `works` its number names; or None for a number not among them, or
    an answer that cannot be read."""
    data = json_object(text, "choice from the bench")
    if data is None:
        return None
    number = data.get("number")
    if not is_whole(number) or not 1 <= number <= len(works):
        return None
    return works[number - 1]


def parse_taking_in(text: str) -> str | None:
    """What the resident noticed in its work, from its answer `text` (as
    TAKING_IN_SCHEMA asks), on one line, as many of its sentences as fit in
    MOST_IMPRESSION_CHARS (cut at a word, if even the first does not fit); or None
    if it cannot be read, or says nothing."""
    data = json_object(text, "taking in")
    if data is None or not isinstance(data.get("impression"), str):
        return None
    impression = one_line(data["impression"])
    if not impression:
        return None
    return whole_sentences(impression, MOST_IMPRESSION_CHARS) or cut(
        impression, MOST_IMPRESSION_CHARS, "..."
    )
