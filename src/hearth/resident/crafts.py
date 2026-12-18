"""Crafts the resident asks to learn in nightly reflection, and the owner answers on the
note page; a yes makes it an activity at its place. One left unpracticed is set aside,
and can be taken up again unasked.
"""

import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from hearth.resident.evidence import quoted
from hearth.storage import columns, db_time, from_row, transaction
from hearth.town.clock import same_moment
from hearth.town.moves import SKILLS, Activity
from hearth.town.world import Town
from hearth.words import line_within, one_line, whole_sentences

# The owner's answer to its ask to learn a craft.
type Answer = Literal["yes", "no"]

# At most this many crafts of its own, with one ask waiting at a time; after a no,
# not asked for again for ASK_AGAIN_AFTER, in real time.
MAX_OWN_CRAFTS = 3
ASK_AGAIN_AFTER = timedelta(days=7)

# A craft of its own with no go for this long (town time) is set aside.
SET_ASIDE_AFTER = timedelta(days=14)

# A craft's name: one to MAX_NAME_WORDS plain words ("pressing flowers").
MAX_NAME_WORDS = 3
MAX_NAME_CHARS = 30
MAX_REASON_CHARS = 300
_NAME = re.compile(r"[^\W\d_]+(?:[ -][^\W\d_]+)*")

# Every craft of its own is practiced the same way: a go takes this long and eases
# these needs.
PRACTICE_MINUTES = 30
PRACTICE_EASES = {"expression": 0.3, "curiosity": 0.2}

MAX_NOTE_CHARS = 300


@dataclass(frozen=True, slots=True)
class Craft:
    """A craft it asked to learn; `place` is internal. `answer` is None while waiting;
    `set_aside_at` and `taken_up_at` are the latest of each, if any."""

    id: int
    name: str
    place: str
    reason: str
    evidence: str
    asked_at: datetime
    answer: Answer | None = None
    answered_at: datetime | None = None
    told_at: datetime | None = None
    set_aside_at: datetime | None = None
    taken_up_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ProposedCraft:
    """A craft reflection asks for; `place` is the key of where it would practice it."""

    name: str
    place: str
    reason: str
    evidence: str


@dataclass(frozen=True, slots=True)
class PracticeNote:
    at: datetime
    craft: str
    text: str


def practice_activity(craft: Craft) -> Activity:
    """The activity a craft of its own becomes, from the one template."""
    return Activity(
        label=f"practice {craft.name}",
        doing=f"practicing {craft.name}",
        minutes=PRACTICE_MINUTES,
        when=frozenset(),
        satisfies=dict(PRACTICE_EASES),
        skill=craft.name,
    )


# The columns a craft is read from: its set_aside_at is the table's archived_at.
_CRAFT_COLUMNS = columns(Craft, renamed={"set_aside_at": "archived_at"})


class Crafts:
    def __init__(
        self,
        conn: sqlite3.Connection,
        town: Town,
        real_time: Callable[[datetime], datetime] = same_moment,
    ) -> None:
        """`real_time` turns town time into real: the wait after a no is a real week, as
        the owner lives in real time."""
        self.conn = conn
        self.town = town
        self._real_time = real_time

    def ask(
        self, proposed: ProposedCraft, day_texts: Sequence[str], at: datetime
    ) -> Craft | None:
        """The ask, if it passes every check (a plain new name, a real place, a reason,
        evidence from `day_texts`, room and nothing waiting); else None."""
        name = one_line(proposed.name).lower()
        reason = line_within(proposed.reason, MAX_REASON_CHARS)
        evidence = quoted(proposed.evidence, day_texts)
        place = self.town.places.get(proposed.place)
        if (
            place is None
            or not _plain_name(name)
            or reason is None
            or evidence is None
            or self.waiting() is not None
            or len(self.own()) >= MAX_OWN_CRAFTS
            or name in SKILLS
            or any(craft.name == name for craft in self.own() + self.set_aside())
            or self._said_no_lately(name, at)
        ):
            return None
        label = f"practice {name}"
        labels = [activity.label for activity in self.town.activities_in(place)]
        labels += [activity.label for activity in self.activities_at(place.key)]
        if label in labels:
            return None
        with transaction(self.conn):
            row = self.conn.execute(
                f"""
                INSERT INTO crafts (name, place, reason, evidence, asked_at)
                VALUES (?, ?, ?, ?, ?) RETURNING {_CRAFT_COLUMNS}
                """,
                (name, place.key, reason, evidence, db_time(at)),
            ).fetchone()
        return from_row(Craft, row)

    def waiting(self) -> Craft | None:
        """The ask waiting for the owner's answer, if any."""
        found = self._select("answer IS NULL")
        return found[-1] if found else None

    def own(self) -> list[Craft]:
        """Crafts in use: those the owner said yes to, not set aside, oldest first."""
        return self._select("answer = 'yes' AND archived_at IS NULL")

    def set_aside(self) -> list[Craft]:
        """The crafts of its own it has set aside, oldest first."""
        return self._select("answer = 'yes' AND archived_at IS NOT NULL")

    def set_aside_idle(
        self, at: datetime, last_go: Callable[[str], datetime | None]
    ) -> list[Craft]:
        """Set aside each craft idle for SET_ASIDE_AFTER (from its last go, taking up or
        yes, whichever is latest): those set aside."""
        idle = []
        for craft in self.own():
            since = max(
                moment
                for moment in (
                    last_go(craft.name),
                    craft.taken_up_at,
                    craft.answered_at or craft.asked_at,
                )
                if moment is not None
            )
            if at - since >= SET_ASIDE_AFTER:
                idle.append(craft)
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE crafts SET archived_at = ? WHERE id = ?",
                [(db_time(at), craft.id) for craft in idle],
            )
        return [replace(craft, set_aside_at=at) for craft in idle]

    def take_up(self, name: str, at: datetime) -> Craft | None:
        """Take a set-aside craft up again, if there is room: the craft, or None."""
        found = [craft for craft in self.set_aside() if craft.name == name]
        if not found or len(self.own()) >= MAX_OWN_CRAFTS:
            return None
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE crafts SET archived_at = NULL, taken_up_at = ? WHERE id = ?",
                (db_time(at), found[0].id),
            )
        return replace(found[0], set_aside_at=None, taken_up_at=at)

    def answer(self, craft_id: int, yes: bool, at: datetime) -> Craft | None:
        """Keep the owner's answer: the ask, answered, or None if it is not waiting."""
        waiting = self.waiting()
        if waiting is None or waiting.id != craft_id:
            return None
        answer: Answer = "yes" if yes else "no"
        with transaction(self.conn):
            # Only if no answer was saved meanwhile (a second quick submit), so one
            # answer can never overwrite another.
            saved = self.conn.execute(
                """
                UPDATE crafts SET answer = ?, answered_at = ?
                WHERE id = ? AND answer IS NULL
                """,
                (answer, db_time(at), craft_id),
            ).rowcount
        if not saved:
            return None
        return replace(waiting, answer=answer, answered_at=at)

    def untold(self) -> list[Craft]:
        """Answers the resident has not heard yet, oldest first."""
        return self._select("answer IS NOT NULL AND told_at IS NULL")

    def told(self, craft: Craft, at: datetime) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE crafts SET told_at = ? WHERE id = ?", (db_time(at), craft.id)
            )

    def activities_at(self, place: str) -> tuple[Activity, ...]:
        """The activities its own crafts add to a place, by the place's key."""
        return tuple(
            practice_activity(craft) for craft in self.own() if craft.place == place
        )

    def add_note(self, at: datetime, craft: str, text: str) -> PracticeNote | None:
        """Keep a note, whole sentences within MAX_NOTE_CHARS; None if none fit."""
        words = whole_sentences(text, MAX_NOTE_CHARS)
        if not words:
            return None
        with transaction(self.conn):
            row = self.conn.execute(
                "INSERT INTO practice_notes (at, craft, text) VALUES (?, ?, ?) "
                f"RETURNING {columns(PracticeNote)}",
                (db_time(at), craft, words),
            ).fetchone()
        return from_row(PracticeNote, row)

    def notes(self, craft: str, limit: int) -> list[PracticeNote]:
        """The latest notes on one craft, oldest first."""
        rows = self.conn.execute(
            f"""
            SELECT {columns(PracticeNote)} FROM practice_notes
            WHERE craft = ? ORDER BY at DESC, id DESC LIMIT ?
            """,
            (craft, limit),
        ).fetchall()
        return [from_row(PracticeNote, row) for row in reversed(rows)]

    def notes_between(self, start: datetime, end: datetime) -> list[PracticeNote]:
        """Every note from `start` up to `end`, oldest first."""
        rows = self.conn.execute(
            f"""
            SELECT {columns(PracticeNote)} FROM practice_notes
            WHERE at >= ? AND at < ? ORDER BY at, id
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        return [from_row(PracticeNote, row) for row in rows]

    def _said_no_lately(self, name: str, at: datetime) -> bool:
        real = self._real_time
        return any(
            craft.answered_at is not None
            and real(at) - real(craft.answered_at) < ASK_AGAIN_AFTER
            for craft in self._select("answer = 'no' AND name = ?", (name,))
        )

    def _select(self, where: str, values: Sequence[object] = ()) -> list[Craft]:
        rows = self.conn.execute(
            f"SELECT {_CRAFT_COLUMNS} FROM crafts WHERE {where} ORDER BY asked_at, id",
            values,
        ).fetchall()
        return [from_row(Craft, row) for row in rows]


def _plain_name(name: str) -> bool:
    return (
        0 < len(name) <= MAX_NAME_CHARS
        and len(name.split()) <= MAX_NAME_WORDS
        and _NAME.fullmatch(name) is not None
    )
