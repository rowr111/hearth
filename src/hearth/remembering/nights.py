"""What each night's reflection made of its day.

Each night the resident sums up its day in a few sentences of its own, and leaves
itself a few notes for the next day. It carries only the latest notes: each night's
replace the night before's, so it carries over the ones it still wants.
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from hearth.storage import db_day, db_time, parse_db_day, parse_db_time, transaction

MAX_SUMMARY_CHARS = 1000
MAX_NOTES = 3
MAX_NOTE_CHARS = 160


@dataclass(frozen=True, slots=True)
class Night:
    """One night's look back. `day` is the reflection day it looked back on, and
    `summary` is empty if it gave none."""

    day: date
    at: datetime
    summary: str
    notes: tuple[str, ...]


class Nights:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def record(
        self, day: date, at: datetime, summary: str, notes: tuple[str, ...]
    ) -> Night:
        """Keep what a night made of its day, replacing anything kept for that day."""
        with transaction(self.conn):
            self.conn.execute(
                """
                INSERT INTO nights (day, at, summary, notes)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (day) DO UPDATE SET
                    at = excluded.at, summary = excluded.summary, notes = excluded.notes
                """,
                (db_day(day), db_time(at), summary, json.dumps(list(notes))),
            )
        return Night(day, at, summary, notes)

    def latest(self) -> Night | None:
        nights = self.recent(1)
        return nights[0] if nights else None

    def recent(self, limit: int, before: date | None = None) -> list[Night]:
        """The latest nights, oldest first; only those before `before`, if given."""
        rows = self.conn.execute(
            """
            SELECT day, at, summary, notes FROM nights
            WHERE :before IS NULL OR day < :before
            ORDER BY day DESC LIMIT :limit
            """,
            {"before": db_day(before) if before else None, "limit": limit},
        ).fetchall()
        return [_night(row) for row in reversed(rows)]

    def on(self, day: date) -> Night | None:
        """The night that looked back on `day`, if one did."""
        row = self.conn.execute(
            "SELECT day, at, summary, notes FROM nights WHERE day = ?",
            (db_day(day),),
        ).fetchone()
        return _night(row) if row is not None else None


def _night(row: sqlite3.Row) -> Night:
    return Night(
        day=parse_db_day(row["day"]),
        at=parse_db_time(row["at"]),
        summary=row["summary"],
        notes=tuple(json.loads(row["notes"])),
    )
