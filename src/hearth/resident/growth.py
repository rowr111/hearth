"""Growth from experience: measurements and practice.

Plain code measures what each finished activity did to the resident's mood and needs.
Its effect is the mood it ended with compared with the mood it would have ended with
had it done nothing for the same time, so a long activity is not blamed for needs that
would have risen anyway. A count of goes at each craft can be had from those
measurements (practice), but how the resident stands at its crafts, its level and any
rust, is kept in hearth.resident.practice, and what it believes of them, borne
out by them, in hearth.resident.beliefs.
"""

import json
import sqlite3
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import islice

from hearth.storage import db_time, parse_db_time, transaction
from hearth.town.moves import Activity


@dataclass(frozen=True, slots=True)
class Snapshot:
    """How the resident was when an activity started."""

    activity: str
    started_at: datetime
    mood: float
    needs: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class ActivityStats:
    """How an activity has tended to leave the resident, compared with doing nothing:
    the average difference in mood, and how often it was better or worse."""

    activity: str
    goes: int
    mean_mood_change: float
    lifted: int
    lowered: int


class Growth:
    """The resident's measurements (the measurements table), and its practice
    counted from them."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # --- Measurements and practice -------------------------------------------------

    def record(
        self,
        at: datetime,
        activity: Activity,
        before: Snapshot,
        mood_after: float,
        needs_after: Mapping[str, float],
        mood_if_idle: float,
    ) -> None:
        """Measure what one finished activity did. `mood_if_idle` is the mood the
        resident would have ended with had it done nothing since `before`."""
        with transaction(self.conn):
            self.conn.execute(
                """
                INSERT INTO measurements (started_at, at, activity, skill, mood_before,
                                          mood_after, mood_if_idle, needs_before,
                                          needs_after)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    db_time(before.started_at),
                    db_time(at),
                    activity.label,
                    activity.skill,
                    before.mood,
                    mood_after,
                    mood_if_idle,
                    json.dumps(dict(before.needs), sort_keys=True),
                    json.dumps(dict(needs_after), sort_keys=True),
                ),
            )

    def stats(self) -> list[ActivityStats]:
        """How each activity has tended to leave the resident compared with doing
        nothing, most practiced first."""
        rows = self.conn.execute(
            """
            SELECT activity,
                   count(*) AS goes,
                   avg(mood_after - mood_if_idle) AS mean_mood_change,
                   sum(mood_after > mood_if_idle) AS lifted,
                   sum(mood_after < mood_if_idle) AS lowered
            FROM measurements
            GROUP BY activity
            ORDER BY count(*) DESC, activity
            """
        ).fetchall()
        return [
            ActivityStats(
                activity=row["activity"],
                goes=row["goes"],
                mean_mood_change=row["mean_mood_change"],
                lifted=row["lifted"],
                lowered=row["lowered"],
            )
            for row in rows
        ]

    def time_spent(self, start: datetime, end: datetime) -> dict[str, timedelta]:
        """How long each activity took, in all, of those finished from `start` up to
        `end`, by label."""
        rows = self.conn.execute(
            "SELECT activity, started_at, at FROM measurements WHERE at >= ? AND at < ?",
            (db_time(start), db_time(end)),
        ).fetchall()
        spent: dict[str, timedelta] = {}
        for row in rows:
            took = parse_db_time(row["at"]) - parse_db_time(row["started_at"])
            spent[row["activity"]] = spent.get(row["activity"], timedelta(0)) + took
        return spent

    def lifts(self, start: datetime, end: datetime) -> dict[str, float]:
        """How much each activity finished from `start` up to `end` changed mood, on
        average over those goes, against doing nothing, by label."""
        rows = self.conn.execute(
            """
            SELECT activity, AVG(mood_after - mood_if_idle) AS lift FROM measurements
            WHERE at >= ? AND at < ? GROUP BY activity
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        return {row["activity"]: row["lift"] for row in rows}

    def mean_need(self, need: str, start: datetime, end: datetime) -> float | None:
        """How strong a need was, on average, as each activity finished from `start`
        up to `end`; None if none finished."""
        rows = self.conn.execute(
            "SELECT needs_after FROM measurements WHERE at >= ? AND at < ?",
            (db_time(start), db_time(end)),
        ).fetchall()
        levels = [json.loads(row["needs_after"]).get(need) for row in rows]
        known = [level for level in levels if level is not None]
        return sum(known) / len(known) if known else None

    def unusual_effect(
        self,
        share: float,
        at_least: int,
        latest: int,
        excluding: Collection[str] = (),
    ) -> float | None:
        """How big a go's effect on mood must be, either way, against doing nothing,
        to be among the biggest `share` of its `latest` goes, leaving out the
        activities in `excluding`. None until at least `at_least` goes are measured,
        so `latest` should be at least that."""
        rows = self.conn.execute(
            "SELECT activity, mood_after - mood_if_idle AS change FROM measurements "
            "ORDER BY id DESC"
        )
        changes = (row["change"] for row in rows if row["activity"] not in excluding)
        sizes = sorted(islice((abs(change) for change in changes), latest))
        if len(sizes) < at_least:
            return None
        return sizes[min(len(sizes) - 1, int((1 - share) * len(sizes)))]

    def practice(self) -> dict[str, int]:
        """How many goes the resident has had at each craft."""
        rows = self.conn.execute(
            """
            SELECT skill, count(*) AS goes FROM measurements
            WHERE skill IS NOT NULL GROUP BY skill ORDER BY count(*) DESC, skill
            """
        ).fetchall()
        return {row["skill"]: row["goes"] for row in rows}
