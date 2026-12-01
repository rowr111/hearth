"""The live feed and memory, short-term and long-term.

The feed records everything that happens: what the resident did, noticed and felt.
Some of it also becomes a memory, with a strength from 0 to 1. Memories fade unless
recalled. Recall is cued by place: being somewhere brings back what happened there,
and recalling a memory strengthens it, so memories of places the resident keeps
returning to stay alive while others fade. Recall is also cued by person, and by
words: a memory comes back when what is in front of the resident shares two or more
distinguishing words with it (a word found in nearly every memory reminds it of
nothing).

The same thing happening again strengthens the memory it already has instead of
making a copy, but never past what a moment that mattered starts at: habits are
remembered, just not as vividly. A memory keeps how the resident felt, and a strong
feeling makes a stronger memory. Memories about someone start stronger than others:
people are what it is asked about, and what somebody is waiting on.

A memory is short-term until it is kept: in nightly reflection the resident keeps the
few moments of its day that mattered, and a memory that something reminded it of
(shared words, or a person) on different days is kept too. A big moment, such as the
first note from the owner, is kept the moment it happens. Kept memories fade far more
slowly. No memory fades below a floor, so rereading a day can still bring an old one
back. When too many vivid kept memories are already about the same thing (see
fixation), a new one must be stronger than the weakest of them to be kept, and takes
its place: that one goes back to fading.

A kept memory faded to its floor is half remembered: reflection puts it in a few
words, with the detail worn off, and that is how it comes back ("as far as you can
remember: ..."). The first memory of a person or a place is protected: kept, it has
a higher floor, so it never fades that far and keeps its detail.

Fading is worked out when needed, from the time since a memory was last strengthened,
so nothing has to rewrite the database as time passes. Nothing is ever deleted: a
memory that has faded is only left out.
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
from hearth.storage import db_time, parse_db_time, transaction
from hearth.town.clock import reflection_day, reflection_span, when_text
from hearth.town.world import Event
from hearth.words import join, one_line, times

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
# A kept memory that was the first of a person or a place fades no lower than this,
# above KEPT_FLOOR, so it is never half remembered.
FIRST_FLOOR = 0.4

# A big moment is kept the moment it happens, this strong.
BIG_STRENGTH = 0.9

# Each night at most HALF_REMEMBERED_A_NIGHT faded memories are put in a few words,
# at most MAX_GIST_CHARS long.
HALF_REMEMBERED_A_NIGHT = 3
MAX_GIST_CHARS = 240

# How strong a new memory starts.
FIRST_TIME_STRENGTH = 0.8
FINISHED_STRENGTH = 0.5
REFUSED_STRENGTH = 0.4

# A memory about someone starts at least this strong, and is kept at least this
# strong.
PERSON_STRENGTH = 0.85

# A moment when the resident was cheerful (mood at least CHEERFUL) or grumpy (below
# GRUMPY), in needs' words, makes a memory FEELING_BOOST stronger.
CHEERFUL = 0.7
GRUMPY = 0.3
FEELING_BOOST = 0.1

# The same thing happening again, at the same place and about the same person, lifts
# its memory REPEAT_SHARE of the way to REPEAT_CEILING, and never lowers it, so a
# habit never outshines a moment that mattered (those start at 0.7 and up).
REPEAT_SHARE = 0.2
REPEAT_CEILING = 0.6

# Recall: at most RECALL_LIMIT memories at a time, only those still at least
# RECALL_THRESHOLD strong, not ones from the last RECALL_MIN_AGE (the recent feed
# covers those), and not one recalled within RECALL_COOLDOWN. Each recall adds
# RECALL_BOOST to its strength.
RECALL_LIMIT = 3
RECALL_THRESHOLD = 0.2
RECALL_MIN_AGE = timedelta(hours=1)
RECALL_COOLDOWN = timedelta(hours=12)
RECALL_BOOST = 0.1

# Recall by words brings back at most WORD_RECALL_LIMIT more memories from earlier
# days (today is in the feed), each sharing at least SHARED_WORDS distinguishing words
# with the cue, however faded. A word is distinguishing if it is in at most
# DISTINGUISHING_SHARE of the memories from earlier days looked at (or in only one).
WORD_RECALL_LIMIT = 2
SHARED_WORDS = 2
DISTINGUISHING_SHARE = 0.25

# Rereading a day (in the diary) brings back that day's memories, strengthening each.
REREAD_BOOST = 0.15

# Anything untouched for this long has faded far below the threshold, so recall never
# needs to look further back. Kept memories are the exception: their floor is above
# the threshold, so recall always looks at them.
LOOKBACK = timedelta(days=30)

# Keeping a memory makes it this strong. A memory that something reminds the
# resident of (shared words, or a person) on KEEP_AFTER_DAYS different days is kept
# as well. Being somewhere does not count: it brings back the same strongest
# memories of a place every day.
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
    """A memory brought back: `at` is when it last happened, `times` how often it
    has, and `mood` how the resident felt then, if known. `gist` is how it is half
    remembered, if it is: faded, and put in a few words."""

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
    """A memory as it is stored. `id` is internal and never shown. `at` is when it
    last happened, `times` how often it has, and `mood` how the resident felt then,
    if known. `gist` is the few words it is half remembered as, once faded, if
    reflection has put it so."""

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
    """How strong a memory is now, having faded since it was last touched, but never
    below its floor: higher for a kept memory, and higher still for a kept one that
    was the `first` of a person or a place."""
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
    """What a memory adds to its words for the resident: how often it happened, and
    a strong feeling at the time, as " (4 times and you were cheerful)"."""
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
        """`names` (the resident's own, the Keeper's) never count toward the
        fixation ceiling, nor as words to recall by. `mood`, if given, says how the
        resident feels right now, which each new memory keeps."""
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
        """How many lines of the feed starting with the words `starting` were put in
        at or after `since`."""
        return self.conn.execute(
            "SELECT count(*) FROM feed WHERE substr(text, 1, ?) = ? AND at >= ?",
            (len(starting), starting, db_time(since)),
        ).fetchone()[0]

    def record(self, event: Event, place: str) -> None:
        """Put a world event in the feed, and remember the ones worth remembering.

        `place` is the internal key of where it happened.
        """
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
        """Make a memory, and return its id. `person` is the internal key of who it
        is about, if anyone, and `letter` the letter it came from, if any. A `big`
        moment is kept at once, BIG_STRENGTH strong, as it competes at the fixation
        ceiling."""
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
        """Put something in the feed and make a memory of it, in the same words, both
        or neither. `person`, `big` and `letter` are as for remember."""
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
        """Make a memory, as remember says, keeping a `big` one at once; returns its
        id. Called inside a transaction, so a big one is kept or not made at all."""
        if big:
            strength = max(strength, BIG_STRENGTH)
        memory_id = self._add_memory(at, place, text, strength, person, letter)
        if big:
            self.keep(memory_id, at)
        return memory_id

    def forget_letters(self, letters: Collection[int]) -> int:
        """Forget everything that came from these letters (by id), for good: the
        memories, their links to threads, and the lines in the feed. Returns how
        many memories were forgotten."""
        ids = list(letters)
        if not ids:
            return 0
        marks = ", ".join("?" * len(ids))
        with transaction(self.conn):
            self.conn.execute(
                "DELETE FROM thread_memories WHERE memory IN "
                f"(SELECT id FROM memories WHERE letter IN ({marks}))",
                ids,
            )
            cursor = self.conn.execute(
                f"DELETE FROM memories WHERE letter IN ({marks})", ids
            )
            self.conn.execute(f"DELETE FROM feed WHERE letter IN ({marks})", ids)
        return cursor.rowcount

    def forget_person(self, person: str) -> int:
        """Forget every memory about a person (by internal key), for good, with their
        links to threads. Returns how many were forgotten."""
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
        """Kept memories faded to their floor and not yet put in a few words, the
        oldest first: those to half remember next."""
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
        """Keep the few words a faded memory is half remembered as. Returns False if
        they are empty or too long, or the memory is not one waiting for them."""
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
        """Strengthen every memory from one of the town's days (days begin at
        4 am), as rereading that day does: those that first happened then, and those
        that last did.

        Returns how many memories were strengthened.
        """
        start, end = reflection_span(day)
        rows = self.conn.execute(
            """
            SELECT id, strength, touched_at, kept_at, first_of FROM memories
            WHERE (at >= ? AND at < ?) OR (last_at >= ? AND last_at < ?)
            """,
            (db_time(start), db_time(end), db_time(start), db_time(end)),
        ).fetchall()
        with transaction(self.conn):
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
        """Every memory that happened from `start` up to `end`, for the first time or
        again, in the order each last happened, with how strong each is now."""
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
            f"SELECT {_COLUMNS} FROM memories WHERE {where}", values
        ).fetchall()
        memories = [_stored(row, now) for row in rows]
        return sorted(memories, key=lambda m: m.strength, reverse=True)[:limit]

    def keep(self, memory_id: int, at: datetime, text: str | None = None) -> bool:
        """Make a short-term memory long-term, in new words if given (the feed keeps
        what really happened). Returns False if there is no such short-term memory,
        or if it loses at the fixation ceiling."""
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
        """Keep every short-term memory that something reminded the resident of on
        at least KEEP_AFTER_DAYS different days, the most often first, each as it
        competes at the fixation ceiling. It carries its recalls with it: they already
        made it stronger. It is kept at least KEEP_STRENGTH strong, as a moment kept
        in nightly reflection is: coming back on different days is as good a reason.

        Returns how many were kept.
        """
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
        """Make the short-term memory `row` long-term, in `words`, if it wins its place
        at the fixation ceiling (see _make_room), at least as strong as its floor.
        Returns whether it was kept."""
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
        """Which kept memories keeping `text`, `strength` strong now, would take the
        place of: for each word or pair over the fixation ceiling, the weakest vivid
        kept memory holding it, if `text` is stronger. None if `text` loses.

        Only kept memories still vivid, above their floor, count. One fades to its
        floor about a month after it was last kept or recalled, so the ceiling is
        about what the resident keeps now, not everything it ever kept.
        """
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE kept_at IS NOT NULL"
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
        """Send kept memories back to short-term, to fade from where they are now.
        They must come back to mind on new days to be kept again."""
        for memory_id in memory_ids:
            row = self.conn.execute(
                "SELECT strength, touched_at, kept_at, first_of FROM memories WHERE id = ?",
                (memory_id,),
            ).fetchone()
            self.conn.execute(
                """
                UPDATE memories
                SET kept_at = NULL, strength = ?, touched_at = ?, recall_days = 0
                WHERE id = ?
                """,
                (_current(row, at), db_time(at), memory_id),
            )

    def recall(self, place: str, now: datetime, cue: str = "") -> list[Recollection]:
        """Bring back the strongest memories of this place, and any from earlier days
        that share distinguishing words with `cue`, and strengthen them."""
        return self._recall("place", place, now, cue)

    def recall_about(
        self, person: str, now: datetime, cue: str = ""
    ) -> list[Recollection]:
        """Bring back the strongest memories about a person, and any from earlier
        days that share distinguishing words with `cue`, and strengthen them."""
        return self._recall("person", person, now, cue)

    def _recall(
        self, by: Literal["place", "person"], value: str, now: datetime, cue: str
    ) -> list[Recollection]:
        if by not in ("place", "person"):
            raise ValueError(f"Memories cannot be recalled by {by!r}.")
        rows = self.conn.execute(
            f"""
            SELECT {_COLUMNS} FROM memories
            WHERE touched_at >= ? OR kept_at IS NOT NULL
            ORDER BY last_at DESC
            """,
            (db_time(now - LOOKBACK),),
        ).fetchall()
        ready = [row for row in rows if _ready(row, now)]
        # Newest first, and the sort is stable, so equally strong memories are
        # recalled newest first.
        scored = sorted(
            ((_current(row, now), row) for row in ready if row[by] == value),
            key=lambda pair: pair[0],
            reverse=True,
        )
        cued = [(s, row) for s, row in scored if s >= RECALL_THRESHOLD][:RECALL_LIMIT]
        by_words = self._by_words(cue, rows, ready, {row["id"] for _, row in cued}, now)
        # Being reminded, by a person or by words, counts toward keeping a memory;
        # being somewhere only strengthens it.
        chosen = [(s, row, by == "person") for s, row in cued]
        chosen += [(s, row, True) for s, row in by_words]

        return self._bring_back(chosen, now)

    def bring_back(
        self, memory_ids: Sequence[int], now: datetime
    ) -> list[Recollection]:
        """Bring back these memories, as something linked to them reminds it of them
        (a thread moving on, see threads), and strengthen them. Those just made, or
        just recalled, are left be."""
        if not memory_ids:
            return []
        marks = ", ".join("?" for _ in memory_ids)
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE id IN ({marks})", tuple(memory_ids)
        ).fetchall()
        chosen = [(_current(row, now), row, True) for row in rows if _ready(row, now)]
        return self._bring_back(chosen, now)

    def _bring_back(
        self, chosen: list[tuple[float, sqlite3.Row, bool]], now: datetime
    ) -> list[Recollection]:
        """Strengthen the memories chosen to come back, each as (how strong it is
        now, its row, whether something reminded it of it), and return them, the
        earliest first."""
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
        """The memories from earlier days that share at least SHARED_WORDS
        distinguishing words with `cue`, the most shared first, then the strongest.
        How often a word turns up is counted over the memories from earlier days
        `looked_at`: today's, which the cue is often about, never make a word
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
        row = self.conn.execute(
            "SELECT 1 FROM feed WHERE kind = 'did' AND text = ? LIMIT 1", (text,)
        ).fetchone()
        return row is not None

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
        """Make a memory, or strengthen the one it already has of the same thing at
        the same place, about the same person, from the same letter (so a letter
        taken down takes only its own memories with it). A new memory notes whether
        it is the first of its person, or else of its place. Returns its id."""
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
        """Whether a new memory would be the first of its person ("person"), or
        else of its place ("place")."""
        if (
            person is not None
            and not self.conn.execute(
                "SELECT 1 FROM memories WHERE person = ? LIMIT 1", (person,)
            ).fetchone()
        ):
            return "person"
        if not self.conn.execute(
            "SELECT 1 FROM memories WHERE place = ? LIMIT 1", (place,)
        ).fetchone():
            return "place"
        return None


def _ready(row: sqlite3.Row, now: datetime) -> bool:
    """Whether a memory can come back now: not from the last RECALL_MIN_AGE, and not
    recalled within RECALL_COOLDOWN."""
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
    """How low a kept memory can fade: FIRST_FLOOR for the first of a person or a
    place, KEPT_FLOOR for the rest."""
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
