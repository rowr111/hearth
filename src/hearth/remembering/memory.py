"""The live feed and memory, short-term and long-term.

The feed records everything that happens; some of it also becomes a memory, 0 to 1
strong, that fades unless recalled. Recall is cued by place, by person, and by words
shared with what is in front of the resident. A repeat strengthens the memory it
has, never past a moment that mattered; a strong feeling, or a person, makes a
stronger one.

A memory is kept in nightly reflection, by coming back on different days, or at
once for a big moment. Kept memories fade far more slowly and compete at the
fixation ceiling; one faded to its floor comes back half remembered, in a few
words, but the first of a person or a place never fades that far. Fading is worked
out when needed, and nothing is ever deleted.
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
from hearth.storage import db_time, exists, how_many, marks, parse_db_time, transaction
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

_COLUMNS = (
    "id, at, last_at, times, place, person, text, strength, mood, touched_at, "
    "recalled_at, recall_days, reminded_at, kept_at, gist, first_of"
)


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
    half_life, floor = (KEPT_HALF_LIFE, KEPT_FLOOR) if kept else (HALF_LIFE, FLOOR)
    if kept and first:
        floor = FIRST_FLOOR
    return max(floor, strength * 0.5 ** (elapsed / half_life))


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
            "SELECT id, at, kind, text FROM feed ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            FeedEntry(row["id"], parse_db_time(row["at"]), row["kind"], row["text"])
            for row in reversed(rows)
        ]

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
        person: str | None = None,
        big: bool = False,
        letter: int | None = None,
    ) -> int:
        """Make a memory and return its id; a `big` one is kept at once, BIG_STRENGTH
        strong."""
        with transaction(self.conn):
            return self._new_memory(at, place, text, strength, person, big, letter)

    def note(
        self,
        at: datetime,
        kind: FeedKind,
        text: str,
        place: str,
        strength: float,
        person: str | None = None,
        big: bool = False,
        letter: int | None = None,
    ) -> None:
        """Put something in the feed and make a memory of it, both or neither."""
        with transaction(self.conn):
            self._insert_feed(at, kind, text, letter)
            self._new_memory(at, place, text, strength, person, big, letter)

    def _new_memory(
        self,
        at: datetime,
        place: str,
        text: str,
        strength: float,
        person: str | None,
        big: bool,
        letter: int | None,
    ) -> int:
        """Make a memory, keeping a `big` one at once, in the caller's transaction."""
        if big:
            strength = max(strength, BIG_STRENGTH)
        memory_id = self._add_memory(at, place, text, strength, person, letter)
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
        rows = self.conn.execute(
            f"""
            SELECT {_COLUMNS} FROM memories
            WHERE kept_at IS NOT NULL AND gist IS NULL AND first_of IS NULL
            ORDER BY at, id
            """
        ).fetchall()
        faded = [row for row in rows if _current(row, now) <= KEPT_FLOOR]
        return [_stored(row, now) for row in faded[:limit]]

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
        rows = self.conn.execute(
            """
            SELECT id, strength, touched_at, kept_at, first_of FROM memories
            WHERE (at >= ? AND at < ?) OR (last_at >= ? AND last_at < ?)
            """,
            (db_time(start), db_time(end), db_time(start), db_time(end)),
        ).fetchall()
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE memories SET strength = ?, touched_at = ? WHERE id = ?",
                [
                    (
                        min(1.0, _current(row, now) + REREAD_BOOST),
                        db_time(now),
                        row["id"],
                    )
                    for row in rows
                ],
            )
        return len(rows)

    def memories_between(
        self, start: datetime, end: datetime, now: datetime
    ) -> list[StoredMemory]:
        """Every memory that happened from `start` to `end`, by when it last did."""
        rows = self.conn.execute(
            f"""
            SELECT {_COLUMNS} FROM memories
            WHERE (at >= ? AND at < ?) OR (last_at >= ? AND last_at < ?)
            ORDER BY last_at, id
            """,
            (db_time(start), db_time(end), db_time(start), db_time(end)),
        ).fetchall()
        return [_stored(row, now) for row in rows]

    def strongest(
        self, now: datetime, limit: int, kept: bool = False
    ) -> list[StoredMemory]:
        """The strongest memories now, kept or short-term, strongest first; looking
        does not count as recalling."""
        if kept:
            where, values = _KEPT, ()
        else:
            where, values = _SHORT_TERM, (db_time(now - LOOKBACK),)
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE {where}", values
        ).fetchall()
        memories = [_stored(row, now) for row in rows]
        return sorted(memories, key=lambda m: m.strength, reverse=True)[:limit]

    def keep(self, memory_id: int, at: datetime, text: str | None = None) -> bool:
        """Make a short-term memory long-term, in new words if given (the feed keeps
        what happened); False if there is none, or it loses at the ceiling."""
        row = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE id = ?", (memory_id,)
        ).fetchone()
        if row is None or row["kept_at"] is not None:
            return False
        words = text.strip() if text else ""
        if not words or len(words) > MAX_KEPT_CHARS:
            words = row["text"]
        return self._keep_row(row, words, at)

    def keep_well_recalled(self, at: datetime) -> int:
        """Keep every short-term memory recalled on KEEP_AFTER_DAYS days, the most
        often first, at least KEEP_STRENGTH strong; returns how many."""
        rows = self.conn.execute(
            f"""
            SELECT {_COLUMNS} FROM memories
            WHERE kept_at IS NULL AND recall_days >= ?
            ORDER BY recall_days DESC, at
            """,
            (KEEP_AFTER_DAYS,),
        ).fetchall()
        return sum(self._keep_row(row, row["text"], at) for row in rows)

    def _keep_row(self, row: sqlite3.Row, words: str, at: datetime) -> bool:
        """Keep `row` in `words` if it wins its place at the ceiling; whether it did."""
        current = _current(row, at)
        let_go = self._make_room(words, current, at)
        if let_go is None:
            return False
        floor = PERSON_STRENGTH if row["person"] is not None else KEEP_STRENGTH
        with transaction(self.conn):
            self._let_go(let_go, at)
            self.conn.execute(
                """
                UPDATE memories
                SET kept_at = ?, strength = ?, touched_at = ?, text = ?
                WHERE id = ?
                """,
                (db_time(at), max(current, floor), db_time(at), words, row["id"]),
            )
        return True

    def _make_room(self, text: str, strength: float, now: datetime) -> list[int] | None:
        """Which kept memories keeping `text` would replace: for each crowded word,
        the weakest, if weaker; None if `text` loses. Only those still above their
        floor count, so the ceiling is about what it keeps now."""
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE {_KEPT}"
        ).fetchall()
        held = [(row, _current(row, now)) for row in rows]
        held = [(row, current) for row, current in held if current > _floor(row)]
        let_go: list[int] = []
        while crowded := crowding(
            text, [row["text"] for row, _ in held], MEMORY_CEILING, self.names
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
                'Keeping "%s" in place of "%s", about "%s".', text, row["text"], about
            )
            let_go.append(row["id"])
        return let_go

    def _let_go(self, memory_ids: list[int], at: datetime) -> None:
        """Send kept memories back to short-term, to fade from where they are."""
        rows = self.conn.execute(
            "SELECT id, strength, touched_at, kept_at, first_of FROM memories "
            f"WHERE id IN ({marks(len(memory_ids))})",
            memory_ids,
        ).fetchall()
        self.conn.executemany(
            """
            UPDATE memories
            SET kept_at = NULL, strength = ?, touched_at = ?, recall_days = 0
            WHERE id = ?
            """,
            [(_current(row, at), db_time(at), row["id"]) for row in rows],
        )

    def recall(self, place: str, now: datetime, cue: str = "") -> list[Recollection]:
        """Bring back and strengthen the strongest memories of `place`, and any from
        earlier days sharing telling words with `cue`."""
        return self._recall("place", place, now, cue)

    def recall_about(
        self, person: str, now: datetime, cue: str = ""
    ) -> list[Recollection]:
        """Bring back and strengthen the strongest memories about `person`, and any
        from earlier days sharing telling words with `cue`."""
        return self._recall("person", person, now, cue)

    def _recall(
        self, by: Literal["place", "person"], value: str, now: datetime, cue: str
    ) -> list[Recollection]:
        if by not in ("place", "person"):
            raise ValueError(f"Memories cannot be recalled by {by!r}.")
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE {_SHORT_TERM} "
            f"UNION ALL SELECT {_COLUMNS} FROM memories WHERE {_KEPT}",
            (db_time(now - LOOKBACK),),
        ).fetchall()
        # Newest first, sorted here: an OR, or sorting in SQL, reads every memory.
        rows.sort(key=lambda row: (row["last_at"], row["id"]), reverse=True)
        ready = [row for row in rows if _ready(row, now)]
        # The sort is stable, so equally strong memories come back newest first.
        scored = sorted(
            ((_current(row, now), row) for row in ready if row[by] == value),
            key=lambda pair: pair[0],
            reverse=True,
        )
        cued = [(s, row) for s, row in scored if s >= RECALL_THRESHOLD][:RECALL_LIMIT]
        by_words = self._by_words(cue, rows, ready, {row["id"] for _, row in cued}, now)
        # Being reminded, by a person or words, counts toward keeping; a place does not.
        chosen = [(s, row, by == "person") for s, row in cued]
        chosen += [(s, row, True) for s, row in by_words]

        return self._bring_back(chosen, now)

    def bring_back(
        self, memory_ids: Sequence[int], now: datetime
    ) -> list[Recollection]:
        """Bring back and strengthen these memories, as a thread moving on does; those
        just made or recalled are left be."""
        if not memory_ids:
            return []
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE id IN ({marks(len(memory_ids))})",
            tuple(memory_ids),
        ).fetchall()
        chosen = [(_current(row, now), row, True) for row in rows if _ready(row, now)]
        return self._bring_back(chosen, now)

    def _bring_back(
        self, chosen: list[tuple[float, sqlite3.Row, bool]], now: datetime
    ) -> list[Recollection]:
        """Strengthen the chosen memories (strength now, row, whether reminded) and
        return them, earliest first."""
        recollections = []
        with transaction(self.conn):
            for current, row, reminded in chosen:
                strengthened = min(1.0, current + RECALL_BOOST)
                last_reminded = row["reminded_at"]
                new_day = reminded and (
                    last_reminded is None
                    or reflection_day(parse_db_time(last_reminded))
                    != reflection_day(now)
                )
                self.conn.execute(
                    """
                    UPDATE memories
                    SET strength = ?, touched_at = ?, recalled_at = ?,
                        reminded_at = ?, recall_days = recall_days + ?
                    WHERE id = ?
                    """,
                    (
                        strengthened,
                        db_time(now),
                        db_time(now),
                        db_time(now) if reminded else last_reminded,
                        int(new_day),
                        row["id"],
                    ),
                )
                # A kept memory faded to its floor comes back half remembered.
                faded = row["kept_at"] is not None and current <= KEPT_FLOOR
                recollections.append(
                    Recollection(
                        parse_db_time(row["last_at"]),
                        row["text"],
                        strengthened,
                        row["times"],
                        row["mood"],
                        row["gist"] if faded else None,
                    )
                )
        return sorted(recollections, key=lambda recollection: recollection.at)

    def _by_words(
        self,
        cue: str,
        looked_at: list[sqlite3.Row],
        ready: list[sqlite3.Row],
        chosen: set[int],
        now: datetime,
    ) -> list[tuple[float, sqlite3.Row]]:
        """Memories from earlier days sharing SHARED_WORDS telling words with `cue`,
        most shared first; today's, often what the cue is about, never make a word
        common."""
        wanted = content_words(cue, self.names)
        today = reflection_day(now)
        earlier = [
            row
            for row in looked_at
            if reflection_day(parse_db_time(row["last_at"])) < today
        ]
        if not wanted or not earlier:
            return []
        words = {row["id"]: content_words(row["text"], self.names) for row in earlier}
        telling = telling_words(wanted, list(words.values()), DISTINGUISHING_SHARE)
        scored = []
        for row in ready:
            if row["id"] in chosen or row["id"] not in words:
                continue
            shared = len(words[row["id"]] & telling)
            if shared >= SHARED_WORDS:
                scored.append((shared, _current(row, now), row))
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
        row = self.conn.execute(
            f"""
            SELECT {_COLUMNS} FROM memories
            WHERE place = ? AND text = ? AND person IS ? AND letter IS ?
            ORDER BY last_at DESC, id DESC LIMIT 1
            """,
            (place, text, person, letter),
        ).fetchone()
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
        current = _current(row, at)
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
                row["id"],
            ),
        )
        return row["id"]

    def _first_of(self, place: str, person: str | None) -> str | None:
        """Whether a new memory would be the first of its "person", or "place"."""
        if person is not None and not exists(
            self.conn, "memories", "person = ?", (person,)
        ):
            return "person"
        if not exists(self.conn, "memories", "place = ?", (place,)):
            return "place"
        return None


def _ready(row: sqlite3.Row, now: datetime) -> bool:
    """Whether a memory may come back now: not too new, nor recalled too lately."""
    recalled = row["recalled_at"]
    return parse_db_time(row["last_at"]) <= now - RECALL_MIN_AGE and (
        recalled is None or parse_db_time(recalled) <= now - RECALL_COOLDOWN
    )


def _stored(row: sqlite3.Row, now: datetime) -> StoredMemory:
    return StoredMemory(
        id=row["id"],
        at=parse_db_time(row["last_at"]),
        text=row["text"],
        strength=_current(row, now),
        kept=row["kept_at"] is not None,
        times=row["times"],
        mood=row["mood"],
        gist=row["gist"],
    )


def _floor(row: sqlite3.Row) -> float:
    """How low a kept memory can fade."""
    return FIRST_FLOOR if row["first_of"] is not None else KEPT_FLOOR


def _current(row: sqlite3.Row, now: datetime) -> float:
    """How strong a stored memory is now."""
    return strength_now(
        row["strength"],
        parse_db_time(row["touched_at"]),
        now,
        kept=row["kept_at"] is not None,
        first=row["first_of"] is not None,
    )
