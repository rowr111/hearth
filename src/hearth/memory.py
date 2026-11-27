"""The live feed and memory, short-term and long-term.

The feed records everything that happens: what the resident did, noticed and felt.
Some of it also becomes a memory, with a strength from 0 to 1. Memories fade unless
recalled. Recall is cued by place: being somewhere brings back what happened there,
and recalling a memory strengthens it, so memories of places the resident keeps
returning to stay alive while others fade.

A memory is short-term until it is kept: in nightly reflection the resident keeps the
few moments of its day that mattered, and a memory recalled often is kept too. Kept
memories fade far more slowly. No memory fades below a floor, so rereading a day can
still bring an old one back. A memory is not kept if too many vivid kept memories are
already about the same thing (see fixation).

Fading is worked out when needed, from the time since a memory was last strengthened,
so nothing has to rewrite the database as time passes. Nothing is ever deleted: a
memory that has faded is only left out.
"""

import logging
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

from hearth.clock import to_local
from hearth.fixation import MEMORY_CEILING, over_ceiling
from hearth.storage import db_time, parse_db_time
from hearth.world import Event

log = logging.getLogger(__name__)

type FeedKind = Literal["did", "noticed", "felt"]

# Strength halves every HALF_LIFE unless the memory is recalled.
HALF_LIFE = timedelta(hours=48)
# A kept memory fades far more slowly.
KEPT_HALF_LIFE = timedelta(weeks=3)

# No memory fades below its floor. A short-term memory's floor is below
# RECALL_THRESHOLD, so a place alone no longer brings it back, but rereading its day
# does. A kept memory's floor is above it, so the right place always can.
FLOOR = 0.1
KEPT_FLOOR = 0.25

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
# needs to look further back. Kept memories are the exception: their floor is above
# the threshold, so recall always looks at them.
LOOKBACK = timedelta(days=30)

# Keeping a memory makes it this strong. A memory recalled KEEP_AFTER_RECALLS times is
# kept as well.
KEEP_STRENGTH = 0.7
KEEP_AFTER_RECALLS = 5
MAX_KEPT_CHARS = 160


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


@dataclass(frozen=True, slots=True)
class StoredMemory:
    """A memory as it is stored. `id` is internal and never shown."""

    id: int
    at: datetime
    text: str
    strength: float
    kept: bool


def strength_now(
    strength: float, touched_at: datetime, now: datetime, kept: bool = False
) -> float:
    """How strong a memory is now, having faded since it was last touched, but never
    below its floor."""
    elapsed = max(timedelta(0), now - touched_at)
    half_life, floor = (KEPT_HALF_LIFE, KEPT_FLOOR) if kept else (HALF_LIFE, FLOOR)
    return max(floor, strength * 0.5 ** (elapsed / half_life))


class Memory:
    def __init__(self, conn: sqlite3.Connection, names: Collection[str] = ()) -> None:
        """`names` (the resident's own, the Keeper's) never count towards the
        fixation ceiling."""
        self.conn = conn
        self.names = names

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
            """
            SELECT id, strength, touched_at, kept_at FROM memories
            WHERE at >= ? AND at < ?
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        with self.conn:
            for row in rows:
                self.conn.execute(
                    "UPDATE memories SET strength = ?, touched_at = ? WHERE id = ?",
                    (
                        min(1.0, _current(row, now) + REREAD_BOOST),
                        db_time(now),
                        row["id"],
                    ),
                )
        return len(rows)

    def memories_between(
        self, start: datetime, end: datetime, now: datetime
    ) -> list[StoredMemory]:
        """Every memory made from `start` up to `end`, oldest first, with how strong
        each is now."""
        rows = self.conn.execute(
            """
            SELECT id, at, text, strength, touched_at, kept_at FROM memories
            WHERE at >= ? AND at < ?
            ORDER BY at, id
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        return [_stored(row, now) for row in rows]

    def strongest(
        self, now: datetime, limit: int, kept: bool = False
    ) -> list[StoredMemory]:
        """The strongest memories now, strongest first: kept ones, or short-term ones
        touched within LOOKBACK. This only looks: it does not count as recalling them.
        """
        if kept:
            where, values = "kept_at IS NOT NULL", ()
        else:
            where, values = (
                "kept_at IS NULL AND touched_at >= ?",
                (db_time(now - LOOKBACK),),
            )
        rows = self.conn.execute(
            f"""
            SELECT id, at, text, strength, touched_at, kept_at FROM memories
            WHERE {where}
            """,
            values,
        ).fetchall()
        memories = [_stored(row, now) for row in rows]
        return sorted(memories, key=lambda m: m.strength, reverse=True)[:limit]

    def keep(self, memory_id: int, at: datetime, text: str | None = None) -> bool:
        """Make a short-term memory long-term, in new words if given (the feed keeps
        what really happened). Returns False if there is no such short-term memory,
        or if keeping it would go over the fixation ceiling."""
        row = self.conn.execute(
            "SELECT text, strength, touched_at, kept_at FROM memories WHERE id = ?",
            (memory_id,),
        ).fetchone()
        if row is None or row["kept_at"] is not None:
            return False
        words = text.strip() if text else ""
        if not words or len(words) > MAX_KEPT_CHARS:
            words = row["text"]
        if self._too_much_about(words, at):
            return False
        with self.conn:
            self.conn.execute(
                """
                UPDATE memories
                SET kept_at = ?, strength = ?, touched_at = ?, text = ?
                WHERE id = ?
                """,
                (
                    db_time(at),
                    max(_current(row, at), KEEP_STRENGTH),
                    db_time(at),
                    words,
                    memory_id,
                ),
            )
        return True

    def keep_well_recalled(self, at: datetime) -> int:
        """Keep every short-term memory recalled at least KEEP_AFTER_RECALLS times,
        the most recalled first, within the fixation ceiling.

        Returns how many were kept.
        """
        rows = self.conn.execute(
            """
            SELECT id, text FROM memories
            WHERE kept_at IS NULL AND recalls >= ?
            ORDER BY recalls DESC, at
            """,
            (KEEP_AFTER_RECALLS,),
        ).fetchall()
        kept = 0
        for row in rows:
            if self._too_much_about(row["text"], at):
                continue
            with self.conn:
                self.conn.execute(
                    "UPDATE memories SET kept_at = ? WHERE id = ?",
                    (db_time(at), row["id"]),
                )
            kept += 1
        return kept

    def _too_much_about(self, text: str, now: datetime) -> bool:
        """Whether keeping `text` would go over the fixation ceiling.

        Only kept memories still vivid, above their floor, count. One fades to its
        floor about a month after it was last kept or recalled, so the ceiling is
        about what the resident keeps now, not everything it ever kept.
        """
        rows = self.conn.execute(
            """
            SELECT text, strength, touched_at, kept_at FROM memories
            WHERE kept_at IS NOT NULL
            """
        ).fetchall()
        vivid = [row["text"] for row in rows if _current(row, now) > KEPT_FLOOR]
        crowded = over_ceiling(text, vivid, MEMORY_CEILING, self.names)
        if crowded is not None:
            log.info('Not keeping "%s": enough is kept about "%s".', text, crowded)
        return crowded is not None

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
            SELECT id, at, text, strength, touched_at, kept_at FROM memories
            WHERE {cue} = ?
              AND (touched_at >= ? OR kept_at IS NOT NULL)
              AND at <= ?
              AND (recalled_at IS NULL OR recalled_at <= ?)
            ORDER BY at DESC
            """,
            (
                value,
                db_time(now - LOOKBACK),
                db_time(now - RECALL_MIN_AGE),
                db_time(now - RECALL_COOLDOWN),
            ),
        ).fetchall()
        # Newest first, and the sort is stable, so equally strong memories are
        # recalled newest first.
        scored = sorted(
            ((_current(row, now), row) for row in rows),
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


def _stored(row: sqlite3.Row, now: datetime) -> StoredMemory:
    return StoredMemory(
        id=row["id"],
        at=parse_db_time(row["at"]),
        text=row["text"],
        strength=_current(row, now),
        kept=row["kept_at"] is not None,
    )


def _current(row: sqlite3.Row, now: datetime) -> float:
    """How strong a stored memory is now."""
    return strength_now(
        row["strength"],
        parse_db_time(row["touched_at"]),
        now,
        kept=row["kept_at"] is not None,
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
