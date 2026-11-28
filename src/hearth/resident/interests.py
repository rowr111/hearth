"""What the resident is into: interests, on a ladder that plain code moves them along.

An interest is a thing or a topic in a word or two ("moths", "old clocks"). The
resident finds its own in nightly reflection; its identity file can give it a few to
start with, and it can let those go like any other. Each night reflection says which
interests the day fed, each with a quote from that day as evidence (as its own lines
need, see character). Code, not the model, then places each one on the ladder from
how often it has been fed lately:

- curious: new, or fed now and then;
- a hobby: fed on at least HOBBY_NIGHTS nights within HOBBY_WITHIN;
- fading: nothing has fed it for FADING_AFTER;
- dropped: nothing has fed it for DROPPED_AFTER.

At most MAX_INTERESTS are held at once, and no word may run through too many of them
(see fixation). Nothing is deleted.
"""

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from hearth.remembering.fixation import LINE_CEILING, over_ceiling
from hearth.resident.character import borne_out_by
from hearth.storage import db_time, parse_db_time
from hearth.town.clock import to_local

MAX_INTERESTS = 5
MAX_NAME_CHARS = 40

HOBBY_NIGHTS = 5
HOBBY_WITHIN = timedelta(days=14)
FADING_AFTER = timedelta(days=7)
DROPPED_AFTER = timedelta(days=30)

type Stage = Literal["curious", "hobby", "fading"]


@dataclass(frozen=True, slots=True)
class Interest:
    """An interest as it stands on a given day. `id` is internal and never shown.
    `last_fed` is the last night it was fed, if ever, and `recent_nights` how many
    nights within HOBBY_WITHIN it was fed."""

    id: int
    name: str
    given: bool
    formed_at: datetime
    last_fed: date | None
    recent_nights: int
    stage: Stage


@dataclass(frozen=True, slots=True)
class ProposedInterest:
    """An interest the day fed, with the quote that shows it. `interest_id` is the
    interest it fed, or None for a new one."""

    name: str
    evidence: str
    interest_id: int | None = None


@dataclass(frozen=True, slots=True)
class FormerInterest:
    """Something it used to be into, and when it stopped."""

    name: str
    formed_at: datetime
    dropped_at: datetime


@dataclass(frozen=True, slots=True)
class InterestChanges:
    """What a night's reflection changed: interests new tonight, ones that have just
    become hobbies, and ones let go of."""

    new: tuple[Interest, ...] = ()
    hobbies: tuple[Interest, ...] = ()
    let_go: tuple[Interest, ...] = ()


def describe(interest: Interest) -> str:
    """An interest as the resident is shown it, with where it stands."""
    if interest.stage == "hobby":
        return f"{interest.name} (a hobby)"
    if interest.stage == "fading":
        return f"{interest.name} (fading)"
    return interest.name


class Interests:
    def __init__(self, conn: sqlite3.Connection, names: Collection[str] = ()) -> None:
        """`names` (the resident's own, the Keeper's) never count toward the
        fixation ceiling."""
        self.conn = conn
        self.names = names

    def active(self, day: date) -> list[Interest]:
        """The interests held now, oldest first, as they stand on `day` (a reflection
        day)."""
        rows = self.conn.execute(
            """
            SELECT id, name, given, formed_at FROM interests
            WHERE dropped_at IS NULL ORDER BY formed_at, id
            """
        ).fetchall()
        return [self._as_of(row, day) for row in rows]

    def seed(self, names: Sequence[str], at: datetime) -> list[str]:
        """Give the resident interests to start with, from its identity file: each
        one it has never had, while there is room. Returns the names given."""
        given = []
        with self.conn:
            for name in names:
                words = " ".join(name.split())
                held = self.conn.execute(
                    "SELECT COUNT(*) FROM interests WHERE dropped_at IS NULL"
                ).fetchone()[0]
                known = self.conn.execute(
                    "SELECT 1 FROM interests WHERE lower(name) = lower(?)", (words,)
                ).fetchone()
                if words and known is None and held < MAX_INTERESTS:
                    self.conn.execute(
                        "INSERT INTO interests (name, given, formed_at) VALUES (?, 1, ?)",
                        (words, db_time(at)),
                    )
                    given.append(words)
        return given

    def revise(
        self,
        fed: Sequence[ProposedInterest],
        let_go: Sequence[int],
        day_texts: Sequence[str],
        day: date,
        at: datetime,
    ) -> InterestChanges:
        """Apply a night's reflection on `day`: let go of the interests it named,
        then feed each one the day bears out (`day_texts` is what it was shown of the
        day), adding new ones while there is room."""
        before = {interest.id: interest for interest in self.active(day)}
        dropped = []
        with self.conn:
            for interest_id in dict.fromkeys(let_go):
                interest = before.pop(interest_id, None)
                if interest is not None:
                    self._drop(interest.id, at)
                    dropped.append(interest)
            held = {interest.id: interest.name for interest in before.values()}
            new_ids = []
            for item in fed:
                evidence = " ".join(item.evidence.split())
                if not borne_out_by(evidence, day_texts):
                    continue
                if item.interest_id is not None:
                    if item.interest_id in held:
                        self._feed(item.interest_id, day, evidence)
                    continue
                name = " ".join(item.name.split())
                if (
                    0 < len(name) <= MAX_NAME_CHARS
                    and len(held) < MAX_INTERESTS
                    and name.lower() not in {n.lower() for n in held.values()}
                    and over_ceiling(name, held.values(), LINE_CEILING, self.names)
                    is None
                ):
                    [(interest_id,)] = self.conn.execute(
                        """
                        INSERT INTO interests (name, given, formed_at)
                        VALUES (?, 0, ?) RETURNING id
                        """,
                        (name, db_time(at)),
                    ).fetchall()
                    self._feed(interest_id, day, evidence)
                    held[interest_id] = name
                    new_ids.append(interest_id)
        after = {interest.id: interest for interest in self.active(day)}
        hobbies = [
            interest
            for interest in after.values()
            if interest.stage == "hobby"
            and interest.id in before
            and before[interest.id].stage != "hobby"
        ]
        return InterestChanges(
            new=tuple(after[i] for i in new_ids if i in after),
            hobbies=tuple(hobbies),
            let_go=tuple(dropped),
        )

    def nights_fed(self, interest_id: int, first: date, last: date) -> set[date]:
        """The nights from `first` to `last` that fed an interest."""
        return {
            date.fromisoformat(day)
            for (day,) in self.conn.execute(
                """
                SELECT day FROM interest_feeds
                WHERE interest = ? AND day >= ? AND day <= ?
                """,
                (interest_id, first.isoformat(), last.isoformat()),
            )
        }

    def former(self, limit: int) -> list[FormerInterest]:
        """What it used to be into, the most recently dropped first."""
        rows = self.conn.execute(
            """
            SELECT name, formed_at, dropped_at FROM interests
            WHERE dropped_at IS NOT NULL ORDER BY dropped_at DESC, id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            FormerInterest(
                name=row["name"],
                formed_at=parse_db_time(row["formed_at"]),
                dropped_at=parse_db_time(row["dropped_at"]),
            )
            for row in rows
        ]

    def fade(self, day: date, at: datetime) -> list[Interest]:
        """Drop every interest nothing has fed for DROPPED_AFTER, as of `day`."""
        faded = [
            interest
            for interest in self.active(day)
            if day - self._quiet_since(interest) >= DROPPED_AFTER
        ]
        with self.conn:
            for interest in faded:
                self._drop(interest.id, at)
        return faded

    def _as_of(self, row: sqlite3.Row, day: date) -> Interest:
        fed = [
            date.fromisoformat(fed_day)
            for (fed_day,) in self.conn.execute(
                "SELECT day FROM interest_feeds WHERE interest = ? AND day <= ?",
                (row["id"], day.isoformat()),
            )
        ]
        last_fed = max(fed) if fed else None
        recent = sum(1 for fed_day in fed if day - fed_day < HOBBY_WITHIN)
        formed_at = parse_db_time(row["formed_at"])
        quiet_since = last_fed or to_local(formed_at).date()
        if day - quiet_since >= FADING_AFTER:
            stage: Stage = "fading"
        elif recent >= HOBBY_NIGHTS:
            stage = "hobby"
        else:
            stage = "curious"
        return Interest(
            id=row["id"],
            name=row["name"],
            given=bool(row["given"]),
            formed_at=formed_at,
            last_fed=last_fed,
            recent_nights=recent,
            stage=stage,
        )

    def _quiet_since(self, interest: Interest) -> date:
        """The day since which nothing has fed it: when it was last fed, or formed."""
        return interest.last_fed or to_local(interest.formed_at).date()

    def _feed(self, interest_id: int, day: date, evidence: str) -> None:
        self.conn.execute(
            """
            INSERT OR IGNORE INTO interest_feeds (interest, day, evidence)
            VALUES (?, ?, ?)
            """,
            (interest_id, day.isoformat(), evidence),
        )

    def _drop(self, interest_id: int, at: datetime) -> None:
        self.conn.execute(
            "UPDATE interests SET dropped_at = ? WHERE id = ?",
            (db_time(at), interest_id),
        )
