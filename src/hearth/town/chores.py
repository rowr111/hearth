"""Chores: things in the town that run down unless the resident tends them, such as
the lamp (the town defines each, see world). Here is how each stands, by when it was
last tended; one never tended counts as tended at the first start.
"""

import sqlite3
from datetime import datetime, timedelta

from hearth.storage import db_time, parse_db_time, transaction
from hearth.town.world import Chore, ChoreState, Town


class Chores:
    def __init__(self, conn: sqlite3.Connection, town: Town) -> None:
        self.conn = conn
        self.town = town

    def start(self, at: datetime) -> None:
        """Count every chore not yet tended as tended at `at`."""
        with transaction(self.conn):
            self.conn.executemany(
                "INSERT OR IGNORE INTO chores (chore, tended_at) VALUES (?, ?)",
                [(key, db_time(at)) for key in self.town.chores],
            )

    def tend(self, key: str, at: datetime) -> None:
        """One go at tending a chore: it is going again, for as long as it lasts."""
        with transaction(self.conn):
            self.conn.execute(
                """
                INSERT INTO chores (chore, tended_at) VALUES (?, ?)
                ON CONFLICT (chore) DO UPDATE
                SET tended_at = excluded.tended_at, out_noted_at = NULL
                """,
                (key, db_time(at)),
            )

    def states(self, now: datetime) -> dict[str, ChoreState]:
        """How each chore stands now: "going", "low" or "out" (going, with no record
        yet). It only reads, so the pages ask too."""
        tended = self._tended()
        states: dict[str, ChoreState] = {}
        for key, chore in self.town.chores.items():
            if key not in tended:
                states[key] = "going"
                continue
            left = tended[key] + chore.lasts - now
            if left <= timedelta(0):
                states[key] = "out"
            elif left <= chore.warns:
                states[key] = "low"
            else:
                states[key] = "going"
        return states

    def unnoted_out(self, now: datetime) -> list[Chore]:
        """The chores that have run out and are not yet noted as having done so. It
        only reads."""
        states = self.states(now)
        rows = self.conn.execute(
            "SELECT chore FROM chores WHERE out_noted_at IS NULL"
        ).fetchall()
        return [
            self.town.chores[row["chore"]]
            for row in rows
            if row["chore"] in self.town.chores and states[row["chore"]] == "out"
        ]

    def newly_out(self, now: datetime) -> list[Chore]:
        """The chores that have run out unnoted, each now noted, so the resident
        hears about each once."""
        out = self.unnoted_out(now)
        if out:
            with transaction(self.conn):
                self.conn.executemany(
                    "UPDATE chores SET out_noted_at = ? WHERE chore = ?",
                    [(db_time(now), chore.key) for chore in out],
                )
        return out

    def _tended(self) -> dict[str, datetime]:
        rows = self.conn.execute("SELECT chore, tended_at FROM chores").fetchall()
        return {row["chore"]: parse_db_time(row["tended_at"]) for row in rows}
