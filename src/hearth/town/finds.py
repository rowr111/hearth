"""Things to find in the town.

content/finds.toml lists what the resident can come across, each in one place. There
are two kinds. An object is found once: the resident holds it until it decides whether
to keep it or put it back, and one put back can turn up again later. A sight is only
noticed, and can come again after a few days.

Exploring activities have a chance of coming across something when they finish (their
`may_find`). Plain code picks what, from what is possible in that place at that time
of day, and at most MAX_FINDS_PER_DAY times a day, so finds stay rare and the list
lasts. While the resident is holding something, it only notices sights.
"""

import random
import sqlite3
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from hearth.storage import db_time, parse_db_time
from hearth.town.clock import part_of_day, reflection_day, reflection_span, to_local
from hearth.town.world import PARTS_OF_DAY, Town

type Kind = Literal["object", "sight"]
KINDS: tuple[Kind, ...] = ("object", "sight")

type Status = Literal["held", "kept", "left", "seen"]

MAX_FINDS_PER_DAY = 2
# A sight can come again after this long; an object put back can turn up again after
# LEFT_RETURNS_AFTER.
SIGHT_AGAIN_AFTER = timedelta(days=3)
LEFT_RETURNS_AFTER = timedelta(days=7)


class FindsError(Exception):
    """The list of finds (content/finds.toml) has a mistake in it."""


@dataclass(frozen=True, slots=True)
class Find:
    """Something in the list. `name` is how it is listed ("a rusty key"), `text` how
    coming across it reads ("a rusty key half buried in the mud"), and `place` the
    internal key of where it can be found, never shown."""

    name: str
    place: str
    kind: Kind
    text: str
    when: frozenset[str] = frozenset()

    def possible_in(self, part_of_day: str) -> bool:
        return not self.when or part_of_day in self.when


@dataclass(frozen=True, slots=True)
class Found:
    """Something the resident came across. `id` is internal and never shown."""

    id: int
    name: str
    place: str
    kind: Kind
    at: datetime
    status: Status
    decided_at: datetime | None
    looked_at: datetime | None


def load_finds(path: Path, town: Town) -> tuple[Find, ...]:
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        raise FindsError(f"No list of finds at {path}.") from None
    except tomllib.TOMLDecodeError as error:
        raise FindsError(f"{path.name} is not valid TOML: {error}") from error
    return parse_finds(data, town)


def parse_finds(data: Mapping[str, Any], town: Town) -> tuple[Find, ...]:
    raw_finds = data.get("finds", [])
    if not isinstance(raw_finds, list):
        raise FindsError("'finds' must be a list of [[finds]] entries.")
    finds = tuple(
        _parse_find(raw, town, f"find {number}")
        for number, raw in enumerate(raw_finds, start=1)
    )
    names = [find.name for find in finds]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise FindsError(f"These finds share a name: {repeated}.")
    return finds


def _parse_find(raw: Any, town: Town, where: str) -> Find:
    if not isinstance(raw, Mapping):
        raise FindsError(f"In {where}: a find must be a table.")
    place = raw.get("place")
    if place not in town.places:
        raise FindsError(
            f"In {where}, 'place' must be one of the places: {sorted(town.places)}."
        )
    kind = raw.get("kind")
    if kind not in KINDS:
        raise FindsError(f"In {where}, 'kind' must be one of {KINDS}.")
    when = raw.get("when", [])
    if not isinstance(when, list) or not set(when) <= PARTS_OF_DAY:
        raise FindsError(
            f"In {where}, 'when' must list parts of the day from {sorted(PARTS_OF_DAY)}."
        )
    return Find(
        name=_text(raw, "name", where),
        place=place,
        kind=kind,
        text=_text(raw, "text", where),
        when=frozenset(when),
    )


def _text(raw: Mapping[str, Any], key: str, where: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise FindsError(f"In {where}, '{key}' must be some text.")
    return value.strip()


class Finds:
    def __init__(self, conn: sqlite3.Connection, finds: Sequence[Find]) -> None:
        self.conn = conn
        self.finds = tuple(finds)
        self._by_name = {find.name: find for find in self.finds}

    def find(self, name: str) -> Find | None:
        """A find in the list by name, if it is still there."""
        return self._by_name.get(name)

    def come_across(self, place: str, at: datetime, rng: random.Random) -> Find | None:
        """Come across something in a place, if anything is left to find there now.

        An object is then held; a sight is only seen.
        """
        if self._found_on(reflection_day(at)) >= MAX_FINDS_PER_DAY:
            return None
        part = part_of_day(to_local(at))
        holding = self.held() is not None
        possible = [
            find
            for find in self.finds
            if find.place == place
            and find.possible_in(part)
            and not (holding and find.kind == "object")
            and self._findable(find, at)
        ]
        if not possible:
            return None
        find = rng.choice(possible)
        status: Status = "held" if find.kind == "object" else "seen"
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO finds (name, place, kind, at, status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (find.name, find.place, find.kind, db_time(at), status),
            )
        return find

    def held(self) -> Found | None:
        """What the resident is holding, if anything."""
        found = self._select("status = 'held'")
        return found[-1] if found else None

    def keep_held(self, at: datetime) -> Found | None:
        """Keep what it is holding. Returns what it kept, if anything."""
        return self._decide("kept", at)

    def leave_held(self, at: datetime) -> Found | None:
        """Put back what it is holding. Returns what it put back, if anything."""
        return self._decide("left", at)

    def kept(self) -> list[Found]:
        """Everything it has kept, oldest first."""
        return self._select("status = 'kept'")

    def next_to_look_over(self) -> Found | None:
        """The kept find it looked over longest ago, or one it never has."""
        kept = self.kept()
        if not kept:
            return None
        return min(kept, key=lambda f: (f.looked_at is not None, f.looked_at, f.at))

    def looked_over(self, found: Found, at: datetime) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE finds SET looked_at = ? WHERE id = ?", (db_time(at), found.id)
            )

    def _decide(self, status: Status, at: datetime) -> Found | None:
        held = self.held()
        if held is None:
            return None
        with self.conn:
            self.conn.execute(
                "UPDATE finds SET status = ?, decided_at = ? WHERE id = ?",
                (status, db_time(at), held.id),
            )
        return held

    def _findable(self, find: Find, at: datetime) -> bool:
        """Whether a find can turn up now, given what has happened to it before."""
        found = [f for f in self._select("name = ?", (find.name,)) if f.at <= at]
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
        at 4 am)."""
        start, end = reflection_span(day)
        [(count,)] = self.conn.execute(
            "SELECT COUNT(*) FROM finds WHERE at >= ? AND at < ?",
            (db_time(start), db_time(end)),
        ).fetchall()
        return count

    def _select(self, where: str, values: Sequence[Any] = ()) -> list[Found]:
        rows = self.conn.execute(
            f"""
            SELECT id, name, place, kind, at, status, decided_at, looked_at
            FROM finds WHERE {where} ORDER BY at, id
            """,
            values,
        ).fetchall()
        return [
            Found(
                id=row["id"],
                name=row["name"],
                place=row["place"],
                kind=row["kind"],
                at=parse_db_time(row["at"]),
                status=row["status"],
                decided_at=_time_or_none(row["decided_at"]),
                looked_at=_time_or_none(row["looked_at"]),
            )
            for row in rows
        ]


def _time_or_none(value: str | None) -> datetime | None:
    return parse_db_time(value) if value is not None else None
