"""What making something of its own in the workshop shares, at the easel and at the
keyboard (see thinking.painting and thinking.composing): what the resident has to go
on as it sits down to make something (AtWork, told as day_lines), asking the big
model, and never the small one (ask_big_model), and mending what it made, line by
line, once it has looked at it or listened back (MENDING_PROPERTIES, mending_ask and
parse_mending).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from hearth.remembering.memory import FeedEntry
from hearth.resident.crafts import PracticeNote
from hearth.thinking.budget import Budget
from hearth.thinking.calls import allowed, ask_or_none
from hearth.thinking.providers.request import Picture, Provider, Request
from hearth.town.clock import day_number, day_text, to_local, town_moment
from hearth.words import join

# How many of the newest lines of today's feed it is shown.
FEED_LINES = 60
# What it makes of what it made is cut to this.
MOST_IMPRESSION_CHARS = 400
# What every answer after looking or listening has: what it makes of it (its
# impression: an answer field asking for its "thoughts" is refused by Anthropic's
# filter against drawing out a model's reasoning), its title (the same, or a new
# one), any lines to change in their place (each by its number, with what it
# becomes, "" to take it out), and any lines to add after all the rest ("" for none).
MENDING_PROPERTIES: dict[str, Any] = {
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
}


class AtWork(Protocol):
    """What the resident has to go on as it sits down to make something: the time,
    what it is doing, its day so far, how it feels, what comes to mind, what it is
    into and in the middle of, and its latest notes on the craft."""

    @property
    def now(self) -> datetime: ...
    @property
    def feelings(self) -> str: ...
    @property
    def doing(self) -> str: ...
    @property
    def today(self) -> Sequence[FeedEntry]: ...
    @property
    def known(self) -> Sequence[str]: ...
    @property
    def interests(self) -> Sequence[str]: ...
    @property
    def threads(self) -> Sequence[str]: ...
    @property
    def practice_notes(self) -> Sequence[PracticeNote]: ...


@dataclass(frozen=True, slots=True)
class Mending:
    """What it made of what it made, in a sentence or two (its impression); its
    title, now it has seen or heard it; the lines it changes in their place, each by
    its number, with what it becomes ("" to take it out); and the lines it adds
    after all the rest ("" for none)."""

    impression: str
    title: str
    changes: Mapping[int, str] = field(default_factory=dict)
    add: str = ""


def day_lines(context: AtWork, craft: str) -> list[str]:
    """The opening of the prompt to make something: the time, what it is doing, its
    day so far, how it feels, what comes to mind, what it is into and in the middle
    of, and its latest notes on `craft` ("painting")."""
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
        parts += ["", f"Your latest notes on {craft}:"]
        parts += [
            f"- {day_text(day_number(note.at))}: {note.text}"
            for note in context.practice_notes
        ]
    return parts


def ask_big_model(
    provider: Provider,
    budget: Budget,
    system: str,
    prompt: str,
    max_tokens: int,
    schema: dict[str, object],
    doing: str,
    to: str,
    image: Picture | None = None,
) -> str | None:
    """The answer's text, from the big model at medium effort; or None if there is
    none: the day's allowance does not allow the big model (logged as too tired
    `to`, "paint"), it could not be reached, or the answer stopped early (see
    calls). `doing` is what the call is for, in the log."""
    model = provider.writing_model
    if not allowed(budget, model, to):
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
    return ask_or_none(provider, budget, request, doing)


def mending_ask(adding: str) -> str:
    """How it is asked for the lines it changes and adds, `adding` saying where an
    added line goes ("paint over everything else")."""
    return (
        "As changes, any lines to change where they are, each by its number "
        'with the line it becomes ("" to take it out), none to leave them all '
        f'as they are; as add, any lines to {adding} ("" for none).'
    )


def parse_mending(data: Mapping[str, object]) -> Mending:
    """The mending in an answer `data`, read from its MENDING_PROPERTIES, the
    impression cut to MOST_IMPRESSION_CHARS. Raises KeyError or TypeError if it is
    not the shape asked for."""
    impression, title, changes, add = (
        data["impression"],
        data["title"],
        data["changes"],
        data["add"],
    )
    if not (
        isinstance(impression, str)
        and isinstance(title, str)
        and isinstance(add, str)
        and isinstance(changes, list)
        and all(_a_change(change) for change in changes)
    ):
        raise TypeError("not the shape asked for")
    return Mending(
        impression.strip()[:MOST_IMPRESSION_CHARS],
        title.strip(),
        {change["line"]: change["becomes"] for change in changes},
        add,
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
