"""Crafts the resident chooses to learn, with the owner's approval.

In nightly reflection the resident may ask to learn a new craft: a plain short name,
a reason, a quote from its day as evidence (as its own lines need, see character),
and a place in town to practice it. Plain code checks the ask, and the owner answers
it on the note page. A yes turns the craft into an activity ("practice whittling") at
that place, made from one template and kept in the database: never code, and never
added without the owner's yes.

After each go at a craft that leaves no written work of its own, the resident writes
itself a short note on how it went (see writer). The notes are kept here, so later
goes and its diary can build on them.

A craft of its own it has not practiced for SET_ASIDE_AFTER is set aside: it leaves
the town and frees its place under MAX_OWN_CRAFTS, but nothing about it is lost. In
nightly reflection the resident can take one up again, when there is room, without
asking the owner again, since they said yes once; it then has SET_ASIDE_AFTER from
then before it can be set aside again.
"""

import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from hearth.resident.evidence import borne_out_by
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none, transaction
from hearth.town.moves import SKILLS, Activity
from hearth.town.world import Town
from hearth.words import one_line, whole_sentences

# The owner's answer to its ask to learn a craft.
type Answer = Literal["yes", "no"]

# At most this many crafts of its own, and one ask waiting at a time. A craft the
# owner said no to is not asked for again until ASK_AGAIN_AFTER has passed, in real
# time.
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
    """A craft the resident asked to learn. `id` and `place` are internal and never
    shown. `answer` is None while it waits for one, then "yes" or "no". `set_aside_at`
    is when a craft of its own was set aside, if it is, and `taken_up_at` when it
    was last taken up again after being set aside, if ever."""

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
    """A craft reflection asks for. `place` is the internal key of where it would
    practice it."""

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


class Crafts:
    def __init__(
        self,
        conn: sqlite3.Connection,
        town: Town,
        real_time: Callable[[datetime], datetime] | None = None,
    ) -> None:
        """`real_time` gives the real moment of a town moment (see clock): the wait
        before asking again after a no is a real week, since it is about the owner."""
        self.conn = conn
        self.town = town
        self._real_time = real_time

    def ask(
        self, proposed: ProposedCraft, day_texts: Sequence[str], at: datetime
    ) -> Craft | None:
        """Take in an ask, if it passes every check: a plain short name; not a craft
        it has, or was told no to within ASK_AGAIN_AFTER; a real place where no
        activity has that label yet; a reason; evidence from its day
        (`day_texts`); and room under MAX_OWN_CRAFTS with nothing else waiting.
        Returns the ask, or None if it was not taken."""
        name = one_line(proposed.name).lower()
        reason = one_line(proposed.reason)
        evidence = one_line(proposed.evidence)
        place = self.town.places.get(proposed.place)
        if (
            place is None
            or not _plain_name(name)
            or not 0 < len(reason) <= MAX_REASON_CHARS
            or not borne_out_by(evidence, day_texts)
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
            [(craft_id,)] = self.conn.execute(
                """
                INSERT INTO crafts (name, place, reason, evidence, asked_at)
                VALUES (?, ?, ?, ?, ?) RETURNING id
                """,
                (name, place.key, reason, evidence, db_time(at)),
            ).fetchall()
        return Craft(craft_id, name, place.key, reason, evidence, at)

    def waiting(self) -> Craft | None:
        """The ask waiting for the owner's answer, if any."""
        found = self._select("answer IS NULL")
        return found[-1] if found else None

    def own(self) -> list[Craft]:
        """The crafts of its own in use: every ask the owner said yes to, not set
        aside, oldest first."""
        return self._select("answer = 'yes' AND archived_at IS NULL")

    def set_aside(self) -> list[Craft]:
        """The crafts of its own it has set aside, oldest first."""
        return self._select("answer = 'yes' AND archived_at IS NOT NULL")

    def set_aside_idle(
        self, at: datetime, last_go: Callable[[str], datetime | None]
    ) -> list[Craft]:
        """Set aside each craft of its own with no go (`last_go` says when its last
        was, if ever) for SET_ASIDE_AFTER since its last go, since it was last taken
        up again, or since the owner said yes, whichever was latest. Returns the
        crafts set aside now."""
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
        """Take a set-aside craft up again at `at`, if there is room for it under
        MAX_OWN_CRAFTS: it has SET_ASIDE_AFTER from then before it can be set aside
        again. Returns it, or None if it is not set aside or there is no room."""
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
        """The owner's answer to the waiting ask. Returns the ask, now answered, or
        None if that ask is not waiting."""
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
        """Keep a note on a go at a craft, as much of it as fits in MAX_NOTE_CHARS
        in whole sentences. Returns None if the note is empty, or its first
        sentence alone is far too long."""
        words = whole_sentences(text, MAX_NOTE_CHARS)
        if not words:
            return None
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO practice_notes (at, craft, text) VALUES (?, ?, ?)",
                (db_time(at), craft, words),
            )
        return PracticeNote(at, craft, words)

    def notes(self, craft: str, limit: int) -> list[PracticeNote]:
        """The latest notes on one craft, oldest first."""
        rows = self.conn.execute(
            """
            SELECT at, craft, text FROM practice_notes
            WHERE craft = ? ORDER BY at DESC, id DESC LIMIT ?
            """,
            (craft, limit),
        ).fetchall()
        return [_note(row) for row in reversed(rows)]

    def notes_between(self, start: datetime, end: datetime) -> list[PracticeNote]:
        """Every note from `start` up to `end`, oldest first."""
        rows = self.conn.execute(
            """
            SELECT at, craft, text FROM practice_notes
            WHERE at >= ? AND at < ? ORDER BY at, id
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        return [_note(row) for row in rows]

    def _said_no_lately(self, name: str, at: datetime) -> bool:
        real = self._real_time or (lambda moment: moment)
        return any(
            craft.answered_at is not None
            and real(at) - real(craft.answered_at) < ASK_AGAIN_AFTER
            for craft in self._select("answer = 'no' AND name = ?", (name,))
        )

    def _select(self, where: str, values: Sequence[object] = ()) -> list[Craft]:
        rows = self.conn.execute(
            f"""
            SELECT id, name, place, reason, evidence, asked_at, answer, answered_at,
                told_at, archived_at, taken_up_at
            FROM crafts WHERE {where} ORDER BY asked_at, id
            """,
            values,
        ).fetchall()
        return [
            Craft(
                id=row["id"],
                name=row["name"],
                place=row["place"],
                reason=row["reason"],
                evidence=row["evidence"],
                asked_at=parse_db_time(row["asked_at"]),
                answer=row["answer"],
                answered_at=parse_db_time_or_none(row["answered_at"]),
                told_at=parse_db_time_or_none(row["told_at"]),
                set_aside_at=parse_db_time_or_none(row["archived_at"]),
                taken_up_at=parse_db_time_or_none(row["taken_up_at"]),
            )
            for row in rows
        ]


def _plain_name(name: str) -> bool:
    return (
        0 < len(name) <= MAX_NAME_CHARS
        and len(name.split()) <= MAX_NAME_WORDS
        and _NAME.fullmatch(name) is not None
    )


def _note(row: sqlite3.Row) -> PracticeNote:
    return PracticeNote(parse_db_time(row["at"]), row["craft"], row["text"])
