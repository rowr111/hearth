"""Chores: things in the town that run down with time unless the resident tends them.

The town defines each chore (see world): how long one go keeps it going, when the
resident is told it is getting low, and what happens once it has run out, such as
the lamp going out or the clock stopping. Here is how each stands: when it was last
tended, kept in the database, so a restart carries on. A chore never tended counts
as freshly tended when the resident first starts, so nothing begins run down.
"""

import sqlite3
from datetime import datetime, timedelta

from hearth.storage import db_time, parse_db_time
from hearth.world import Chore, Town


class Chores:
    def __init__(
        self, conn: sqlite3.Connection, town: Town, speed: float = 1.0
    ) -> None:
        """`speed` runs chores down faster, along with activities and needs, for
        development."""
        self.conn = conn
        self.town = town
        self.speed = speed

    def start(self, at: datetime) -> None:
        """Count every chore not yet tended as tended at `at`."""
        with self.conn:
            for key in self.town.chores:
                self.conn.execute(
                    "INSERT OR IGNORE INTO chores (chore, tended_at) VALUES (?, ?)",
                    (key, db_time(at)),
                )

    def tend(self, key: str, at: datetime) -> None:
        """One go at tending a chore: it is going again, for as long as it lasts."""
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO chores (chore, tended_at) VALUES (?, ?)
                ON CONFLICT (chore) DO UPDATE
                SET tended_at = excluded.tended_at, out_noted_at = NULL
                """,
                (key, db_time(at)),
            )

    def states(self, now: datetime) -> dict[str, str]:
        """How each chore stands now: "going", "low" or "out". This only reads, so the
        pages can ask too; a chore with no record yet counts as going."""
        tended = self._tended()
        states = {}
        for key, chore in self.town.chores.items():
            if key not in tended:
                states[key] = "going"
                continue
            left = tended[key] + self._scaled(chore.lasts) - now
            if left <= timedelta(0):
                states[key] = "out"
            elif left <= self._scaled(chore.warns):
                states[key] = "low"
            else:
                states[key] = "going"
        return states

    def newly_out(self, now: datetime) -> list[Chore]:
        """The chores that have run out and are not yet noted as having done so,
        each now noted, so the resident hears about each once."""
        states = self.states(now)
        rows = self.conn.execute(
            "SELECT chore FROM chores WHERE out_noted_at IS NULL"
        ).fetchall()
        out = [
            self.town.chores[row["chore"]]
            for row in rows
            if row["chore"] in self.town.chores and states[row["chore"]] == "out"
        ]
        if out:
            with self.conn:
                for chore in out:
                    self.conn.execute(
                        "UPDATE chores SET out_noted_at = ? WHERE chore = ?",
                        (db_time(now), chore.key),
                    )
        return out

    def _tended(self) -> dict[str, datetime]:
        rows = self.conn.execute("SELECT chore, tended_at FROM chores").fetchall()
        return {row["chore"]: parse_db_time(row["tended_at"]) for row in rows}

    def _scaled(self, span: timedelta) -> timedelta:
        return span / self.speed
