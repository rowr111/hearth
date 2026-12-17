"""Things to find in the town.

An object is picked up and held until the resident keeps it or puts it back; a sight
is only noticed. Exploring activities may come across one as they finish (their
`may_find`), at most MAX_FINDS_PER_DAY a day. The model makes up what it is (see
thinking.finder), or content/finds.toml lists one; about BROKEN_SHARE of made-up
objects are broken, to keep as they are or mend at the workshop (see mending).

Its collection, on the den's shelf, holds at most COLLECTION_SIZE things; keeping
more means letting one go. A gift (see gifts) waits in the willow's hollow until it
is taken out, then is held as any find; food is eaten or put back, never kept, and
gifts do not count toward the day's finds.
"""

import random
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from hearth.config import CONTENT_DIR
from hearth.errors import HearthError
from hearth.storage import (
    db_time,
    exists,
    how_many,
    parse_db_time,
    parse_db_time_or_none,
    times_by_key,
    transaction,
)
from hearth.toml_files import choice, entry_list, load_toml, repeated, text
from hearth.town.clock import part_of_day, reflection_day, reflection_span
from hearth.town.content import fits_part, parts_of_day
from hearth.town.gifts import HOLLOW_PLACE, GiftKind, Offering
from hearth.town.world import Town

# The town's things to find.
FINDS_FILE = CONTENT_DIR / "finds.toml"

type Kind = Literal["object", "sight"]
KINDS: tuple[Kind, ...] = ("object", "sight")

type Status = Literal[
    "waiting", "held", "kept", "left", "seen", "mending", "stored", "eaten"
]

MAX_FINDS_PER_DAY = 2
# A sight can come again after this long; an object put back can turn up again after
# LEFT_RETURNS_AFTER.
SIGHT_AGAIN_AFTER = timedelta(days=3)
LEFT_RETURNS_AFTER = timedelta(days=7)
# How many things its collection holds.
COLLECTION_SIZE = 12
# About how many of the finds are objects, the rest sights (the list has 12 of 21).
OBJECT_SHARE = 0.55
# About how many of the objects the model makes up are broken.
BROKEN_SHARE = 1 / 3
# In SQL: the gifts waiting in the hollow, those taken out, and what it has kept.
_WAITING = "status = 'waiting'"
_GIFTS = "gift IS NOT NULL AND status != 'waiting'"
_KEPT = "status = 'kept'"
# How long a made-up find is not made up again, nor one much like it, besides what
# is in its collection or on the shelf of half-mended things.
RECENT_WITHIN = timedelta(days=7)


class FindsError(HearthError):
    """The list of finds (content/finds.toml) has a mistake in it."""


@dataclass(frozen=True, slots=True)
class Find:
    """Something in the list, or made up: how it is listed (`name`, "a rusty key"),
    how coming across it reads (`text`), and where (`place`, an internal key).
    `wrong` says what is wrong with a broken object; nothing listed is broken."""

    name: str
    place: str
    kind: Kind
    text: str
    when: frozenset[str] = frozenset()
    wrong: str | None = None

    def possible_in(self, part_of_day: str) -> bool:
        return fits_part(self.when, part_of_day)


@dataclass(frozen=True, slots=True)
class Found:
    """Something the resident came across. `made_up` says whether the model made it
    up, else it is listed; a gift says its kind (`gift`) and who gave it
    (`given_by`, None when anonymous). `id` is internal and never shown."""

    id: int
    name: str
    place: str
    kind: Kind
    text: str
    wrong: str | None
    made_up: bool
    at: datetime
    status: Status
    decided_at: datetime | None
    looked_at: datetime | None
    gift: GiftKind | None
    given_by: str | None


# A find's columns, as found_from reads them.
FOUND_COLUMNS = (
    "id, name, place, kind, text, wrong, made_up, at, status, decided_at, looked_at, "
    "gift, given_by"
)


def found_from(row: sqlite3.Row) -> Found:
    """A find, from a row with its columns (FOUND_COLUMNS)."""
    return Found(
        id=row["id"],
        name=row["name"],
        place=row["place"],
        kind=row["kind"],
        text=row["text"],
        wrong=row["wrong"],
        made_up=bool(row["made_up"]),
        at=parse_db_time(row["at"]),
        status=row["status"],
        decided_at=parse_db_time_or_none(row["decided_at"]),
        looked_at=parse_db_time_or_none(row["looked_at"]),
        gift=row["gift"],
        given_by=row["given_by"],
    )


def kind_to_find(holding: bool, rng: random.Random) -> Kind:
    """Which kind of thing to come across: only a sight while something is held,
    else an object about OBJECT_SHARE of the time."""
    if holding or rng.random() >= OBJECT_SHARE:
        return "sight"
    return "object"


def broken_to_find(kind: Kind, rng: random.Random) -> bool:
    """Whether the thing to come across is broken: only an object, about
    BROKEN_SHARE of the time."""
    return kind == "object" and rng.random() < BROKEN_SHARE


def load_finds(path: Path, town: Town) -> tuple[Find, ...]:
    data = load_toml(path, FindsError, missing=f"No list of finds at {path}.")
    return parse_finds(data, town)


def parse_finds(data: Mapping[str, Any], town: Town) -> tuple[Find, ...]:
    raw_finds = entry_list(data, "finds", FindsError)
    finds = tuple(
        _parse_find(raw, town, f"find {number}")
        for number, raw in enumerate(raw_finds, start=1)
    )
    shared = repeated(find.name for find in finds)
    if shared:
        raise FindsError(f"These finds share a name: {shared}.")
    return finds


def _parse_find(raw: Any, town: Town, where: str) -> Find:
    if not isinstance(raw, Mapping):
        raise FindsError(f"In {where}: a find must be a table.")
    return Find(
        name=text(raw, "name", where, FindsError),
        place=choice(raw, "place", where, FindsError, town.places),
        kind=choice(raw, "kind", where, FindsError, KINDS),
        text=text(raw, "text", where, FindsError),
        when=parts_of_day(raw, where, FindsError),
    )


class Finds:
    def __init__(self, conn: sqlite3.Connection, finds: Sequence[Find]) -> None:
        self.conn = conn
        self.finds = tuple(finds)

    def may_find(self, at: datetime) -> bool:
        """Whether anything more can be come across today (days begin at 4 am)."""
        return self._found_on(reflection_day(at)) < MAX_FINDS_PER_DAY

    def come_across(self, place: str, at: datetime, rng: random.Random) -> Find | None:
        """Come across something listed in a place, if anything is left to find
        there now and today has room: an object is then held, a sight only seen."""
        if not self.may_find(at):
            return None
        find = self.pick_listed(place, at, rng)
        if find is not None:
            self.record(find, at)
        return find

    def pick_listed(
        self, place: str, at: datetime, rng: random.Random, kind: Kind | None = None
    ) -> Find | None:
        """Something listed that could be come across in a place now, of `kind`
        when one can be, else of any kind that can (never an object while one is
        held); or None if nothing listed is left to find there now."""
        part = part_of_day(at)
        holding = self.held() is not None
        possible = [
            find
            for find in self.finds
            if find.place == place
            and find.possible_in(part)
            and not (holding and find.kind == "object")
            and self._findable(find, at)
        ]
        wanted = [find for find in possible if find.kind == kind]
        if wanted or possible:
            return rng.choice(wanted or possible)
        return None

    def record(self, find: Find, at: datetime, made_up: bool = False) -> Found:
        """Keep what it came across: an object is then held, broken or not; a
        sight is only seen."""
        status: Status = "held" if find.kind == "object" else "seen"
        with transaction(self.conn):
            cursor = self.conn.execute(
                """
                INSERT INTO finds (name, place, kind, text, wrong, made_up, at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    find.name,
                    find.place,
                    find.kind,
                    find.text,
                    find.wrong,
                    int(made_up),
                    db_time(at),
                    status,
                ),
            )
        [found] = self._select("id = ?", (cursor.lastrowid,))
        return found

    def leave_gift(self, offering: Offering, by: str | None, at: datetime) -> Found:
        """Leave one of the day's offerings in the willow's hollow, as a gift from
        `by` (an internal key, 'keeper' or a person's id), or anonymously (None).
        It waits there until the resident takes it out."""
        with transaction(self.conn):
            cursor = self.conn.execute(
                """
                INSERT INTO finds (
                    name, place, kind, text, wrong, made_up, at, status, gift,
                    given_by
                )
                VALUES (?, ?, 'object', ?, ?, ?, ?, 'waiting', ?, ?)
                """,
                (
                    offering.name,
                    HOLLOW_PLACE,
                    offering.text,
                    offering.wrong,
                    int(offering.made_up),
                    db_time(at),
                    offering.kind,
                    by,
                ),
            )
        [found] = self._select("id = ?", (cursor.lastrowid,))
        return found

    def collection_full(self) -> bool:
        """Whether its collection holds all it can, so keeping more means letting
        one go."""
        return self.how_many_kept() >= COLLECTION_SIZE

    def let_go(self, found: Found, at: datetime) -> None:
        """Let something kept go, to make room: it is put back where it was found."""
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE finds SET status = 'left', decided_at = ? WHERE id = ?",
                (db_time(at), found.id),
            )

    def least_cared_for(self) -> Found | None:
        """The kept thing it has paid least mind to lately: the one it kept or last
        looked over longest ago."""
        kept = self.kept()
        if not kept:
            return None
        return min(kept, key=lambda f: f.looked_at or f.decided_at or f.at)

    def make_room(self, at: datetime, named: str | None = None) -> Found | None:
        """If its collection is full, let one thing in it go, to keep another: the
        one `named`, if it is there, else the one it has paid least mind to. What
        was let go, if anything."""
        if not self.collection_full():
            return None
        chosen = [f for f in self.kept() if f.name == named]
        going = chosen[-1] if chosen else self.least_cared_for()
        if going is not None:
            self.let_go(going, at)
        return going

    def to_avoid(self, at: datetime) -> list[str]:
        """The names a made-up find must not be like: what is in its collection and
        on the workshop's shelf of half-mended things, what it came across lately,
        and the listed finds."""
        lately = [
            f.name
            for f in self._select("at >= ?", (db_time(at - RECENT_WITHIN),))
            if f.status not in ("kept", "mending")
        ]
        shelves = [f.name for f in self._select("status IN ('kept', 'mending')")]
        names = shelves + lately + [f.name for f in self.finds]
        return list(dict.fromkeys(names))

    def held(self) -> Found | None:
        """What the resident is holding, if anything."""
        found = self._select("status = 'held'")
        return found[-1] if found else None

    def waiting(self) -> list[Found]:
        """The gifts waiting in the willow's hollow, oldest first."""
        return self._select(_WAITING)

    def any_waiting(self) -> bool:
        return exists(self.conn, "finds", _WAITING)

    def how_many_waiting(self) -> int:
        return how_many(self.conn, "finds", _WAITING)

    def gifts(self) -> list[Found]:
        """Every gift it has taken out of the hollow, oldest first."""
        return self._select(_GIFTS)

    def any_gifts(self) -> bool:
        return exists(self.conn, "finds", _GIFTS)

    def gift_times(self, by: str | None = None) -> dict[str, list[datetime]]:
        """When each giver left each gift in the hollow by name, taken out yet or
        not, oldest first, by internal key (one left anonymously is no one's); only
        `by`'s, if given (see friendship)."""
        rows = self.conn.execute(
            "SELECT given_by AS key, at FROM finds "
            "WHERE gift IS NOT NULL AND given_by IS NOT NULL "
            "AND (? IS NULL OR given_by = ?) ORDER BY at, id",
            (by, by),
        )
        return times_by_key(rows)

    def take_waiting(self) -> Found | None:
        """Take the gift that has waited in the hollow longest into its paws: it is
        then held, as anything it finds is. Returns what it took; None if nothing
        waits, or it is holding something already."""
        waiting = self.waiting()
        if not waiting or self.held() is not None:
            return None
        oldest = waiting[0]
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE finds SET status = 'held' WHERE id = ?", (oldest.id,)
            )
        [taken] = self._select("id = ?", (oldest.id,))
        return taken

    def keep_held(self, at: datetime) -> Found | None:
        """Keep what it is holding, unless it is food, which is eaten or put back,
        never kept. Returns what it kept, if anything."""
        held = self.held()
        if held is not None and held.gift == "food":
            return None
        return self._decide("kept", at)

    def eat_held(self, at: datetime) -> Found | None:
        """Eat what it is holding, if it is food. Returns what it ate, if
        anything."""
        held = self.held()
        if held is None or held.gift != "food":
            return None
        return self._decide("eaten", at)

    def leave_held(self, at: datetime) -> Found | None:
        """Put back what it is holding. Returns what it put back, if anything."""
        return self._decide("left", at)

    def take_held_to_mend(self, at: datetime) -> Found | None:
        """Take what it is holding to the shelf of half-mended things, if it is
        broken (see mending). Returns what it took, if anything."""
        held = self.held()
        if held is None or held.wrong is None:
            return None
        return self._decide("mending", at)

    def keep_mended(self, found: Found, at: datetime) -> None:
        """Keep something it mended, from the shelf of half-mended things, in its
        collection (making room there is the caller's: see make_room)."""
        self._from_mending(found, "kept", at)

    def store(self, found: Found, at: datetime) -> None:
        """Put something from the shelf of half-mended things in storage, for
        good."""
        self._from_mending(found, "stored", at)

    def _from_mending(self, found: Found, status: Status, at: datetime) -> None:
        with transaction(self.conn):
            cursor = self.conn.execute(
                """
                UPDATE finds SET status = ?, decided_at = ?
                WHERE id = ? AND status = 'mending'
                """,
                (status, db_time(at), found.id),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"{found.name} is not on the shelf of half-mended things")

    def kept(self) -> list[Found]:
        """Everything it has kept, oldest first."""
        return self._select(_KEPT)

    def any_kept(self) -> bool:
        return exists(self.conn, "finds", _KEPT)

    def how_many_kept(self) -> int:
        return how_many(self.conn, "finds", _KEPT)

    def next_to_look_over(self) -> Found | None:
        """The kept find it looked over longest ago, or one it never has."""
        kept = self.kept()
        if not kept:
            return None
        return min(kept, key=lambda f: (f.looked_at is not None, f.looked_at, f.at))

    def looked_over(self, found: Found, at: datetime) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE finds SET looked_at = ? WHERE id = ?", (db_time(at), found.id)
            )

    def _decide(self, status: Status, at: datetime) -> Found | None:
        held = self.held()
        if held is None:
            return None
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE finds SET status = ?, decided_at = ? WHERE id = ?",
                (status, db_time(at), held.id),
            )
        return held

    def _findable(self, find: Find, at: datetime) -> bool:
        """Whether a find can turn up now, given what has happened to it before (a
        gift of the same name is another thing)."""
        found = [
            f
            for f in self._select("name = ? AND gift IS NULL", (find.name,))
            if f.at <= at
        ]
        if not found:
            return True
        last = found[-1]
        if find.kind == "sight":
            return at - last.at >= SIGHT_AGAIN_AFTER
        return (
            last.status == "left"
            and last.decided_at is not None
            and at - last.decided_at >= LEFT_RETURNS_AFTER
        )

    def _found_on(self, day: date) -> int:
        """How many things were come across on one of the town's days (days begin
        at 4 am), gifts left out."""
        start, end = reflection_span(day)
        return how_many(
            self.conn,
            "finds",
            "gift IS NULL AND at >= ? AND at < ?",
            (db_time(start), db_time(end)),
        )

    def _select(self, where: str, values: Sequence[Any] = ()) -> list[Found]:
        rows = self.conn.execute(
            f"SELECT {FOUND_COLUMNS} FROM finds WHERE {where} ORDER BY at, id",
            values,
        ).fetchall()
        return [found_from(row) for row in rows]
