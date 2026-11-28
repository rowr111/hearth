"""The resident's saved state, as JSON in the database's state table (see storage):
the world (where it is, what is under way and what it planned), its needs, and how it
was when the activity under way began, for measuring it. Saved as it changes, so a
restart carries on where it left off. The loop saves it, and the pages read it.
"""

import json
import logging
import sqlite3
from typing import Any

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
# town's definition changes in the meantime.
def _move_to_json(move: Move) -> dict[str, Any]:
    if isinstance(move, Go):
        return {
            "kind": "go",
            "label": move.label,
            "doing": move.doing,
            "minutes": move.minutes,
            "destination": move.destination,
        }
    return {
        "kind": "activity",
        "label": move.label,
        "doing": move.doing,
        "minutes": move.minutes,
        "when": sorted(move.when),
        "satisfies": dict(move.satisfies),
        "writes": move.writes,
        "reads": move.reads,
        "only_when": move.only_when,
        "removes": move.removes,
        "skill": move.skill,
        "sleep": move.sleep,
        "may_find": move.may_find,
        "with_find": move.with_find,
        "costs": dict(move.costs),
        "until_dawn": move.until_dawn,
        "tends": move.tends,
    }


def _move_from_json(data: dict[str, Any]) -> Move:
    if data["kind"] == "go":
        return Go(data["label"], data["doing"], data["minutes"], data["destination"])
    return Activity(
        data["label"],
        data["doing"],
        data["minutes"],
        frozenset(data["when"]),
        dict(data["satisfies"]),
        data.get("writes"),
        data.get("reads"),
        data.get("only_when"),
        data.get("removes"),
        data.get("skill"),
        bool(data.get("sleep", False)),
        may_find=float(data.get("may_find", 0.0)),
        with_find=data.get("with_find"),
        costs=dict(data.get("costs", {})),
        until_dawn=bool(data.get("until_dawn", False)),
        tends=data.get("tends"),
    )
