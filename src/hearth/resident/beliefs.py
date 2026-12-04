"""Beliefs: what the resident believes of how its activities leave it.

Beliefs are formed in nightly reflection, but a belief is only kept while the
measurements (see resident.growth) bear it out, and its evidence is counted here from
what really happened, never taken from the model.
"""

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hearth.resident.growth import ActivityStats, Growth
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none, transaction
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


class Beliefs:
    """What the resident believes, and has believed (the beliefs table), each
    counted against its measurements (see resident.growth)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.growth = Growth(conn)

    def held(self) -> list[Belief]:
        """What the resident believes now, oldest first, each with its evidence."""
        return self._beliefs("WHERE dropped_at IS NULL")

    def texts(self) -> list[str]:
        """What the resident believes now, in its own words, oldest first: as
        held() without the evidence, which counts over every measurement."""
        rows = self.conn.execute(
            "SELECT text FROM beliefs WHERE dropped_at IS NULL ORDER BY formed_at, id"
        ).fetchall()
        return [row["text"] for row in rows]

    def history(self) -> list[Belief]:
        """Every belief it has held, oldest first, including those it let go of."""
        return self._beliefs("")

    def _beliefs(
        self, where: str, stats: Mapping[str, ActivityStats] | None = None
    ) -> list[Belief]:
        """The beliefs `where` picks, oldest first, each with its evidence, from
        `stats`, each activity's (see Growth.stats), if already known."""
        if stats is None:
            stats = {s.activity: s for s in self.growth.stats()}
        rows = self.conn.execute(
            f"""
            SELECT id, text, activity, effect, formed_at, dropped_at FROM beliefs
            {where} ORDER BY formed_at, id
            """
        ).fetchall()
        return [
            Belief(
                id=row["id"],
                text=row["text"],
                activity=row["activity"],
                effect=row["effect"],
                evidence=_evidence(stats.get(row["activity"]), row["effect"]),
                formed_at=parse_db_time(row["formed_at"]),
                dropped_at=parse_db_time_or_none(row["dropped_at"]),
            )
            for row in rows
        ]

    def borne_out(self, activity: str, effect: str) -> bool:
        """Whether the measurements bear out that an activity lifts or lowers mood."""
        stats = next((s for s in self.growth.stats() if s.activity == activity), None)
        return stats is not None and effect_borne_out(stats, effect)

    def replace(self, proposed: Sequence[ProposedBelief], at: datetime) -> list[Belief]:
        """Adopt the beliefs reflection proposes, keeping only those the measurements
        bear out, and drop the rest. Returns the beliefs that are new."""
        stats = {s.activity: s for s in self.growth.stats()}
        kept: dict[tuple[str, str], ProposedBelief] = {}
        for belief in proposed:
            text = one_line(belief.text)
            key = (belief.activity, belief.effect)
            measured = stats.get(belief.activity)
            if (
                text
                and len(text) <= MAX_BELIEF_CHARS
                and key not in kept
                and measured is not None
                and effect_borne_out(measured, belief.effect)
            ):
                kept[key] = ProposedBelief(text, belief.activity, belief.effect)
            if len(kept) == MAX_BELIEFS:
                break

        held = "WHERE dropped_at IS NULL"
        current = {(b.activity, b.effect): b for b in self._beliefs(held, stats)}
        new_keys = []
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE beliefs SET dropped_at = ? WHERE id = ?",
                [
                    (db_time(at), belief.id)
                    for key, belief in current.items()
                    if key not in kept
                ],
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
        return [
            b for b in self._beliefs(held, stats) if (b.activity, b.effect) in new_keys
        ]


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
