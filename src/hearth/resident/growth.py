"""Growth from experience: measurements, practice and beliefs.

Plain code measures what each finished activity did to the resident's mood and needs.
Its effect is the mood it ended with compared with the mood it would have ended with
had it done nothing for the same time, so a long activity is not blamed for needs that
would have risen anyway. A count of goes at each craft can be had from those
measurements (practice), but how the resident stands at its crafts, its level and any
rust, is kept in hearth.resident.practice. Beliefs are formed in nightly
reflection, but a belief is only kept while the measurements bear it out, and its
evidence is counted here from what really happened, never taken from the model.
"""

import json
import sqlite3
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import islice
from typing import Literal

from hearth.storage import db_time, parse_db_time, parse_db_time_or_none, transaction
from hearth.town.moves import Activity
from hearth.words import one_line

type Effect = Literal["lifts", "lowers"]
EFFECTS: tuple[Effect, ...] = ("lifts", "lowers")

# A belief needs at least this many measurements that agree with it, and at least
# AGREEMENT of all the goes at that activity must agree. Counting goes, rather than
# averaging the change in mood, matters because single changes in mood are small.
MIN_EVIDENCE = 3
AGREEMENT = 2 / 3

# At most this many beliefs are held at once, so they stay specific.
MAX_BELIEFS = 6
MAX_BELIEF_CHARS = 160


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


@dataclass(frozen=True, slots=True)
class ProposedBelief:
    text: str
    activity: str
    effect: Effect


@dataclass(frozen=True, slots=True)
class Belief:
    """A belief, with how many goes bear it out now. `dropped_at` is when it was let
    go of, if it has been."""

    id: int
    text: str
    activity: str
    effect: Effect
    evidence: int
    formed_at: datetime
    dropped_at: datetime | None = None


class Growth:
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
                   count(*),
                   avg(mood_after - mood_if_idle),
                   sum(mood_after > mood_if_idle),
                   sum(mood_after < mood_if_idle)
            FROM measurements
            GROUP BY activity
            ORDER BY count(*) DESC, activity
            """
        ).fetchall()
        return [ActivityStats(row[0], row[1], row[2], row[3], row[4]) for row in rows]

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
            SELECT activity, AVG(mood_after - mood_if_idle) FROM measurements
            WHERE at >= ? AND at < ? GROUP BY activity
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        return {row[0]: row[1] for row in rows}

    def mean_need(self, need: str, start: datetime, end: datetime) -> float | None:
        """How strong a need was, on average, as each activity finished from `start`
        up to `end`; None if none finished."""
        rows = self.conn.execute(
            "SELECT needs_after FROM measurements WHERE at >= ? AND at < ?",
            (db_time(start), db_time(end)),
        ).fetchall()
        levels = [json.loads(row[0]).get(need) for row in rows]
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
            "SELECT activity, mood_after - mood_if_idle FROM measurements "
            "ORDER BY id DESC"
        )
        sizes = sorted(
            islice((abs(row[1]) for row in rows if row[0] not in excluding), latest)
        )
        if len(sizes) < at_least:
            return None
        return sizes[min(len(sizes) - 1, int((1 - share) * len(sizes)))]

    def practice(self) -> dict[str, int]:
        """How many goes the resident has had at each craft."""
        rows = self.conn.execute(
            """
            SELECT skill, count(*) FROM measurements
            WHERE skill IS NOT NULL GROUP BY skill ORDER BY count(*) DESC, skill
            """
        ).fetchall()
        return {row[0]: row[1] for row in rows}

    # --- Beliefs -------------------------------------------------------------------

    def beliefs(self) -> list[Belief]:
        """What the resident believes now, oldest first, each with its evidence."""
        return self._beliefs("WHERE dropped_at IS NULL")

    def belief_texts(self) -> list[str]:
        """What the resident believes now, in its own words, oldest first: as
        beliefs() without the evidence, which counts over every measurement."""
        rows = self.conn.execute(
            "SELECT text FROM beliefs WHERE dropped_at IS NULL ORDER BY formed_at, id"
        ).fetchall()
        return [row[0] for row in rows]

    def belief_history(self) -> list[Belief]:
        """Every belief it has held, oldest first, including those it let go of."""
        return self._beliefs("")

    def _beliefs(self, where: str) -> list[Belief]:
        stats = {s.activity: s for s in self.stats()}
        rows = self.conn.execute(
            f"""
            SELECT id, text, activity, effect, formed_at, dropped_at FROM beliefs
            {where} ORDER BY formed_at, id
            """
        ).fetchall()
        return [
            Belief(
                id=row[0],
                text=row[1],
                activity=row[2],
                effect=row[3],
                evidence=_evidence(stats.get(row[2]), row[3]),
                formed_at=parse_db_time(row[4]),
                dropped_at=parse_db_time_or_none(row[5]),
            )
            for row in rows
        ]

    def borne_out(self, activity: str, effect: str) -> bool:
        """Whether the measurements bear out that an activity lifts or lowers mood."""
        stats = next((s for s in self.stats() if s.activity == activity), None)
        return stats is not None and effect_borne_out(stats, effect)

    def replace_beliefs(
        self, proposed: Sequence[ProposedBelief], at: datetime
    ) -> list[Belief]:
        """Adopt the beliefs reflection proposes, keeping only those the measurements
        bear out, and drop the rest. Returns the beliefs that are new."""
        kept: dict[tuple[str, str], ProposedBelief] = {}
        for belief in proposed:
            text = one_line(belief.text)
            key = (belief.activity, belief.effect)
            if (
                text
                and len(text) <= MAX_BELIEF_CHARS
                and key not in kept
                and self.borne_out(belief.activity, belief.effect)
            ):
                kept[key] = ProposedBelief(text, belief.activity, belief.effect)
            if len(kept) == MAX_BELIEFS:
                break

        current = {(b.activity, b.effect): b for b in self.beliefs()}
        new_keys = []
        with transaction(self.conn):
            for key, belief in current.items():
                if key not in kept:
                    self.conn.execute(
                        "UPDATE beliefs SET dropped_at = ? WHERE id = ?",
                        (db_time(at), belief.id),
                    )
            for key, belief in kept.items():
                if key in current:
                    self.conn.execute(
                        "UPDATE beliefs SET text = ?, updated_at = ? WHERE id = ?",
                        (belief.text, db_time(at), current[key].id),
                    )
                else:
                    self.conn.execute(
                        """
                        INSERT INTO beliefs (text, activity, effect, formed_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            belief.text,
                            belief.activity,
                            belief.effect,
                            db_time(at),
                            db_time(at),
                        ),
                    )
                    new_keys.append(key)
        return [b for b in self.beliefs() if (b.activity, b.effect) in new_keys]


def effect_borne_out(stats: ActivityStats, effect: str) -> bool:
    """Whether an activity's measurements bear out that it lifts or lowers mood."""
    if effect not in EFFECTS or stats.goes == 0:
        return False
    agreeing = _evidence(stats, effect)
    return agreeing >= MIN_EVIDENCE and agreeing / stats.goes >= AGREEMENT


def _evidence(stats: ActivityStats | None, effect: str) -> int:
    """How many measurements agree with an effect."""
    if stats is None:
        return 0
    return stats.lifted if effect == "lifts" else stats.lowered
