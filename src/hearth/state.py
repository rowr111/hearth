"""The resident's saved state, as JSON in the database's state table: the world,
its needs, how it was as the activity under way began (to measure it by) and what
it chose from the gallery's bench. Saved as it changes, so a restart carries on
where it left off.
"""

import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any, get_origin

from hearth.resident.growth import Snapshot
from hearth.resident.needs import STARTING_LEVELS, Needs
from hearth.storage import db_time, load_state_value, parse_db_time
from hearth.town.moves import NEEDS, Activity, Go, Move
from hearth.town.weather import Weather, still_counts, weather_from_json
from hearth.town.world import Outcome, Town, Underway, WorldState

log = logging.getLogger(__name__)

# The state entry its choice from the gallery's bench is saved under.
ON_THE_BENCH = "bench"


@dataclass(frozen=True, slots=True)
class OnTheBench:
    """The work, by its number, it chose from the gallery's bench, and when it sat
    down, as the activity under way began, which tells it from an earlier choice."""

    work: int
    at: datetime


def load_state(
    conn: sqlite3.Connection, town: Town
) -> tuple[WorldState | None, Needs | None]:
    """The saved world and needs, or None for each that has not been saved yet."""
    world = load_state_value(conn, "world")
    needs = load_state_value(conn, "needs")
    return (
        world_from_json(world, town) if world is not None else None,
        needs_from_json(needs) if needs is not None else None,
    )


def world_to_json(state: WorldState) -> dict[str, Any]:
    underway = state.underway
    return {
        "location": state.location,
        "underway": None
        if underway is None
        else {
            "move": _move_to_json(underway.move),
            "started_at": db_time(underway.started_at),
            "ends_at": db_time(underway.ends_at),
        },
        "plan": list(state.plan),
        "outcomes": [
            {"label": o.label, "started": o.started, "reason": o.reason}
            for o in state.outcomes
        ],
    }


def world_from_json(data: dict[str, Any], town: Town) -> WorldState:
    location = data["location"]
    if location not in town.places:
        log.warning(
            "The saved place is no longer in the town; starting from the start."
        )
        return WorldState(location=town.start)
    underway = None
    if data["underway"] is not None:
        move = _move_from_json(data["underway"]["move"])
        if isinstance(move, Go) and move.destination not in town.places:
            log.warning("A saved walk leads to a place no longer in the town; dropped.")
        else:
            underway = Underway(
                move=move,
                started_at=parse_db_time(data["underway"]["started_at"]),
                ends_at=parse_db_time(data["underway"]["ends_at"]),
            )
    return WorldState(
        location=location,
        underway=underway,
        plan=list(data["plan"]),
        outcomes=[
            Outcome(o["label"], o["started"], o["reason"]) for o in data["outcomes"]
        ],
    )


def needs_to_json(needs: Needs) -> dict[str, Any]:
    return {
        "levels": dict(needs.levels),
        "updated_at": db_time(needs.updated_at),
        "recent": list(needs.recent),
    }


def snapshot_to_json(snapshot: Snapshot | None) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    return {
        "activity": snapshot.activity,
        "started_at": db_time(snapshot.started_at),
        "mood": snapshot.mood,
        "needs": dict(snapshot.needs),
    }


def snapshot_from_json(data: dict[str, Any] | None) -> Snapshot | None:
    if not data or "started_at" not in data:
        return None
    return Snapshot(
        data["activity"],
        parse_db_time(data["started_at"]),
        float(data["mood"]),
        dict(data["needs"]),
    )


def bench_to_json(chosen: OnTheBench) -> dict[str, Any]:
    return {"work": chosen.work, "at": db_time(chosen.at)}


def on_the_bench(
    conn: sqlite3.Connection, underway: Underway | None
) -> OnTheBench | None:
    """What it chose from the gallery's bench for the activity `underway`, or
    None for none or a choice for an earlier one."""
    data = load_state_value(conn, ON_THE_BENCH)
    if underway is None or not isinstance(data, dict):
        return None
    chosen = OnTheBench(int(data["work"]), parse_db_time(data["at"]))
    return chosen if chosen.at == underway.started_at else None


def known_weather(conn: sqlite3.Connection, now: datetime) -> Weather | None:
    """The weather it last heard, if it still counts at `now` (real time)."""
    return still_counts(weather_from_json(load_state_value(conn, "weather")), now)


def needs_from_json(data: dict[str, Any]) -> Needs:
    saved = data["levels"]
    return Needs(
        levels={need: float(saved.get(need, STARTING_LEVELS[need])) for need in NEEDS},
        updated_at=parse_db_time(data["updated_at"]),
        recent=list(data["recent"]),
    )


# A move is saved whole, so something under way finishes as it began even if the
# town changes meanwhile. Every field is saved, so one added later is too; one
# missing from an older save keeps its default.
def _move_to_json(move: Move) -> dict[str, Any]:
    data: dict[str, Any] = {"kind": "go" if isinstance(move, Go) else "activity"}
    for field in fields(move):
        value = getattr(move, field.name)
        if isinstance(value, frozenset):
            value = sorted(value)
        elif isinstance(value, Mapping):
            value = dict(value)
        data[field.name] = value
    return data


def _move_from_json(data: dict[str, Any]) -> Move:
    kind = Go if data["kind"] == "go" else Activity
    values = {}
    for field in fields(kind):
        if field.name not in data:
            continue
        value = data[field.name]
        if get_origin(field.type) is frozenset:
            value = frozenset(value)
        values[field.name] = value
    return kind(**values)
