"""Every named piece of the resident's saved state, kept as JSON in the state table,
so a restart carries on where it left off."""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Self

from hearth.resident.growth import Snapshot
from hearth.resident.needs import Needs
from hearth.storage import (
    db_day,
    db_time,
    load_state_value,
    parse_db_day,
    parse_db_time,
    parse_db_time_or_none,
    save_state,
)
from hearth.town.clock import Pace
from hearth.town.weather import Weather, still_counts
from hearth.town.world import Town, Underway, WorldState


@dataclass(frozen=True, slots=True)
class Saved[T]:
    """One named piece of saved state, and how it is written as JSON and read back."""

    name: str
    to_json: Callable[[T], Any]
    from_json: Callable[[Any], T | None]

    def load(self, conn: sqlite3.Connection) -> T | None:
        """The piece as last saved, or None if it never was or was cleared."""
        data = load_state_value(conn, self.name)
        return None if data is None else self.from_json(data)

    def save(self, conn: sqlite3.Connection, value: T | None, at: datetime) -> None:
        """Save `value`, or clear the piece with None, in a transaction of its own
        (wrap related ones in another)."""
        save_state(conn, self.name, None if value is None else self.to_json(value), at)


@dataclass(frozen=True, slots=True)
class OnTheBench:
    """The work, by its number, it chose from the gallery's bench, and when it sat
    down, as the activity under way began, which tells it from an earlier choice."""

    work: int
    at: datetime

    def to_json(self) -> dict[str, Any]:
        return {"work": self.work, "at": db_time(self.at)}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        return cls(int(data["work"]), parse_db_time(data["at"]))


@dataclass(frozen=True, slots=True)
class Happenings:
    """When the next happening comes, and the recent ones, each with when it
    happened, so none repeats soon."""

    next_at: datetime
    recent: tuple[tuple[datetime, str], ...]

    def to_json(self) -> dict[str, Any]:
        # In full, not to the second, so a restart carries on exactly.
        recent = [[at.isoformat(), text] for at, text in self.recent]
        return {"next": self.next_at.isoformat(), "recent": recent}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        recent = tuple(
            (datetime.fromisoformat(at), text) for at, text in data["recent"]
        )
        return cls(datetime.fromisoformat(data["next"]), recent)


@dataclass(frozen=True, slots=True)
class TownTime:
    """The town's time `at` the last save, and the real time then."""

    at: datetime
    real: datetime

    def to_json(self) -> dict[str, Any]:
        # In full, not to the second, so a restart carries on exactly.
        return {"at": self.at.isoformat(), "real": self.real.isoformat()}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        at, real = data["at"], data["real"]
        return cls(datetime.fromisoformat(at), datetime.fromisoformat(real))


@dataclass(frozen=True, slots=True)
class Spending:
    """What a day's model calls cost, in US dollars, and how many there were; what
    translating the pages cost is part of `usd`."""

    day: date
    usd: float = 0.0
    calls: int = 0
    translating_usd: float = 0.0

    def to_json(self) -> dict[str, Any]:
        return {
            "day": db_day(self.day),
            "spent_usd": self.usd,
            "calls": self.calls,
            "translating_usd": self.translating_usd,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        return cls(
            parse_db_day(data["day"]),
            float(data["spent_usd"]),
            int(data["calls"]),
            float(data["translating_usd"]),
        )


@dataclass(frozen=True, slots=True)
class Told:
    """What the resident is told: what it observes and how it feels. `at` is when,
    for what it was told at its latest turn, which a page in another language shows
    translated; None for what it is told now."""

    observation: str
    feelings: str
    at: datetime | None = None

    def to_json(self) -> dict[str, Any]:
        at = db_time(self.at) if self.at is not None else None
        return {"at": at, "observation": self.observation, "feelings": self.feelings}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        at = parse_db_time_or_none(data["at"])
        return cls(data["observation"], data["feelings"], at)


WORLD = Saved("world", WorldState.to_json, WorldState.from_json)
NEEDS = Saved("needs", Needs.to_json, Needs.from_json)
# How it was as the activity under way began, to measure the activity by.
MEASURING = Saved("measuring", Snapshot.to_json, Snapshot.from_json)
ON_THE_BENCH = Saved("bench", OnTheBench.to_json, OnTheBench.from_json)
WEATHER = Saved("weather", Weather.to_json, Weather.from_json)
HAPPENINGS = Saved("happenings", Happenings.to_json, Happenings.from_json)
# The last day it looked back on.
REFLECTION = Saved[date](
    "reflection",
    lambda day: {"day": db_day(day)},
    lambda data: parse_db_day(data["day"]),
)
TOWN_TIME = Saved("town time", TownTime.to_json, TownTime.from_json)
# Every pace the town's clock has run at (see TownClock).
TOWN_CLOCK = Saved[Sequence[Pace]](
    "town clock",
    lambda paces: [pace.to_json() for pace in paces],
    lambda data: [Pace.from_json(item) for item in data],
)
BUDGET = Saved("budget", Spending.to_json, Spending.from_json)
# What the mind was told at its latest turn, kept to be translated.
TOLD = Saved("told", Told.to_json, Told.from_json)


def load_state(
    conn: sqlite3.Connection, town: Town
) -> tuple[WorldState | None, Needs | None]:
    """The saved world, in the town as it is now, and needs, or None for each that
    has not been saved yet."""
    world = WORLD.load(conn)
    return (world.within(town) if world is not None else None, NEEDS.load(conn))


def on_the_bench(
    conn: sqlite3.Connection, underway: Underway | None
) -> OnTheBench | None:
    """What it chose from the gallery's bench for the activity `underway`, or
    None for none or a choice for an earlier one."""
    if underway is None:
        return None
    chosen = ON_THE_BENCH.load(conn)
    return chosen if chosen is not None and chosen.at == underway.started_at else None


def known_weather(conn: sqlite3.Connection, now: datetime) -> Weather | None:
    """The weather it last heard, if it still counts at `now` (real time)."""
    return still_counts(WEATHER.load(conn), now)
