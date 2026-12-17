"""What painting and composing share: looking back over what was made, to mend it
line by line and choose whether to show it at the gallery; its lines shown by number;
and the scripted makers' titles, none used twice.
"""

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import count
from typing import Any, Protocol

from hearth.making.unread import Unread
from hearth.making.works import SLOTS, Work
from hearth.thinking.answers import BOOLEAN, INTEGER, STRING, json_object, list_of
from hearth.toml_files import is_whole

log = logging.getLogger(__name__)

# What it makes of what it made is cut to this.
MOST_IMPRESSION_CHARS = 400
# The answer's mending fields. Its impression is not called "thoughts", which
# Anthropic's filter refuses as drawing out a model's reasoning.
MENDING_PROPERTIES: dict[str, Any] = {
    "impression": STRING,
    "title": STRING,
    "changes": list_of({"line": INTEGER, "becomes": STRING}),
    "add": STRING,
}


@dataclass(frozen=True, slots=True)
class LookedBack:
    """What it made of its work, looked at or gone back over: its impression, its
    title now, the lines it changes by number ("" to take one out), the lines it adds
    after the rest, whether to `show` it at the gallery, and, every slot full, the
    slot it takes down for it."""

    impression: str
    title: str
    changes: Mapping[int, str] = field(default_factory=dict)
    add: str = ""
    show: bool = False
    take_down: int | None = None

    @property
    def mends(self) -> bool:
        """Whether it changes or adds any line."""
        return bool(self.changes or self.add.strip())


@dataclass(frozen=True, slots=True)
class Showing:
    """How a kind of work is shown at the gallery, as the resident is asked whether
    to show what it just made and, every slot full, which to take down for it. `put`
    and `take` name the answer's fields ("hang", "take_down"); the rest are the
    ask's words, as painting's HANGING shows, and `named` names a work shown."""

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
        return {self.put: BOOLEAN, self.take: INTEGER}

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
        """Whether it shows it, and the slot it takes down for it (None for none);
        raises KeyError or TypeError if they are not there as asked."""
        put, take = data[self.put], data[self.take]
        if not (isinstance(put, bool) and is_whole(take)):
            raise TypeError("not the shape asked for")
        return put, take or None

    def look_back(self, text: str) -> LookedBack | None:
        """What it made of its work, looked at or gone back over; or None, logged, if
        the answer is not the JSON asked for."""
        what = f"look back at the {self.what}"
        data = json_object(text, what)
        if data is None:
            return None
        try:
            mended = parse_mending(data)
            show, take_down = self.parse(data)
        except (KeyError, TypeError) as error:
            log.warning("The %s could not be read: %s", what, error)
            return None
        return replace(mended, show=show, take_down=take_down)


class Line(Protocol):
    """A line of what it made that could be read: a shape, or a phrase."""

    def text(self) -> str:
        """The line as it is kept."""
        ...


def numbered_lines(
    lines: Sequence[Line | str], unread: Sequence[Unread], verb: str
) -> list[str]:
    """`lines` by number, from 1, as kept; then the lines of what it wrote that
    could not be `verb` ("painted"), each with why."""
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


def parse_mending(data: Mapping[str, object]) -> LookedBack:
    """The mending in an answer, shown nowhere yet, its impression cut short; raises
    KeyError or TypeError if it is not the shape asked for."""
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
    return LookedBack(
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
