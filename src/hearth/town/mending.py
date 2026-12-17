"""The workshop's shelf of half-mended things.

A broken find can go on the shelf while it has room (SHELF_ROOM). Plain code gives
each thing LEAST_GOES to MOST_GOES goes at the workbench; the resident works on one
at a time (see next_up_on), and the last go mends it into its collection. It may
instead put a thing in storage (throwing it away, said kindly), to give up on it or
to make room for another.
"""

import random
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from hearth.storage import columns, db_time, from_row, transaction
from hearth.town.finds import Finds, Found

# How many things the shelf holds, and how many goes mending one takes.
SHELF_ROOM = 5
LEAST_GOES = 2
MOST_GOES = 5


@dataclass(frozen=True, slots=True)
class HalfMended:
    """Something on the shelf of half-mended things, or once there: its find, the goes
    mending it takes and has had, its latest note, and whether it was chosen next."""

    found: Found
    goes: int
    had: int
    note: str | None
    chosen: bool
    shelved_at: datetime
    mended_at: datetime | None

    @property
    def last_go(self) -> bool:
        """Whether its next go mends it."""
        return self.had + 1 >= self.goes


@dataclass(frozen=True, slots=True)
class Go:
    """A go at mending something: the thing as it is after it, and what was let go
    from its collection to make room for it, if anything."""

    thing: HalfMended
    let_go: Found | None


def next_up_on(shelf: Sequence[HalfMended]) -> HalfMended | None:
    """What its next go at the workbench works on, of `shelf`: the one it chose, else
    the one it has had the most goes at, else the one on the shelf longest."""
    chosen = [thing for thing in shelf if thing.chosen]
    if chosen:
        return chosen[0]
    # max keeps the first of equals, so the one on the shelf longest.
    return max(shelf, key=lambda thing: thing.had, default=None)


def room_on(shelf: Sequence[HalfMended]) -> bool:
    """Whether `shelf` has room for another thing."""
    return len(shelf) < SHELF_ROOM


def goes_to_mend(rng: random.Random) -> int:
    """How many goes mending a thing takes, from LEAST_GOES to MOST_GOES."""
    return rng.randint(LEAST_GOES, MOST_GOES)


def stage(thing: HalfMended) -> str:
    """How far along mending a thing on the shelf is: "not_started", "partway", or
    "nearly" when one more go should do it. The site says each in its own words."""
    if thing.had == 0:
        return "not_started"
    if thing.last_go:
        return "nearly"
    return "partway"


# Each stage (see stage) as the resident is told it.
HOW_FAR = {
    "not_started": "not started yet",
    "partway": "partway",
    "nearly": "one more go should do it",
}


def how_far(thing: HalfMended) -> str:
    """How far along mending a thing on the shelf is, in words, as the resident is
    told it: never by its number of goes."""
    return HOW_FAR[stage(thing)]


# The mending table's columns of a half-mended thing; its find is read from finds.
_COLUMNS = columns(HalfMended, leave_out={"found"})


class Mending:
    """The shelf of half-mended things (the mending table, with the finds on it)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.finds = Finds(conn, ())

    def shelf(self) -> list[HalfMended]:
        """What is on the shelf, the one put there longest ago first."""
        return self._select("status = 'mending'")

    def has_room(self) -> bool:
        """Whether the shelf has room for another thing."""
        return room_on(self.shelf())

    def take_held(self, at: datetime, goes: int) -> HalfMended | None:
        """Put what the resident is holding on the shelf, mending it to take `goes`
        goes (see goes_to_mend), if it is broken and the shelf has room: what went
        on it, if anything."""
        if not self.has_room():
            return None
        with transaction(self.conn):
            found = self.finds.take_held_to_mend(at)
            if found is None:
                return None
            row = self.conn.execute(
                "INSERT INTO mending (find, goes, shelved_at) VALUES (?, ?, ?) "
                f"RETURNING {_COLUMNS}",
                (found.id, goes, db_time(at)),
            ).fetchone()
        return from_row(HalfMended, row, found=found)

    def choose(self, thing: HalfMended) -> None:
        """Choose `thing` to work on next (see next_up)."""
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE mending SET chosen = (find = ?)", (thing.found.id,)
            )

    def next_up(self) -> HalfMended | None:
        """What its next go at the workbench works on (see next_up_on)."""
        return next_up_on(self.shelf())

    def work(
        self,
        thing: HalfMended,
        note: str | None,
        at: datetime,
        let_go: str | None = None,
    ) -> Go:
        """A go at mending `thing`, with its note on it, if it wrote one. Its last
        go mends it: it is kept in its collection, which lets one go if it is full
        (the one named `let_go`, if it is there, else the one it has paid least mind
        to: see finds). Raises ValueError for a thing not on the shelf."""
        going = None
        with transaction(self.conn):
            current = self._one(thing.found.id)
            if current is None or current.found.status != "mending":
                raise ValueError(
                    f"{thing.found.name} is not on the shelf of half-mended things"
                )
            mended = current.last_go
            row = self.conn.execute(
                f"""
                UPDATE mending SET had = had + 1, note = COALESCE(?, note),
                    mended_at = ?,
                    chosen = chosen AND NOT ?
                WHERE find = ?
                RETURNING {_COLUMNS}
                """,
                (note, db_time(at) if mended else None, mended, thing.found.id),
            ).fetchone()
            found = current.found
            if mended:
                going = self.finds.make_room(at, let_go)
                found = self.finds.keep_mended(current.found, at)
        return Go(from_row(HalfMended, row, found=found), going)

    def mended(self) -> list[HalfMended]:
        """Everything it has mended, the one mended longest ago first."""
        return sorted(
            self._select("mended_at IS NOT NULL"),
            key=lambda thing: thing.mended_at or thing.shelved_at,
        )

    def store(self, thing: HalfMended, at: datetime) -> None:
        """Put `thing` in storage, off the shelf for good: given up on, or to make
        room for another. Raises ValueError for a thing not on the shelf."""
        with transaction(self.conn):
            self.finds.store(thing.found, at)
            self.conn.execute(
                "UPDATE mending SET chosen = 0 WHERE find = ?", (thing.found.id,)
            )

    def _one(self, find: int) -> HalfMended | None:
        found = self._select("id = ?", (find,))
        return found[0] if found else None

    def _select(self, where: str, values: Sequence[Any] = ()) -> list[HalfMended]:
        rows = self.conn.execute(
            f"""
            SELECT {columns(Found)}, {_COLUMNS}
            FROM mending JOIN finds ON finds.id = mending.find
            WHERE {where} ORDER BY shelved_at, find
            """,
            values,
        ).fetchall()
        return [from_row(HalfMended, row, found=from_row(Found, row)) for row in rows]
