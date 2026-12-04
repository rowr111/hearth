"""What the resident is in the middle of: open threads.

A thread lasts across days until it is done or given up: a project (something it is
making or mending, perhaps in one of its crafts), a question it wonders about, or a
promise, to someone or to itself. Notes to self are only for the next day; anything
meant to last belongs in a thread.

Threads are opened, moved on and closed in nightly reflection, by number, and plain
code checks each change. Opening, moving on and finishing a thread need evidence, a
quote from that day (as its own lines do, see character); giving up is a decision and
needs none. At most MAX_OPEN are open at once, no two of a kind about much the same
thing and no more than two about any one idea (see fixation), and one left untouched
for DRIFTS_AFTER drifts closed. Nothing is deleted.
"""

import sqlite3
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from hearth.remembering.fixation import LINE_CEILING, THREAD_CEILING, over_ceiling
from hearth.resident.evidence import borne_out_by
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none, transaction
from hearth.words import one_line

type Kind = Literal["project", "question", "promise"]
KINDS: tuple[Kind, ...] = ("project", "question", "promise")

# What reflection can say of a thread: still open (opened, or moved on), done, or
# given up.
type Outcome = Literal["open", "done", "given up"]
OUTCOMES: tuple[Outcome, ...] = ("open", "done", "given up")
# How a thread ended: done or given up, as reflection says, or drifted, left too
# long without moving on.
type Ending = Literal["done", "given up", "drifted"]

MAX_OPEN = 5
MAX_THREAD_CHARS = 160
DRIFTS_AFTER = timedelta(days=14)


@dataclass(frozen=True, slots=True)
class Thread:
    """A thread. `id` and `person` are internal and never shown. `closed_at` and
    `outcome` ("done", "given up" or "drifted") say how it ended, once it has."""

    id: int
    kind: Kind
    person: str | None
    craft: str | None
    text: str
    evidence: str
    opened_at: datetime
    moved_at: datetime
    nights: int
    closed_at: datetime | None = None
    outcome: Ending | None = None


@dataclass(frozen=True, slots=True)
class ProposedThread:
    """A thread from reflection. `thread_id` is the open thread it moves on or
    closes, or None for a new one, which is then a `kind` of thread (a promise to
    `person`, if anyone; a project in `craft`, if any)."""

    text: str
    evidence: str
    outcome: Outcome = "open"
    thread_id: int | None = None
    kind: Kind = "project"
    person: str | None = None
    craft: str | None = None


@dataclass(frozen=True, slots=True)
class ThreadChanges:
    """What a night's reflection changed: each thread as it now is, with the
    evidence that moved it."""

    opened: tuple[Thread, ...] = ()
    done: tuple[Thread, ...] = ()
    given_up: tuple[Thread, ...] = ()
    moved: tuple[Thread, ...] = ()


def describe(thread: Thread, people: Mapping[str, str]) -> str:
    """A thread as the resident is shown it: its words, and what kind it is.
    `people` names the people it knows by their internal keys."""
    if thread.kind == "project":
        kind = f"a {thread.craft} project" if thread.craft else "a project"
    elif thread.kind == "question":
        kind = "a question"
    elif thread.person is None:
        kind = "a promise to yourself"
    else:
        kind = f"a promise to {people.get(thread.person, 'someone')}"
    return f"{thread.text} ({kind})"


class Threads:
    def __init__(self, conn: sqlite3.Connection, names: Collection[str] = ()) -> None:
        """`names` (the resident's own, the Keeper's) never count toward the
        fixation ceiling."""
        self.conn = conn
        self.names = names

    def open_threads(self) -> list[Thread]:
        """The threads open now, oldest first."""
        return self._select("closed_at IS NULL ORDER BY opened_at, id")

    def closed(self, limit: int) -> list[Thread]:
        """The threads closed most recently, newest first."""
        return self._select(
            "closed_at IS NOT NULL ORDER BY closed_at DESC, id DESC LIMIT ?", (limit,)
        )

    def _select(self, where: str, values: Sequence[object] = ()) -> list[Thread]:
        rows = self.conn.execute(
            f"""
            SELECT id, kind, person, craft, text, evidence, opened_at, moved_at, nights,
                closed_at, outcome
            FROM threads WHERE {where}
            """,
            values,
        ).fetchall()
        return [
            Thread(
                id=row["id"],
                kind=row["kind"],
                person=row["person"],
                craft=row["craft"],
                text=row["text"],
                evidence=row["evidence"],
                opened_at=parse_db_time(row["opened_at"]),
                moved_at=parse_db_time(row["moved_at"]),
                nights=row["nights"],
                closed_at=parse_db_time_or_none(row["closed_at"]),
                outcome=row["outcome"],
            )
            for row in rows
        ]

    def drift_promises_to(self, person: str, at: datetime) -> list[Thread]:
        """Let every open promise to a person drift, at `at`: someone whose invite was
        revoked, and whose letters were taken down. Returns the promises."""
        promises = self.promises_to(person)
        with transaction(self.conn):
            for promise in promises:
                self._close(promise.id, "drifted", at)
        return promises

    def promises_to(self, person: str) -> list[Thread]:
        """The open promises to one person, and only to them."""
        return [
            thread
            for thread in self.open_threads()
            if thread.kind == "promise" and thread.person == person
        ]

    def revise(
        self, proposed: Sequence[ProposedThread], day_texts: Sequence[str], at: datetime
    ) -> ThreadChanges:
        """Apply a night's reflection: first close, and move on, the open threads it
        gave by number, then open the new ones while there is room. `day_texts` is
        what it was shown of its day, which evidence must quote."""
        held = {thread.id: thread for thread in self.open_threads()}
        current = {thread.id: (thread.kind, thread.text) for thread in held.values()}
        done, given_up, opened = [], [], []
        moved: list[Thread] = []
        seen: set[int] = set()
        with transaction(self.conn):
            for item in proposed:
                thread = held.get(item.thread_id) if item.thread_id else None
                # A thread changes at most once a night, so a later proposal for one
                # counts only if no earlier one was taken in.
                if thread is None or thread.id in seen:
                    continue
                text = self._words(item.text) or thread.text
                if item.outcome == "given up":
                    seen.add(thread.id)
                    self._close(thread.id, "given up", at)
                    given_up.append(thread)
                    del current[thread.id]
                    continue
                evidence = one_line(item.evidence)
                if not borne_out_by(evidence, day_texts):
                    continue
                seen.add(thread.id)
                others = [kept for i, kept in current.items() if i != thread.id]
                if text != thread.text and self._crowded(text, thread.kind, others):
                    text = thread.text
                self._move_on(thread.id, text, evidence, at)
                if item.outcome == "done":
                    self._close(thread.id, "done", at)
                    done.append(replace(thread, text=text, evidence=evidence))
                    del current[thread.id]
                else:
                    moved.append(replace(thread, text=text, evidence=evidence))
                    current[thread.id] = (thread.kind, text)
            for item in proposed:
                if item.thread_id is not None or item.outcome != "open":
                    continue
                text = self._words(item.text)
                evidence = one_line(item.evidence)
                if (
                    text
                    and len(current) < MAX_OPEN
                    and borne_out_by(evidence, day_texts)
                    and not self._crowded(text, item.kind, list(current.values()))
                ):
                    thread = self._open(item, text, evidence, at)
                    opened.append(thread)
                    current[thread.id] = (thread.kind, text)
        return ThreadChanges(
            opened=tuple(opened),
            done=tuple(done),
            given_up=tuple(given_up),
            moved=tuple(moved),
        )

    def link(self, thread_id: int, memory_ids: Sequence[int]) -> None:
        """Link memories to a thread they belong to."""
        with transaction(self.conn):
            self.conn.executemany(
                "INSERT OR IGNORE INTO thread_memories (thread, memory) VALUES (?, ?)",
                [(thread_id, memory_id) for memory_id in memory_ids],
            )

    def memories_of(self, thread_id: int) -> list[int]:
        """The memories linked to a thread, the earliest linked first."""
        rows = self.conn.execute(
            "SELECT memory FROM thread_memories WHERE thread = ? ORDER BY rowid",
            (thread_id,),
        ).fetchall()
        return [row["memory"] for row in rows]

    def drift(self, at: datetime) -> list[Thread]:
        """Close every open thread untouched for DRIFTS_AFTER."""
        drifted = [t for t in self.open_threads() if at - t.moved_at > DRIFTS_AFTER]
        with transaction(self.conn):
            for thread in drifted:
                self._close(thread.id, "drifted", at)
        return drifted

    def _words(self, text: str) -> str:
        words = one_line(text)
        return words if len(words) <= MAX_THREAD_CHARS else ""

    def _crowded(
        self, text: str, kind: Kind, others: Sequence[tuple[Kind, str]]
    ) -> bool:
        """Whether `text` would go over the fixation ceiling: the tight one among
        open threads of the same kind, the looser one among all of them."""
        same_kind = [other for other_kind, other in others if other_kind == kind]
        everything = [other for _, other in others]
        return (
            over_ceiling(text, same_kind, LINE_CEILING, self.names) is not None
            or over_ceiling(text, everything, THREAD_CEILING, self.names) is not None
        )

    def _open(
        self, item: ProposedThread, text: str, evidence: str, at: datetime
    ) -> Thread:
        person = item.person if item.kind == "promise" else None
        craft = item.craft if item.kind == "project" else None
        [(thread_id,)] = self.conn.execute(
            """
            INSERT INTO threads
                (kind, person, craft, text, evidence, opened_at, moved_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            (item.kind, person, craft, text, evidence, db_time(at), db_time(at)),
        ).fetchall()
        return Thread(thread_id, item.kind, person, craft, text, evidence, at, at, 1)

    def _move_on(self, thread_id: int, text: str, evidence: str, at: datetime) -> None:
        self.conn.execute(
            """
            UPDATE threads
            SET text = ?, evidence = ?, moved_at = ?, nights = nights + 1
            WHERE id = ?
            """,
            (text, evidence, db_time(at), thread_id),
        )

    def _close(self, thread_id: int, outcome: Ending, at: datetime) -> None:
        self.conn.execute(
            "UPDATE threads SET closed_at = ?, outcome = ? WHERE id = ?",
            (db_time(at), outcome, thread_id),
        )
