"""What making something of its own in the workshop shares, at the easel and at the
keyboard (see thinking.painting and thinking.composing): mending what it made, line
by line, once it has looked at it or listened back (MENDING_PROPERTIES, mending_ask
and parse_mending), and choosing, as it does, whether to show it at the gallery and
what to take down for it (Showing, its look_back reading the answer). What it has
to go on as it sits down to make something is told as prompts.day_lines, and it
asks the big model, never the small one (calls.ask_big_model). What it made is
shown to it line by line, by number (numbered_lines), and the scripted makers'
titles are numbered so none is used twice (unused_title).
"""

import json
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import count
from typing import Any, Protocol

from hearth.making.unread import Unread
from hearth.making.works import SLOTS, Work
from hearth.thinking.answers import list_of
from hearth.toml_files import is_whole

log = logging.getLogger(__name__)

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
    "changes": list_of({"line": {"type": "integer"}, "becomes": {"type": "string"}}),
    "add": {"type": "string"},
}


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


@dataclass(frozen=True, slots=True)
class Showing:
    """How a kind of work is shown at the gallery (see making.works' SLOTS), as the
    resident is asked whether to show what it just made, and, every slot full, which
    to take down for it: `put` and `take`, the answer's fields for each ("hang",
    "take_down"); `heading`, the line over the slots, listed in turn; `slot`, what
    one is called ("frame"); `offer`, what showing it is ("hang it in your gallery,
    for anyone who visits to see"); `not_shown`, what is not ("does not hang"), and
    `kept`, where that is kept ("the gallery's art storage"); `what`, what a slot
    holds ("painting"), and `away`, where what is taken down goes ("art storage");
    `verb`, showing it, as the ask ends ("hang it"); and `named`, how a work shown
    is named."""

    kind: str
    put: str
    take: str
    heading: str
    slot: str
    offer: str
    not_shown: str
    kept: str
    what: str
    away: str
    verb: str
    named: Callable[[Work], str]

    @property
    def properties(self) -> dict[str, Any]:
        """The answer's fields: whether to show it, and the slot to take down."""
        return {self.put: {"type": "boolean"}, self.take: {"type": "integer"}}

    def lines(self, shown: Mapping[int, Work]) -> list[str]:
        """What is shown in each slot, in turn, under its heading: each by
        `named`, or "empty"."""
        parts = ["", self.heading]
        for slot in range(1, SLOTS[self.kind] + 1):
            work = shown.get(slot)
            parts.append(f"{slot}: {self.named(work) if work else 'empty'}")
        return parts

    def ask(self, shown: Mapping[int, Work]) -> str:
        """How it is asked whether to show it, and, every slot full, which slot's
        work to take down for it."""
        full = len(shown) >= SLOTS[self.kind]
        take = (
            f"as every {self.slot} is full, the number of the {self.slot} whose "
            f"{self.what} goes to {self.away} to make room for this one, if you "
            f"{self.verb} (0 if you do not)."
            if full
            else f"0, as there is a {self.slot} free."
        )
        return (
            f"As {self.put}, whether to {self.offer}; whatever {self.not_shown} is "
            f"kept in {self.kept}. As {self.take}, {take}"
        )

    def parse(self, data: Mapping[str, Any]) -> tuple[bool, int | None]:
        """Whether it shows it, and the slot it takes down for it (None for none),
        from the answer; raises KeyError or TypeError if they are not there as
        asked."""
        put, take = data[self.put], data[self.take]
        if not (isinstance(put, bool) and is_whole(take)):
            raise TypeError("not the shape asked for")
        return put, take or None

    def look_back(self, text: str) -> tuple[Mending, bool, int | None] | None:
        """What it made of its work, looked at or listened back to, from the answer
        `text`: its mending, whether it shows it, and the slot it takes down for it
        (None for none); or None, logged, if the answer is not the JSON asked
        for."""
        try:
            data = json.loads(text)
            mending = parse_mending(data)
            shown, taken = self.parse(data)
        except (ValueError, KeyError, TypeError) as error:
            log.warning(
                "What it made of its %s could not be read: %s", self.what, error
            )
            return None
        return mending, shown, taken


class Line(Protocol):
    """A line of what it made that could be read: a shape, or a phrase."""

    def text(self) -> str:
        """The line as it is kept."""
        ...


def numbered_lines(
    lines: Sequence[Line | str], unread: Sequence[Unread], verb: str
) -> list[str]:
    """`lines`, each by its number (counting from 1), as it is kept (a note to
    itself as it wrote it); then any lines of what it wrote that could not be `verb`
    ("painted"), each with why."""
    parts = [
        f"{number}: {line if isinstance(line, str) else line.text()}"
        for number, line in enumerate(lines, start=1)
    ]
    if unread:
        parts += ["", f"These lines of what you wrote could not be {verb}:"]
        parts += [f'- "{u.line}": {u.why}' for u in unread]
    return parts


def unused_title(stem: str, made: Iterable[Work | None]) -> str:
    """The first title "{stem}, 1", "{stem}, 2" and on that none of `made` has."""
    titles = {work.title for work in made if work}
    return next(
        title for number in count(1) if (title := f"{stem}, {number}") not in titles
    )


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
        and is_whole(change.get("line"))
        and isinstance(change.get("becomes"), str)
    )
