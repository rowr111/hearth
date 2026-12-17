"""The live feed and memory, short-term and long-term.

The feed records everything that happens; some of it becomes a memory, 0 to 1
strong, that fades unless recalled by place, person or shared words, and is kept in
nightly reflection by coming back on different days, or at once if big. Kept ones
fade far more slowly, compete at the fixation ceiling, and come back half remembered
once faded to their floor. Only forgetting a letter or a person deletes any.
"""

import logging
import sqlite3
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from hearth.remembering.fixation import (
    MEMORY_CEILING,
    content_words,
    crowding,
    telling_words,
)
from hearth.storage import (
    columns,
    db_time,
    exists,
    from_row,
    how_many,
    marks,
    transaction,
)
from hearth.town.clock import reflection_day, reflection_span, when_text
from hearth.town.world import Event
from hearth.words import join, one_line, times

log = logging.getLogger(__name__)

type FeedKind = Literal["did", "noticed", "felt"]

# Strength halves every HALF_LIFE unless the memory is recalled.
HALF_LIFE = timedelta(hours=48)
# A kept memory fades far more slowly.
KEPT_HALF_LIFE = timedelta(weeks=3)

# Floors: a short-term memory's is below RECALL_THRESHOLD, so only rereading its day
# brings it back; a kept one's is above, so the right place always can.
FLOOR = 0.1
KEPT_FLOOR = 0.25
# The first kept memory of a person or a place, never half remembered.
FIRST_FLOOR = 0.4

# A big moment is kept the moment it happens, this strong.
BIG_STRENGTH = 0.9

# Faded memories put in a few words each night, and how long those words may be.
HALF_REMEMBERED_A_NIGHT = 3
MAX_GIST_CHARS = 240

# How strong a new memory starts.
FIRST_TIME_STRENGTH = 0.8
FINISHED_STRENGTH = 0.5
REFUSED_STRENGTH = 0.4

# A memory about someone starts, and is kept, at least this strong.
PERSON_STRENGTH = 0.85

# A cheerful or grumpy moment, by mood, makes a memory FEELING_BOOST stronger.
CHEERFUL = 0.7
GRUMPY = 0.3
FEELING_BOOST = 0.1

# A repeat lifts its memory REPEAT_SHARE of the way to REPEAT_CEILING, so a habit
# never outshines a moment that mattered (0.7 and up).
REPEAT_SHARE = 0.2
REPEAT_CEILING = 0.6

# Recall: at most RECALL_LIMIT memories still RECALL_THRESHOLD strong, none from the
# last RECALL_MIN_AGE (the feed has those) or recalled within RECALL_COOLDOWN.
RECALL_LIMIT = 3
RECALL_THRESHOLD = 0.2
RECALL_MIN_AGE = timedelta(hours=1)
RECALL_COOLDOWN = timedelta(hours=12)
RECALL_BOOST = 0.1

# Recall by words: at most WORD_RECALL_LIMIT more from earlier days, however faded,
# each sharing SHARED_WORDS cue words found in at most DISTINGUISHING_SHARE of them.
WORD_RECALL_LIMIT = 2
SHARED_WORDS = 2
DISTINGUISHING_SHARE = 0.25

# Rereading a day (in the diary) brings back that day's memories, strengthening each.
REREAD_BOOST = 0.15

# Anything untouched this long has faded below the threshold; kept memories, whose
# floor is above it, are always looked at.
LOOKBACK = timedelta(days=30)
# The two halves of what recall looks at, each on its own index: short-term memories
# touched since a moment, and kept ones.
_SHORT_TERM = "kept_at IS NULL AND touched_at >= ?"
_KEPT = "kept_at IS NOT NULL"

# Keeping makes a memory this strong. One the resident is reminded of on
# KEEP_AFTER_DAYS days is kept too; a place brings back the same ones daily, so
# being somewhere does not count.
KEEP_STRENGTH = 0.7
KEEP_AFTER_DAYS = 2
MAX_KEPT_CHARS = 320


@dataclass(frozen=True, slots=True)
class FeedEntry:
    id: int
    at: datetime
    kind: FeedKind
    text: str


@dataclass(frozen=True, slots=True)
class Recollection:
    """A memory brought back; `gist` is how it is half remembered, if it is."""

    at: datetime
    text: str
    strength: float
    times: int = 1
    mood: float | None = None
    gist: str | None = None

    def describe(self, now: datetime) -> str:
        if self.gist:
            return f"{when_text(self.at, now)}, as far as you can remember: {self.gist}"
        return f"{when_text(self.at, now)}: {self.text}{detail(self.times, self.mood)}"


@dataclass(frozen=True, slots=True)
class StoredMemory:
    """A memory as stored; `at` is when it last happened, and `gist` the words it
    is half remembered as, if any."""

    id: int
    at: datetime
    text: str
    strength: float
    kept: bool
    times: int = 1
    mood: float | None = None
    gist: str | None = None


@dataclass(frozen=True, slots=True)
class _MemoryRow:
    """A memory as stored: `at` is when it first happened and `last_at` when it last
    did; `touched_at` is when its strength was last set, to fade from."""

    id: int
    at: datetime
    last_at: datetime
    times: int
    place: str
    person: str | None
    text: str
    strength: float
    mood: float | None
    touched_at: datetime
    recalled_at: datetime | None
    recall_days: int
    reminded_at: datetime | None
    kept_at: datetime | None
    gist: str | None
    first_of: str | None

    @property
    def kept(self) -> bool:
        return self.kept_at is not None

    @property
    def floor(self) -> float:
        return _floor(self.kept, self.first_of is not None)

    def current(self, now: datetime) -> float:
        """How strong it is now."""
        return strength_now(
            self.strength,
            self.touched_at,
            now,
            kept=self.kept,
            first=self.first_of is not None,
        )

    def ready(self, now: datetime) -> bool:
        """Whether it may come back now: not too new, nor recalled too lately."""
        return self.last_at <= now - RECALL_MIN_AGE and (
            self.recalled_at is None or self.recalled_at <= now - RECALL_COOLDOWN
        )

    def stored(self, now: datetime) -> StoredMemory:
        return StoredMemory(
            self.id,
            self.last_at,
            self.text,
            self.current(now),
            self.kept,
            self.times,
            self.mood,
            self.gist,
        )


_COLUMNS = columns(_MemoryRow)


def strength_now(
    strength: float,
    touched_at: datetime,
    now: datetime,
    kept: bool = False,
    first: bool = False,
) -> float:
    """How strong a memory is now, faded since last touched, but not below its
    floor."""
    elapsed = max(timedelta(0), now - touched_at)
    half_life = KEPT_HALF_LIFE if kept else HALF_LIFE
    return max(_floor(kept, first), strength * 0.5 ** (elapsed / half_life))


def _floor(kept: bool, first: bool) -> float:
    """How low a memory can fade, kept or not, and the first of a person or place."""
    if not kept:
        return FLOOR
    return FIRST_FLOOR if first else KEPT_FLOOR


def feeling(mood: float | None) -> str | None:
    """How the resident felt, if strongly: "cheerful" or "grumpy"."""
    if mood is None:
        return None
    if mood >= CHEERFUL:
        return "cheerful"
    if mood < GRUMPY:
        return "grumpy"
    return None


def detail(count: int, mood: float | None) -> str:
    """What a memory adds to its words: " (4 times and you were cheerful)"."""
    parts = [times(count)] if count > 1 else []
    felt = feeling(mood)
    if felt is not None:
        parts.append(f"you were {felt}")
    return f" ({join(parts)})" if parts else ""


class Memory:
    def __init__(
        self,
        conn: sqlite3.Connection,
        names: Collection[str] = (),
        mood: Callable[[], float] | None = None,
    ) -> None:
        """`names` never count toward the ceiling or as words to recall by; `mood`
        says how the resident feels now, for each new memory."""
        self.conn = conn
        self.names = names
        self._mood = mood

    def add_feed(
        self, at: datetime, kind: FeedKind, text: str, letter: int | None = None
    ) -> None:
        """Put something in the feed. `letter` is the letter it came from, if any."""
        with transaction(self.conn):
            self._insert_feed(at, kind, text, letter)

    def recent_feed(self, limit: int = 20) -> list[FeedEntry]:
        """The latest feed entries, oldest first."""
        rows = self.conn.execute(
            f"SELECT {columns(FeedEntry)} FROM feed ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [from_row(FeedEntry, row) for row in reversed(rows)]

    def feed_count(self, starting: str, since: datetime) -> int:
        """How many feed lines starting with `starting` came at or after `since`."""
        return how_many(
            self.conn,
            "feed",
            "substr(text, 1, ?) = ? AND at >= ?",
            (len(starting), starting, db_time(since)),
        )

    def record(self, event: Event, place: str) -> None:
        """Put a world event in the feed, and remember those worth remembering."""
        with transaction(self.conn):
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
                self._add_memory(event.at, place, text, strength)
            elif event.kind == "refused":
                self._insert_feed(event.at, "did", event.text)
                self._add_memory(event.at, place, event.text, REFUSED_STRENGTH)
            else:
                self._insert_feed(event.at, "did", event.text)

    def remember(
        self,
        at: datetime,
        place: str,
        text: str,
        strength: float,
        *,
        person: str | None = None,
        big: bool = False,
        letter: int | None = None,
    ) -> int:
        """Make a memory and return its id; a `big` one is kept at once, BIG_STRENGTH
        strong."""
        with transaction(self.conn):
            return self._new_memory(
                at, place, text, strength, person=person, big=big, letter=letter
            )

    def note(
        self,
        at: datetime,
        kind: FeedKind,
        place: str,
        text: str,
        strength: float,
        *,
        person: str | None = None,
        big: bool = False,
        letter: int | None = None,
    ) -> None:
        """Put something in the feed and make a memory of it, both or neither."""
        with transaction(self.conn):
            self._insert_feed(at, kind, text, letter)
            self._new_memory(
                at, place, text, strength, person=person, big=big, letter=letter
            )

    def _new_memory(
        self,
        at: datetime,
        place: str,
        text: str,
        strength: float,
        *,
        person: str | None,
        big: bool,
        letter: int | None,
    ) -> int:
        """Make a memory, keeping a `big` one at once, in the caller's transaction."""
        if big:
            strength = max(strength, BIG_STRENGTH)
        memory_id = self._add_memory(
            at, place, text, strength, person=person, letter=letter
        )
        if big:
            self.keep(memory_id, at)
        return memory_id

    def forget_letters(self, letters: Collection[int]) -> int:
        """Forget for good what came from these letters: memories, their thread links
        and feed lines. Returns how many memories went."""
        ids = list(letters)
        if not ids:
            return 0
        places = marks(len(ids))
        with transaction(self.conn):
            self.conn.execute(
                "DELETE FROM thread_memories WHERE memory IN "
                f"(SELECT id FROM memories WHERE letter IN ({places}))",
                ids,
            )
            cursor = self.conn.execute(
                f"DELETE FROM memories WHERE letter IN ({places})", ids
            )
            self.conn.execute(f"DELETE FROM feed WHERE letter IN ({places})", ids)
        return cursor.rowcount

    def forget_person(self, person: str) -> int:
        """Forget for good every memory about `person`; returns how many."""
        with transaction(self.conn):
            self.conn.execute(
                "DELETE FROM thread_memories WHERE memory IN "
                "(SELECT id FROM memories WHERE person = ?)",
                (person,),
            )
            cursor = self.conn.execute(
                "DELETE FROM memories WHERE person = ?", (person,)
            )
        return cursor.rowcount

    def faded(
        self, now: datetime, limit: int = HALF_REMEMBERED_A_NIGHT
    ) -> list[StoredMemory]:
        """Kept memories faded to their floor, not yet half remembered, oldest first."""
        rows = self._select(
            "kept_at IS NOT NULL AND gist IS NULL AND first_of IS NULL ORDER BY at, id"
        )
        faded = [row for row in rows if row.current(now) <= KEPT_FLOOR]
        return [row.stored(now) for row in faded[:limit]]

    def half_remember(self, memory_id: int, gist: str) -> bool:
        """Keep the words a faded memory is half remembered as; False if they do not
        fit, or it is not waiting for them."""
        words = one_line(gist)
        if not 0 < len(words) <= MAX_GIST_CHARS:
            return False
        with transaction(self.conn):
            changed = self.conn.execute(
                """
                UPDATE memories SET gist = ?
                WHERE id = ? AND kept_at IS NOT NULL AND gist IS NULL
                """,
                (words, memory_id),
            ).rowcount
        return changed == 1

    def strengthen_day(self, day: date, now: datetime) -> int:
        """Strengthen every memory from a town day, as rereading it does; returns how
        many."""
        start, end = reflection_span(day)
        rows = self._select(
            "(at >= ? AND at < ?) OR (last_at >= ? AND last_at < ?)",
            (db_time(start), db_time(end), db_time(start), db_time(end)),
        )
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE memories SET strength = ?, touched_at = ? WHERE id = ?",
                [
                    (min(1.0, row.current(now) + REREAD_BOOST), db_time(now), row.id)
                    for row in rows
                ],
            )
        return len(rows)

    def memories_between(
        self, start: datetime, end: datetime, now: datetime
    ) -> list[StoredMemory]:
        """Every memory that happened from `start` to `end`, by when it last did."""
        rows = self._select(
            "(at >= ? AND at < ?) OR (last_at >= ? AND last_at < ?) "
            "ORDER BY last_at, id",
            (db_time(start), db_time(end), db_time(start), db_time(end)),
        )
        return [row.stored(now) for row in rows]

    def strongest(
        self, now: datetime, limit: int, kept: bool = False
    ) -> list[StoredMemory]:
        """The strongest memories now, kept or short-term, strongest first; looking
        does not count as recalling."""
        if kept:
            where, values = _KEPT, ()
        else:
            where, values = _SHORT_TERM, (db_time(now - LOOKBACK),)
        memories = [row.stored(now) for row in self._select(where, values)]
        return sorted(memories, key=lambda m: m.strength, reverse=True)[:limit]

    def keep(self, memory_id: int, at: datetime, text: str | None = None) -> bool:
        """Make a short-term memory long-term, in new words if given (the feed keeps
        what happened); False if there is none, or it loses at the ceiling."""
        row = next(iter(self._select("id = ?", (memory_id,))), None)
        if row is None or row.kept:
            return False
        words = text.strip() if text else ""
        if not words or len(words) > MAX_KEPT_CHARS:
            words = row.text
        return self._keep_row(row, words, at)

    def keep_well_recalled(self, at: datetime) -> int:
        """Keep every short-term memory recalled on KEEP_AFTER_DAYS days, the most
        often first, at least KEEP_STRENGTH strong; returns how many."""
        rows = self._select(
            "kept_at IS NULL AND recall_days >= ? ORDER BY recall_days DESC, at",
            (KEEP_AFTER_DAYS,),
        )
        return sum(self._keep_row(row, row.text, at) for row in rows)

    def _keep_row(self, row: _MemoryRow, words: str, at: datetime) -> bool:
        """Keep `row` in `words` if it wins its place at the ceiling; whether it did."""
        current = row.current(at)
        let_go = self._make_room(words, current, at)
        if let_go is None:
            return False
        at_least = PERSON_STRENGTH if row.person is not None else KEEP_STRENGTH
        with transaction(self.conn):
            self._let_go(let_go, at)
            self.conn.execute(
                """
                UPDATE memories
                SET kept_at = ?, strength = ?, touched_at = ?, text = ?
                WHERE id = ?
                """,
                (db_time(at), max(current, at_least), db_time(at), words, row.id),
            )
        return True

    def _make_room(self, text: str, strength: float, now: datetime) -> list[int] | None:
        """Which kept memories keeping `text` would replace: for each crowded word,
        the weakest, if weaker; None if `text` loses. Only those still above their
        floor count, so the ceiling is about what it keeps now."""
        held = [(row, row.current(now)) for row in self._select(_KEPT)]
        held = [(row, current) for row, current in held if current > row.floor]
        let_go: list[int] = []
        while crowded := crowding(
            text, [row.text for row, _ in held], MEMORY_CEILING, self.names
        ):
            about, positions = crowded[0]
            weakest = min(positions, key=lambda position: held[position][1])
            row, current = held.pop(weakest)
            if current >= strength:
                log.info(
                    'Not keeping "%s": what is kept about "%s" is stronger.',
                    text,
                    about,
                )
                return None
            log.info(
                'Keeping "%s" in place of "%s", about "%s".', text, row.text, about
            )
            let_go.append(row.id)
        return let_go

    def _let_go(self, memory_ids: list[int], at: datetime) -> None:
        """Send kept memories back to short-term, to fade from where they are."""
        rows = self._select(f"id IN ({marks(len(memory_ids))})", memory_ids)
        self.conn.executemany(
            """
            UPDATE memories
            SET kept_at = NULL, strength = ?, touched_at = ?, recall_days = 0
            WHERE id = ?
            """,
            [(row.current(at), db_time(at), row.id) for row in rows],
        )

    def recall(self, place: str, now: datetime, cue: str = "") -> list[Recollection]:
        """Bring back and strengthen the strongest memories of `place`, and any from
        earlier days sharing telling words with `cue`."""
        return self._recall(lambda row: row.place == place, now, cue, reminded=False)

    def recall_about(
        self, person: str, now: datetime, cue: str = ""
    ) -> list[Recollection]:
        """Bring back and strengthen the strongest memories about `person`, and any
        from earlier days sharing telling words with `cue`."""
        return self._recall(lambda row: row.person == person, now, cue, reminded=True)

    def _recall(
        self,
        matches: Callable[[_MemoryRow], bool],
        now: datetime,
        cue: str,
        *,
        reminded: bool,
    ) -> list[Recollection]:
        """Recall the memories `matches` picks, as recall and recall_about say;
        `reminded`, whether that counts as being reminded of them."""
        rows = self._select(_SHORT_TERM, (db_time(now - LOOKBACK),))
        rows += self._select(_KEPT)
        # Newest first, sorted here: an OR, or sorting in SQL, reads every memory.
        rows.sort(key=lambda row: (row.last_at, row.id), reverse=True)
        ready = [row for row in rows if row.ready(now)]
        # The sort is stable, so equally strong memories come back newest first.
        scored = sorted(
            ((row.current(now), row) for row in ready if matches(row)),
            key=lambda pair: pair[0],
            reverse=True,
        )
        cued = [(s, row) for s, row in scored if s >= RECALL_THRESHOLD][:RECALL_LIMIT]
        by_words = self._by_words(cue, rows, ready, {row.id for _, row in cued}, now)
        # Being reminded, by a person or words, counts toward keeping; a place does not.
        chosen = [(s, row, reminded) for s, row in cued]
        chosen += [(s, row, True) for s, row in by_words]

        return self._bring_back(chosen, now)

    def bring_back(
        self, memory_ids: Sequence[int], now: datetime
    ) -> list[Recollection]:
        """Bring back and strengthen these memories, as a thread moving on does; those
        just made or recalled are left be."""
        if not memory_ids:
            return []
        rows = self._select(f"id IN ({marks(len(memory_ids))})", tuple(memory_ids))
        chosen = [(row.current(now), row, True) for row in rows if row.ready(now)]
        return self._bring_back(chosen, now)

    def _bring_back(
        self, chosen: list[tuple[float, _MemoryRow, bool]], now: datetime
    ) -> list[Recollection]:
        """Strengthen the chosen memories (each with its strength now and whether
        it was a reminder) and return them, earliest first."""
        recollections = []
        with transaction(self.conn):
            for current, row, reminded in chosen:
                strengthened = min(1.0, current + RECALL_BOOST)
                new_day = reminded and (
                    row.reminded_at is None
                    or reflection_day(row.reminded_at) != reflection_day(now)
                )
                self.conn.execute(
                    """
                    UPDATE memories
                    SET strength = ?, touched_at = ?, recalled_at = ?,
                        reminded_at = coalesce(?, reminded_at),
                        recall_days = recall_days + ?
                    WHERE id = ?
                    """,
                    (
                        strengthened,
                        db_time(now),
                        db_time(now),
                        db_time(now) if reminded else None,
                        int(new_day),
                        row.id,
                    ),
                )
                # A kept memory faded to its floor comes back half remembered.
                faded = row.kept and current <= KEPT_FLOOR
                recollections.append(
                    Recollection(
                        row.last_at,
                        row.text,
                        strengthened,
                        row.times,
                        row.mood,
                        row.gist if faded else None,
                    )
                )
        return sorted(recollections, key=lambda recollection: recollection.at)

    def _by_words(
        self,
        cue: str,
        looked_at: list[_MemoryRow],
        ready: list[_MemoryRow],
        chosen: set[int],
        now: datetime,
    ) -> list[tuple[float, _MemoryRow]]:
        """Memories from earlier days sharing SHARED_WORDS telling words with `cue`,
        most shared first; today's, often what the cue is about, never make a word
        common."""
        wanted = content_words(cue, self.names)
        today = reflection_day(now)
        earlier = [row for row in looked_at if reflection_day(row.last_at) < today]
        if not wanted or not earlier:
            return []
        words = {row.id: content_words(row.text, self.names) for row in earlier}
        telling = telling_words(wanted, list(words.values()), DISTINGUISHING_SHARE)
        scored = []
        for row in ready:
            if row.id in chosen or row.id not in words:
                continue
            shared = len(words[row.id] & telling)
            if shared >= SHARED_WORDS:
                scored.append((shared, row.current(now), row))
        scored.sort(key=lambda found: (found[0], found[1]), reverse=True)
        return [(current, row) for _, current, row in scored[:WORD_RECALL_LIMIT]]

    def _done_before(self, text: str) -> bool:
        return exists(self.conn, "feed", "kind = 'did' AND text = ?", (text,))

    def _insert_feed(
        self, at: datetime, kind: FeedKind, text: str, letter: int | None = None
    ) -> None:
        self.conn.execute(
            "INSERT INTO feed (at, kind, text, letter) VALUES (?, ?, ?, ?)",
            (db_time(at), kind, text, letter),
        )

    def _add_memory(
        self,
        at: datetime,
        place: str,
        text: str,
        strength: float,
        *,
        person: str | None = None,
        letter: int | None = None,
    ) -> int:
        """Make a memory, or strengthen the same one at the same place, person and
        letter (so a letter taken down takes only its own). Returns its id."""
        mood = self._mood() if self._mood is not None else None
        if person is not None:
            strength = max(strength, PERSON_STRENGTH)
        if feeling(mood) is not None:
            strength += FEELING_BOOST
        strength = min(1.0, strength)
        same = self._select(
            "place = ? AND text = ? AND person IS ? AND letter IS ? "
            "ORDER BY last_at DESC, id DESC LIMIT 1",
            (place, text, person, letter),
        )
        row = next(iter(same), None)
        if row is None:
            [(memory_id,)] = self.conn.execute(
                """
                INSERT INTO memories
                    (at, last_at, place, person, letter, text, strength, mood,
                     touched_at, first_of)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id
                """,
                (
                    db_time(at),
                    db_time(at),
                    place,
                    person,
                    letter,
                    text,
                    strength,
                    mood,
                    db_time(at),
                    self._first_of(place, person),
                ),
            ).fetchall()
            return memory_id
        current = row.current(at)
        lifted = current + max(0.0, REPEAT_CEILING - current) * REPEAT_SHARE
        self.conn.execute(
            """
            UPDATE memories
            SET last_at = ?, times = times + 1, strength = ?, mood = ?, touched_at = ?
            WHERE id = ?
            """,
            (
                db_time(at),
                min(1.0, max(strength, lifted)),
                mood,
                db_time(at),
                row.id,
            ),
        )
        return row.id

    def _first_of(self, place: str, person: str | None) -> str | None:
        """Whether a new memory would be the first of its "person", or "place"."""
        if person is not None and not exists(
            self.conn, "memories", "person = ?", (person,)
        ):
            return "person"
        if not exists(self.conn, "memories", "place = ?", (place,)):
            return "place"
        return None

    def _select(self, where: str, values: Sequence[object] = ()) -> list[_MemoryRow]:
        """The memories `where` picks, in the order it gives, if any."""
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE {where}", values
        ).fetchall()
        return [from_row(_MemoryRow, row) for row in rows]
