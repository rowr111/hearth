"""How good the resident is at each of its crafts, and how it goes rusty.

Each go at a craft (tinkering, writing, or a craft of its own) counts toward its
level, which climbs quickly at first and more slowly later. After RUST_AFTER without
a go, coming back costs part of what it had built up: a quarter, rising to half by
MOST_RUST_AFTER away, never more. Until it is back where it was, each go counts
CATCH_UP times. Times are the town's (see clock), so a week here is a town week.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from hearth.storage import db_time, parse_db_time, transaction

# Levels by credited goes, highest first.
LEVELS = (
    (150, "expert"),
    (60, "skilled"),
    (25, "practiced"),
    (10, "getting the hang of it"),
    (3, "learning"),
    (0, "new to it"),
)

# Time away before coming back costs anything, and how much it costs: RUST at
# RUST_AFTER, rising evenly to MOST_RUST at MOST_RUST_AFTER and staying there.
RUST_AFTER = timedelta(days=7)
MOST_RUST_AFTER = timedelta(days=28)
RUST = 0.25
MOST_RUST = 0.5

# While working back up to where it was, each go counts this many.
CATCH_UP = 2

# How reaching each level for the first time reads, for the feed and memory.
CLIMBED = {
    "learning": "began to learn {craft}",
    "getting the hang of it": "got the hang of {craft}",
    "practiced": "became practiced at {craft}",
    "skilled": "became skilled at {craft}",
    "expert": "became an expert at {craft}",
}


@dataclass(frozen=True, slots=True)
class Standing:
    """How it stands at one craft: `credit` is its credited goes, `goes` how many it
    has really had, and `peak` the credit it is working back up to, if rusty."""

    craft: str
    credit: float
    goes: int
    last_go: datetime
    peak: float = 0.0

    @property
    def level(self) -> str:
        return level_of(self.credit)

    def away(self, now: datetime) -> timedelta:
        return now - self.last_go

    def rusty(self, now: datetime) -> bool:
        """Working back up after time away, or away long enough to have gone rusty."""
        return self.credit < self.peak or self.away(now) >= RUST_AFTER

    def describe(self, now: datetime) -> str:
        """Its level in words, and whether it is rusty: "practiced, but rusty"."""
        return f"{self.level}, but rusty" if self.rusty(now) else self.level


def level_of(credit: float) -> str:
    """The level that much credit at a craft reaches."""
    return next(word for least, word in LEVELS if credit >= least)


def climbed(before: Standing | None, after: Standing) -> str | None:
    """How reaching a new level reads, if a go just reached one for the first time:
    not when it is only working back up, after going rusty, to a level it had
    before, but when working back up takes it past the highest it ever reached."""
    if before is None:
        return None
    levels = [word for _, word in reversed(LEVELS)]
    highest = level_of(max(before.credit, before.peak))
    if levels.index(after.level) <= levels.index(highest):
        return None
    return CLIMBED[after.level].format(craft=after.craft)


def rust(away: timedelta) -> float:
    """The share of its credit a craft loses after `away` without a go."""
    if away < RUST_AFTER:
        return 0.0
    share = min(1.0, (away - RUST_AFTER) / (MOST_RUST_AFTER - RUST_AFTER))
    return RUST + (MOST_RUST - RUST) * share


class Practice:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def go(self, craft: str, at: datetime) -> Standing:
        """Credit one go at a craft, rusting it first if it has been away long."""
        before = self.standing(craft)
        if before is None:
            credit, goes, peak = 1.0, 1, 0.0
        else:
            credit, goes, peak = before.credit, before.goes + 1, before.peak
            lost = rust(at - before.last_go)
            if lost:
                peak = max(peak, credit)
                credit *= 1 - lost
            credit += CATCH_UP if credit < peak else 1
            if credit >= peak:
                peak = 0.0
        with transaction(self.conn):
            self.conn.execute(
                """
                INSERT INTO practice (craft, credit, goes, last_go_at, peak)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (craft) DO UPDATE SET credit = excluded.credit,
                    goes = excluded.goes, last_go_at = excluded.last_go_at,
                    peak = excluded.peak
                """,
                (craft, credit, goes, db_time(at), peak),
            )
        return Standing(craft, credit, goes, at, peak)

    def standing(self, craft: str) -> Standing | None:
        """How it stands at one craft, or None if it has never had a go."""
        return self.standings().get(craft)

    def standings(self) -> dict[str, Standing]:
        """How it stands at every craft it has had a go at, the most practiced
        first."""
        rows = self.conn.execute(
            """
            SELECT craft, credit, goes, last_go_at, peak FROM practice
            ORDER BY goes DESC, craft
            """
        ).fetchall()
        return {
            row["craft"]: Standing(
                row["craft"],
                row["credit"],
                row["goes"],
                parse_db_time(row["last_go_at"]),
                row["peak"],
            )
            for row in rows
        }

    def described(self, now: datetime) -> dict[str, str]:
        """Each craft's level in words, with whether it is rusty, the most practiced
        first."""
        return {
            craft: standing.describe(now)
            for craft, standing in self.standings().items()
        }
