"""The live feed and short-term memory.

The feed records everything that happens: what the resident did, noticed and felt.
Some of it also becomes a memory, with a strength from 0 to 1. Memories fade unless
recalled. Recall is cued by place: being somewhere brings back what happened there,
and recalling a memory strengthens it, so memories of places the resident keeps
returning to stay alive while others fade.

Fading is worked out when needed, from the time since a memory was last strengthened,
so nothing has to rewrite the database as time passes. Nothing is ever deleted: a
memory that has faded is only left out.
"""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

from hearth.clock import to_local
from hearth.storage import db_time, parse_db_time
from hearth.world import Event

type FeedKind = Literal["did", "noticed", "felt"]

# Strength halves every HALF_LIFE unless the memory is recalled.
HALF_LIFE = timedelta(hours=48)

# How strong a new memory starts.
FIRST_TIME_STRENGTH = 0.8
FINISHED_STRENGTH = 0.5
REFUSED_STRENGTH = 0.4

# Recall: at most RECALL_LIMIT memories at a time, only those still at least
# RECALL_THRESHOLD strong, not ones from the last RECALL_MIN_AGE (the recent feed
# covers those), and not one recalled within RECALL_COOLDOWN. Each recall adds
# RECALL_BOOST to its strength.
RECALL_LIMIT = 3
RECALL_THRESHOLD = 0.2
RECALL_MIN_AGE = timedelta(hours=1)
RECALL_COOLDOWN = timedelta(hours=12)
RECALL_BOOST = 0.1

# Rereading a day (in the diary) brings back that day's memories, strengthening each.
REREAD_BOOST = 0.15

# Anything untouched for this long has faded far below the threshold, so recall never
# needs to look further back.
LOOKBACK = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class FeedEntry:
    at: datetime
    kind: FeedKind
    text: str


@dataclass(frozen=True, slots=True)
class Recollection:
    at: datetime
    text: str
    strength: float

    def describe(self, now: datetime) -> str:
        return f"{when_text(self.at, now)}: {self.text}"


def strength_now(strength: float, touched_at: datetime, now: datetime) -> float:
    """How strong a memory is now, having faded since it was last touched."""
    elapsed = max(timedelta(0), now - touched_at)
    return strength * 0.5 ** (elapsed / HALF_LIFE)


class Memory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def add_feed(self, at: datetime, kind: FeedKind, text: str) -> None:
        with self.conn:
            self._insert_feed(at, kind, text)

    def recent_feed(self, limit: int = 20) -> list[FeedEntry]:
        """The latest feed entries, oldest first."""
        rows = self.conn.execute(
            "SELECT at, kind, text FROM feed ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            FeedEntry(parse_db_time(row["at"]), row["kind"], row["text"])
            for row in reversed(rows)
        ]

    def record(self, event: Event, place: str) -> None:
        """Put a world event in the feed, and remember the ones worth remembering.

        `place` is the internal key of where it happened.
        """
        with self.conn:
            if event.kind == "finished":
                first = not self._done_before(event.text)
                self._insert_feed(event.at, "did", event.text)
                if first:
                    text, strength = (
                        f"{event.text}, for the first time",
                        FIRST_TIME_STRENGTH,
                    )
                else:
                    text, strength = event.text, FINISHED_STRENGTH
                self._insert_memory(event.at, place, text, strength)
            elif event.kind == "refused":
                self._insert_feed(event.at, "did", event.text)
                self._insert_memory(event.at, place, event.text, REFUSED_STRENGTH)
            else:
                self._insert_feed(event.at, "did", event.text)

    def remember(
        self,
        at: datetime,
        place: str,
        text: str,
        strength: float,
        person: str | None = None,
    ) -> None:
        """Make a memory. `person` is the internal key of who it is about, if anyone."""
        with self.conn:
            self._insert_memory(at, place, text, strength, person)

    def strengthen_day(self, day: date, now: datetime) -> int:
        """Strengthen every memory from a local day, as rereading that day does.

        Returns how many memories were strengthened.
        """
        start = datetime.combine(day, time()).astimezone()
        end = datetime.combine(day + timedelta(days=1), time()).astimezone()
        rows = self.conn.execute(
            "SELECT id, strength, touched_at FROM memories WHERE at >= ? AND at < ?",
            (db_time(start), db_time(end)),
        ).fetchall()
        with self.conn:
            for row in rows:
                current = strength_now(
                    row["strength"], parse_db_time(row["touched_at"]), now
                )
                self.conn.execute(
                    "UPDATE memories SET strength = ?, touched_at = ? WHERE id = ?",
                    (min(1.0, current + REREAD_BOOST), db_time(now), row["id"]),
                )
        return len(rows)

    def recall(self, place: str, now: datetime) -> list[Recollection]:
        """Bring back the strongest memories of this place, and strengthen them."""
        return self._recall("place", place, now)

    def recall_about(self, person: str, now: datetime) -> list[Recollection]:
        """Bring back the strongest memories about a person, and strengthen them."""
        return self._recall("person", person, now)

    def _recall(
        self, cue: Literal["place", "person"], value: str, now: datetime
    ) -> list[Recollection]:
        if cue not in ("place", "person"):
            raise ValueError(f"Memories cannot be recalled by {cue!r}.")
        rows = self.conn.execute(
            f"""
            SELECT id, at, text, strength, touched_at FROM memories
            WHERE {cue} = ?
              AND touched_at >= ?
              AND at <= ?
              AND (recalled_at IS NULL OR recalled_at <= ?)
            """,
            (
                value,
                db_time(now - LOOKBACK),
                db_time(now - RECALL_MIN_AGE),
                db_time(now - RECALL_COOLDOWN),
            ),
        ).fetchall()
        scored = sorted(
            (
                (
                    strength_now(
                        row["strength"], parse_db_time(row["touched_at"]), now
                    ),
                    row,
                )
                for row in rows
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )
        chosen = [(s, row) for s, row in scored if s >= RECALL_THRESHOLD][:RECALL_LIMIT]

        recollections = []
        with self.conn:
            for current, row in chosen:
                strengthened = min(1.0, current + RECALL_BOOST)
                self.conn.execute(
                    """
                    UPDATE memories
                    SET strength = ?, touched_at = ?, recalled_at = ?,
                        recalls = recalls + 1
                    WHERE id = ?
                    """,
                    (strengthened, db_time(now), db_time(now), row["id"]),
                )
                recollections.append(
                    Recollection(parse_db_time(row["at"]), row["text"], strengthened)
                )
        return sorted(recollections, key=lambda recollection: recollection.at)

    def _done_before(self, text: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM feed WHERE kind = 'did' AND text = ? LIMIT 1", (text,)
        ).fetchone()
        return row is not None

    def _insert_feed(self, at: datetime, kind: FeedKind, text: str) -> None:
        self.conn.execute(
            "INSERT INTO feed (at, kind, text) VALUES (?, ?, ?)",
            (db_time(at), kind, text),
        )

    def _insert_memory(
        self,
        at: datetime,
        place: str,
        text: str,
        strength: float,
        person: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO memories (at, place, person, text, strength, touched_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (db_time(at), place, person, text, strength, db_time(at)),
        )


def when_text(at: datetime, now: datetime) -> str:
    """When something happened, in plain words, relative to now and in local time."""
    then, today = to_local(at).date(), to_local(now).date()
    days = (today - then).days
    if days <= 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"on {then:%A}"
    return f"on {then.day} {then:%B}"
