"""Looking things up at the old terminal: what to look up next, and what was found.

The resident looks one thing up at a time, and plain code picks what, as it does
finds: first the question it has wondered about longest; then the interest it looked
up longest ago, or never. A question or an interest looked up within
LOOK_AGAIN_AFTER waits. One it thought better of looking up, as not suiting an
all-ages town, waits the same. Nothing it looks up comes from a note: notes cannot
hold links (see letters).

Every time it sits at the terminal is kept, even when the terminal would not wake
(the allowance was spent, or the web could not be reached), and counts: at most
MAX_PER_DAY sittings in a town day, and none within BREATHER of the last, so it never
spends its days there. What it found is kept with where it read it, and what it found
before about a topic goes with it the next time, so it does not read the same thing
twice.
"""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit

from hearth.resident.interests import Interests
from hearth.resident.threads import Threads
from hearth.storage import db_time, parse_db_time, transaction
from hearth.town.clock import reflection_day, reflection_span

type Kind = Literal["question", "interest"]
# How a sitting went: it found something, thought better of it, or the terminal would
# not wake and only hummed.
type Outcome = Literal["found", "declined", "hummed"]

MAX_PER_DAY = 6
BREATHER = timedelta(hours=2)
LOOK_AGAIN_AFTER = timedelta(days=3)
# How many of its earlier finds about a topic go with it the next time.
EARLIER_FINDS = 3


@dataclass(frozen=True, slots=True)
class Topic:
    """Something to look up. `key` is internal and never shown: the question's
    thread id or the interest's id, as text. `text` is the question, or the
    interest's name."""

    kind: Kind
    key: str
    text: str

    @property
    def thread_id(self) -> int | None:
        """The question's thread, for a question."""
        return int(self.key) if self.kind == "question" else None


@dataclass(frozen=True, slots=True)
class Source:
    """A page it read, or that came up when it searched."""

    title: str
    url: str


@dataclass(frozen=True, slots=True)
class Lookup:
    """One sitting at the terminal. `text` is what it found, or None if it found
    nothing (see `outcome`). `key` is internal and never shown."""

    at: datetime
    kind: Kind
    key: str
    topic: str
    outcome: Outcome
    text: str | None
    sources: tuple[Source, ...]
    searches: int
    pages: int


def what_to_look_up(topic: Topic) -> str:
    """The topic as something to do there: 'look up "why does moss grow?"', 'look
    up moths'."""
    match topic.kind:
        case "question":
            return f'look up "{topic.text}"'
        case _:
            return f"look up {topic.text}"


def what_was_looked_up(topic: Topic) -> str:
    """The same, done: 'looked up "why does moss grow?"', 'looked up moths'."""
    match topic.kind:
        case "question":
            return f'looked up "{topic.text}"'
        case _:
            return f"looked up {topic.text}"


def sites(sources: Sequence[Source], limit: int = 2) -> list[str]:
    """The sites the sources are on, in a word each ("en.wikipedia.org"), each
    once, at most `limit` of them."""
    names = []
    for source in sources:
        host = urlsplit(source.url).hostname or ""
        host = host.removeprefix("www.")
        if host and host not in names:
            names.append(host)
    return names[:limit]


class Lookups:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def record(
        self,
        at: datetime,
        topic: Topic,
        outcome: Outcome,
        text: str | None = None,
        sources: Sequence[Source] = (),
        searches: int = 0,
        pages: int = 0,
    ) -> None:
        """Keep a sitting at the terminal: how it went, what it found, if anything
        (`text`, given just when it was found), and where."""
        with transaction(self.conn):
            self.conn.execute(
                """
                INSERT INTO lookups
                    (at, kind, key, topic, outcome, text, sources, searches, pages)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    db_time(at),
                    topic.kind,
                    topic.key,
                    topic.text,
                    outcome,
                    text,
                    json.dumps([{"title": s.title, "url": s.url} for s in sources]),
                    searches,
                    pages,
                ),
            )

    def due(self, at: datetime) -> bool:
        """Whether it may sit at the terminal at `at`: fewer than MAX_PER_DAY times
        this town day, and not within BREATHER of the last time."""
        start, end = reflection_span(reflection_day(at))
        [(today, latest)] = self.conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM lookups WHERE at >= ? AND at < ?),
                (SELECT MAX(at) FROM lookups)
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        if today >= MAX_PER_DAY:
            return False
        return latest is None or at - parse_db_time(latest) >= BREATHER

    def next_topic(
        self,
        at: datetime,
        threads: Threads | None,
        interests: Interests | None,
    ) -> Topic | None:
        """What it would look up at `at`, if anything is waiting to be looked up,
        whether or not it may sit at the terminal now (see due)."""
        looked = self._last_looked()
        if threads is not None:
            questions = sorted(
                (t for t in threads.open_threads() if t.kind == "question"),
                key=lambda thread: thread.opened_at,
            )
            for thread in questions:
                if _waited(looked.get(("question", str(thread.id))), at):
                    return Topic("question", str(thread.id), thread.text)
        if interests is not None:
            waiting = []
            for interest in interests.active(reflection_day(at)):
                last = looked.get(("interest", str(interest.id)))
                if _waited(last, at):
                    # Never looked up first, then the one looked up longest ago.
                    order = (last is not None, last or interest.formed_at)
                    waiting.append((order, interest))
            if waiting:
                _, first = min(waiting, key=lambda pair: pair[0])
                return Topic("interest", str(first.id), first.name)
        return None

    def found_before(self, topic: Topic) -> list[str]:
        """What it found about a topic before, the latest EARLIER_FINDS, oldest
        first."""
        rows = self.conn.execute(
            """
            SELECT text FROM lookups
            WHERE kind = ? AND key = ? AND outcome = 'found'
            ORDER BY at DESC, id DESC LIMIT ?
            """,
            (topic.kind, topic.key, EARLIER_FINDS),
        ).fetchall()
        return [row["text"] for row in reversed(rows)]

    def on(self, day: date) -> list[Lookup]:
        """Every sitting at the terminal on one of the town's days, oldest first."""
        start, end = reflection_span(day)
        rows = self.conn.execute(
            """
            SELECT at, kind, key, topic, outcome, text, sources, searches, pages
            FROM lookups WHERE at >= ? AND at < ? ORDER BY at, id
            """,
            (db_time(start), db_time(end)),
        ).fetchall()
        return [_lookup(row) for row in rows]

    def recent(self, limit: int) -> list[Lookup]:
        """The latest `limit` sittings at the terminal, newest first."""
        rows = self.conn.execute(
            """
            SELECT at, kind, key, topic, outcome, text, sources, searches, pages
            FROM lookups ORDER BY at DESC, id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_lookup(row) for row in rows]

    def _last_looked(self) -> dict[tuple[str, str], datetime]:
        """When each topic was last looked up, or thought better of, leaving out the
        times the terminal only hummed."""
        rows = self.conn.execute(
            """
            SELECT kind, key, MAX(at) AS at FROM lookups
            WHERE outcome != 'hummed' GROUP BY kind, key
            """
        ).fetchall()
        return {(row["kind"], row["key"]): parse_db_time(row["at"]) for row in rows}


def _waited(last: datetime | None, at: datetime) -> bool:
    """Whether a topic last looked up at `last` may be looked up again at `at`."""
    return last is None or at - last >= LOOK_AGAIN_AFTER


def _lookup(row: sqlite3.Row) -> Lookup:
    """A sitting at the terminal, from its row."""
    return Lookup(
        at=parse_db_time(row["at"]),
        kind=row["kind"],
        key=row["key"],
        topic=row["topic"],
        outcome=row["outcome"],
        text=row["text"],
        sources=tuple(
            Source(title=s["title"], url=s["url"]) for s in json.loads(row["sources"])
        ),
        searches=row["searches"],
        pages=row["pages"],
    )
