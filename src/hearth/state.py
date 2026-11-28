"""The resident's saved state, as JSON in the database's state table (see storage):
the world (where it is, what is under way and what it planned), its needs, and how it
was when the activity under way began, for measuring it. Saved as it changes, so a
restart carries on where it left off. The loop saves it, and the pages read it.
"""

import json
import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import fields
from typing import Any, get_origin

from hearth.resident.growth import Snapshot
from hearth.resident.needs import STARTING_LEVELS, Needs
from hearth.storage import db_time, parse_db_time
from hearth.town.moves import NEEDS, Activity, Go, Move
from hearth.town.world import Outcome, Town, Underway, WorldState

log = logging.getLogger(__name__)


def load_state(
    conn: sqlite3.Connection, town: Town
) -> tuple[WorldState | None, Needs | None]:
    """The saved world and needs, or None for each that has not been saved yet."""
    saved = {
        row["name"]: json.loads(row["value"])
        for row in conn.execute("SELECT name, value FROM state").fetchall()
    }
    world = world_from_json(saved["world"], town) if "world" in saved else None
    needs = needs_from_json(saved["needs"]) if "needs" in saved else None
    return world, needs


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


def needs_from_json(data: dict[str, Any]) -> Needs:
    saved = data["levels"]
    return Needs(
        levels={need: float(saved.get(need, STARTING_LEVELS[need])) for need in NEEDS},
        updated_at=parse_db_time(data["updated_at"]),
        recent=list(data["recent"]),
    )


# A move is saved whole, so something under way finishes as it began even if the
# town's definition changes in the meantime. Every field of the move is saved, read
# from the class itself, so a field added later is saved too; one missing from an
# older save keeps its default.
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
