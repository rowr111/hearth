"""Its running thoughts: what the resident considered each time it chose what to do
next, the moves it chose and why, and which mind made the choice (see mind).

Every one is kept, a few hundred short lines a town day, for the pages: the latest few
as a running stream, and a whole day's. The thought is the considered line the mind
gave, in its own words; a model's hidden reasoning is never kept. Nothing reads them
back to the resident: they are for watching.
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from hearth.storage import db_time, parse_db_time, transaction

# The minds that follow rules instead of asking a model (see mind).
RULE_MINDS = frozenset({"autopilot", "scripted"})


@dataclass(frozen=True, slots=True)
class Thought:
    """A choice and the thought behind it. `place` is the internal key of where it
    was, never shown, and `made_by` which mind made the choice: a model, by its
    name ("claude-haiku-5-5"), or "autopilot" or "scripted"."""

    at: datetime
    place: str
    consider: str
    moves: tuple[str, ...]
    because: str
    made_by: str

    @property
    def by_model(self) -> bool:
        """Whether a model made it, and not one of the minds that follow rules."""
        return self.made_by not in RULE_MINDS


class Thoughts:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def record(self, thought: Thought) -> None:
        with transaction(self.conn):
            self.conn.execute(
                """
                INSERT INTO thoughts (at, place, consider, moves, because, made_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    db_time(thought.at),
                    thought.place,
                    thought.consider,
                    json.dumps(list(thought.moves)),
                    thought.because,
                    thought.made_by,
                ),
            )

    def latest(self, limit: int) -> list[Thought]:
        """The latest `limit` thoughts, newest first."""
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM thoughts ORDER BY at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [_thought(row) for row in rows]

    def between(self, start: datetime, end: datetime) -> list[Thought]:
        """The thoughts from `start` up to `end`, oldest first."""
        rows = self.conn.execute(
            f"""
            SELECT {_COLUMNS} FROM thoughts WHERE at >= ? AND at < ?
            ORDER BY at, id
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        return [_thought(row) for row in rows]

    def count_between(self, start: datetime, end: datetime) -> int:
        """How many thoughts there were from `start` up to `end`."""
        [(count,)] = self.conn.execute(
            "SELECT count(*) FROM thoughts WHERE at >= ? AND at < ?",
            (db_time(start), db_time(end)),
        ).fetchall()
        return count


_COLUMNS = "at, place, consider, moves, because, made_by"


def _thought(row: sqlite3.Row) -> Thought:
    return Thought(
        at=parse_db_time(row["at"]),
        place=row["place"],
        consider=row["consider"],
        moves=tuple(json.loads(row["moves"])),
        because=row["because"],
        made_by=row["made_by"],
    )
