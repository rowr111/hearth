"""Letters: notes people leave for the resident, and its replies.

A person is an internal key ('keeper' or a person's id), never shown. A note may
hold no link, as anything said in hearth can be read by everyone. A friend's note is
checked before the resident can read it, and discarded if it fails. Letters go in
conversations, each between the resident and one person; a note answering a pin
always begins one, so each person who answers has their own.
"""

import random
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hearth.mail.people import KEEPER
from hearth.storage import (
    db_time,
    exists,
    how_many,
    parse_db_time,
    parse_db_time_or_none,
    random_offset,
    times_by_key,
    transaction,
)
from hearth.words import has_link

MAX_LETTER_CHARS = 2000

type Direction = Literal["to resident", "from resident"]
# The owner's notes pass at once; a friend's waits, then passes or is discarded.
type Screening = Literal["waiting", "passed", "discarded"]
# In SQL: the notes everyone may see, and those only their writer sees.
CLEARED_SQL = "screening = 'passed'"
WRITER_ONLY_SQL = "screening IN ('waiting', 'discarded')"
# The notes waiting for the resident, every one it has read, and those not answered.
_UNREAD = f"direction = 'to resident' AND read_at IS NULL AND {CLEARED_SQL}"
_READ = "direction = 'to resident' AND read_at IS NOT NULL"
_UNANSWERED = f"{_READ} AND answered_at IS NULL"


class LetterError(ValueError):
    """A letter that cannot be kept; `reason`, for one a sender could meet, lets
    the page say why in its language, and the message is for the log."""

    def __init__(self, message: str, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Letter:
    """A letter. `screening` is None for the resident's own; `answered_by` is the
    reply that answered a note (none, let rest); `conversation` its first letter."""

    id: int
    at: datetime
    person: str
    direction: Direction
    text: str
    in_reply_to: int | None
    read_at: datetime | None
    answered_at: datetime | None
    about_wish: int | None = None
    screening: Screening | None = None
    answered_by: int | None = None
    conversation: int | None = None


@dataclass(frozen=True, slots=True)
class Tally:
    """How many notes a person has written to the resident, first and latest."""

    notes: int
    first_at: datetime
    latest_at: datetime


def clean_letter_text(text: str) -> str:
    """The text without control characters, or LetterError if empty or too long;
    every kind of space stays, as Japanese's full-width one is not printable."""
    kept = "".join(
        ch
        for ch in text
        if ch in "\n\t" or ch.isprintable() or unicodedata.category(ch) == "Zs"
    ).strip()
    if not kept:
        raise LetterError("A letter needs some words in it.", reason="empty")
    if len(kept) > MAX_LETTER_CHARS:
        raise LetterError(
            f"A letter can be at most {MAX_LETTER_CHARS} characters.",
            reason="too_long",
        )
    return kept


def _one_conversation(answering: list[Letter]) -> int | None:
    """The one conversation `answering` is in; LetterError otherwise."""
    if not answering:
        raise LetterError("A reply needs a letter to answer.")
    conversations = {letter.conversation for letter in answering}
    if len(conversations) != 1:
        raise LetterError("A reply answers the letters of one conversation at a time.")
    return conversations.pop()


def _seen(own: str | None) -> tuple[str, tuple]:
    """In SQL: the letters everyone may see, and `own`'s notes only they see."""
    if own is None:
        return f"(screening IS NULL OR {CLEARED_SQL})", ()
    return (
        f"(screening IS NULL OR {CLEARED_SQL} OR (person = ? AND {WRITER_ONLY_SQL}))",
        (own,),
    )


def _among(
    own: str | None, person: str | None, besides: str | None
) -> tuple[str, tuple]:
    """In SQL: the letters `own` sees, only `person`'s and not `besides`'s."""
    where, params = _seen(own)
    if person is not None:
        where += " AND person = ?"
        params = (*params, person)
    if besides is not None:
        where += " AND person != ?"
        params = (*params, besides)
    return where, params


class Letters:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def leave(
        self,
        person: str,
        at: datetime,
        text: str,
        about_wish: int | None = None,
        conversation: int | None = None,
    ) -> Letter:
        """Leave a note from `person`, in their `conversation` or beginning one (about
        the pin `about_wish`). Raises LetterError if it cannot be kept."""
        cleaned = clean_letter_text(text)
        if has_link(cleaned):
            raise LetterError("A note cannot include a link.", reason="link")
        if conversation is not None and about_wish is not None:
            raise LetterError("A note in a conversation cannot answer a pin.")
        screening = "passed" if person == KEEPER else "waiting"
        with transaction(self.conn):
            answering = None
            if conversation is not None:
                answering = self._latest_in(conversation, person)
            cursor = self.conn.execute(
                """
                INSERT INTO letters
                    (at, person, direction, text, in_reply_to, about_wish, screening,
                    screened_at, conversation)
                VALUES (?, ?, 'to resident', ?, ?, ?, ?, ?, ?)
                """,
                (
                    db_time(at),
                    person,
                    cleaned,
                    answering,
                    about_wish,
                    screening,
                    db_time(at),
                    conversation,
                ),
            )
            if conversation is None:
                self.conn.execute(
                    "UPDATE letters SET conversation = id WHERE id = ?",
                    (cursor.lastrowid,),
                )
        return self._get(cursor.lastrowid)

    def _latest_in(self, conversation: int, person: str) -> int | None:
        """The latest letter the resident may read in `person`'s `conversation`, if
        any; LetterError if it is not theirs."""
        rows = self.conn.execute(
            "SELECT person, id, screening FROM letters "
            "WHERE conversation = ? AND hidden_at IS NULL ORDER BY at, id",
            (conversation,),
        ).fetchall()
        if not rows or any(row["person"] != person for row in rows):
            raise LetterError(
                "The conversation is not the writer's own.", reason="not_yours"
            )
        cleared = [row["id"] for row in rows if row["screening"] in (None, "passed")]
        return cleared[-1] if cleared else None

    def unread(self) -> list[Letter]:
        """The notes that passed and wait for the resident, oldest first."""
        return self._select(f"{_UNREAD} ORDER BY at, id")

    def any_unread(self) -> bool:
        return self._any(_UNREAD)

    def how_many_unread(self) -> int:
        return how_many(self.conn, "letters", f"hidden_at IS NULL AND {_UNREAD}")

    def waiting_to_screen(self) -> list[Letter]:
        """The notes waiting to be checked, oldest first."""
        return self._select("screening = 'waiting' ORDER BY at, id")

    def screened(self, letter: Letter, passes: bool, at: datetime) -> None:
        """Pass or discard a waiting note, wiping a discarded one's text."""
        screening: Screening = "passed" if passes else "discarded"
        with transaction(self.conn):
            self.conn.execute(
                """
                UPDATE letters SET screening = ?, screened_at = ?,
                    text = iif(? = 'discarded', '', text)
                WHERE id = ? AND screening = 'waiting'
                """,
                (screening, db_time(at), screening, letter.id),
            )

    def mark_read(self, letters: list[Letter], at: datetime) -> None:
        """Mark letters read at `at`; one read already keeps when it was first read."""
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE letters SET read_at = ? WHERE id = ? AND read_at IS NULL",
                [(db_time(at), letter.id) for letter in letters],
            )

    def unanswered(self) -> list[Letter]:
        """Letters the resident has read but not yet answered, oldest first."""
        return self._select(f"{_UNANSWERED} ORDER BY at, id")

    def any_unanswered(self) -> bool:
        return self._any(_UNANSWERED)

    def one_read_note(self, rng: random.Random) -> Letter | None:
        """A note the resident has read, at random, if there is any."""
        at = random_offset(self.conn, rng, "letters", f"hidden_at IS NULL AND {_READ}")
        if at is None:
            return None
        [note] = self._select(f"{_READ} ORDER BY at, id LIMIT 1 OFFSET ?", (at,))
        return note

    def any_read_notes(self) -> bool:
        return self._any(_READ)

    def notes_since(self, person: str, since: datetime) -> list[datetime]:
        """When `person` left each note from `since` on, hidden or discarded too."""
        rows = self.conn.execute(
            "SELECT at FROM letters "
            "WHERE direction = 'to resident' AND person = ? AND at >= ? "
            "ORDER BY at, id",
            (person, db_time(since)),
        )
        return [parse_db_time(row["at"]) for row in rows]

    def read_note_times(self, person: str | None = None) -> dict[str, list[datetime]]:
        """Each person's read notes' times, oldest first; only `person`'s, if given."""
        # Named only when given, so one person's are found by their index.
        only, params = "", ()
        if person is not None:
            only, params = "AND person = ? ", (person,)
        rows = self.conn.execute(
            f"SELECT person AS key, at FROM letters WHERE hidden_at IS NULL "
            f"AND {_READ} {only}ORDER BY at, id",
            params,
        )
        return times_by_key(rows)

    def read_from(self, person: str) -> list[Letter]:
        """The notes from a person the resident has read, oldest first."""
        return self._select(f"{_READ} AND person = ? ORDER BY at, id", (person,))

    def reply(self, answering: list[Letter], at: datetime, text: str) -> Letter:
        """The resident's reply to a conversation's letters, marking them answered."""
        conversation = _one_conversation(answering)
        cleaned = clean_letter_text(text)
        with transaction(self.conn):
            cursor = self.conn.execute(
                """
                INSERT INTO letters
                    (at, person, direction, text, in_reply_to, conversation)
                VALUES (?, ?, 'from resident', ?, ?, ?)
                """,
                (
                    db_time(at),
                    answering[0].person,
                    cleaned,
                    answering[-1].id,
                    conversation,
                ),
            )
            self._answer(answering, at, cursor.lastrowid)
        return self._get(cursor.lastrowid)

    def rest(self, answering: list[Letter], at: datetime) -> None:
        """Let a conversation rest: its letters answered, with no reply."""
        _one_conversation(answering)
        with transaction(self.conn):
            self._answer(answering, at, None)

    def _answer(self, answering: list[Letter], at: datetime, by: int | None) -> None:
        """Mark letters answered by the reply `by`, or none; one answered stays so."""
        self.conn.executemany(
            """
            UPDATE letters SET answered_at = ?, answered_by = ?
            WHERE id = ? AND answered_at IS NULL
            """,
            [(db_time(at), by, letter.id) for letter in answering],
        )

    def get(self, letter_id: int) -> Letter | None:
        """The letter `letter_id`, unless there is none or it is hidden."""
        found = self._select("id = ?", (letter_id,))
        return found[0] if found else None

    def hide(self, letter_id: int, at: datetime) -> list[int]:
        """Take a letter down for good, and a note's reply with it, even one that
        answered others too: the ids taken down."""
        letter = self.get(letter_id)
        if letter is None:
            return []
        ids = [letter.id]
        if letter.answered_by is not None:
            ids.append(letter.answered_by)
        self._hide(ids, at)
        return ids

    def hide_from(self, person: str, at: datetime) -> list[int]:
        """Take down every letter to and from `person`, for good: their ids."""
        rows = self.conn.execute(
            "SELECT id FROM letters WHERE person = ? AND hidden_at IS NULL", (person,)
        ).fetchall()
        ids = [row["id"] for row in rows]
        self._hide(ids, at)
        return ids

    def written_between(self, start: datetime, end: datetime) -> list[Letter]:
        """The resident's own letters from `start` until `end`, oldest first."""
        return self._select(
            "direction = 'from resident' AND at >= ? AND at < ? ORDER BY at, id",
            (db_time(start), db_time(end)),
        )

    def answered_pins(self) -> set[int]:
        """The ids of the pins answered by a note that passed, read yet or not."""
        rows = self.conn.execute(
            "SELECT DISTINCT about_wish FROM letters "
            "WHERE direction = 'to resident' AND about_wish IS NOT NULL "
            f"AND hidden_at IS NULL AND {CLEARED_SQL}"
        ).fetchall()
        return {row["about_wish"] for row in rows}

    def pin_conversations(self, person: str) -> dict[int, int]:
        """The conversation each pin `person` answered began, by the pin's id; a
        discarded answer does not count, so they may answer again."""
        rows = self.conn.execute(
            "SELECT about_wish, conversation FROM letters "
            "WHERE direction = 'to resident' AND person = ? AND about_wish IS NOT NULL "
            "AND hidden_at IS NULL AND screening != 'discarded'",
            (person,),
        ).fetchall()
        return {row["about_wish"]: row["conversation"] for row in rows}

    def pin_answers(self) -> dict[int, int]:
        """How many people's answers to each pin it has read, by pin."""
        rows = self.conn.execute(
            "SELECT about_wish, COUNT(DISTINCT person) AS people FROM letters "
            "WHERE direction = 'to resident' AND about_wish IS NOT NULL "
            "AND read_at IS NOT NULL AND hidden_at IS NULL GROUP BY about_wish"
        ).fetchall()
        return {row["about_wish"]: row["people"] for row in rows}

    def tallies(self, read: bool = False) -> dict[str, Tally]:
        """Each person's notes, but those discarded or hidden; only those read if
        `read`."""
        where = (
            "direction = 'to resident' AND screening != 'discarded' "
            "AND hidden_at IS NULL"
        )
        if read:
            where += " AND read_at IS NOT NULL"
        rows = self.conn.execute(
            "SELECT person, COUNT(*) AS notes, MIN(at) AS first_at, "
            f"MAX(at) AS latest_at FROM letters WHERE {where} GROUP BY person"
        ).fetchall()
        return {
            row["person"]: Tally(
                notes=row["notes"],
                first_at=parse_db_time(row["first_at"]),
                latest_at=parse_db_time(row["latest_at"]),
            )
            for row in rows
        }

    def latest_known(self, most: int) -> dict[str, list[Letter]]:
        """Each person's latest `most` letters it knows (its own and those read)."""
        found: dict[str, list[Letter]] = {}
        for letter in self._select(
            "id IN (SELECT id FROM ("
            " SELECT id, ROW_NUMBER() OVER ("
            "  PARTITION BY person ORDER BY at DESC, id DESC) AS nth"
            " FROM letters WHERE hidden_at IS NULL"
            " AND (direction = 'from resident' OR read_at IS NOT NULL))"
            " WHERE nth <= ?) ORDER BY person, at, id",
            (most,),
        ):
            found.setdefault(letter.person, []).append(letter)
        return found

    def latest(self, limit: int = 20, own: str | None = None) -> list[Letter]:
        """The latest letters, oldest first, as `own`, or anyone, sees them."""
        where, params = _seen(own)
        rows = self._select(
            f"{where} ORDER BY at DESC, id DESC LIMIT ?", (*params, limit)
        )
        return list(reversed(rows))

    def conversation(self, conversation: int) -> list[Letter]:
        """The letters in a conversation it may read, oldest first."""
        return self._select(
            f"conversation = ? AND (screening IS NULL OR {CLEARED_SQL}) "
            "ORDER BY at, id",
            (conversation,),
        )

    def conversations(
        self,
        limit: int,
        person: str | None = None,
        besides: str | None = None,
        own: str | None = None,
    ) -> list[list[Letter]]:
        """The latest `limit` conversations, newest first, each oldest first, as
        `own` sees them, only `person`'s and not `besides`'s, if given."""
        where, params = _among(own, person, besides)
        newest = self._newest(where, params, limit)
        return self._letters_of([conversation for conversation, _ in newest], own)

    def earlier_conversations(
        self,
        after: int,
        person: str | None = None,
        besides: str | None = None,
        own: str | None = None,
    ) -> list[tuple[int, datetime]]:
        """The conversations past the latest `after`, newest first: each first
        letter's id, with when its latest letter was written."""
        where, params = _among(own, person, besides)
        return self._newest(where, params, -1, after)

    def these_conversations(
        self, chosen: list[int], own: str | None = None
    ) -> list[list[Letter]]:
        """The conversations `chosen`, in that order, as `own` sees them."""
        return self._letters_of(chosen, own)

    def _newest(
        self, where: str, params: tuple, limit: int, skip: int = 0
    ) -> list[tuple[int, datetime]]:
        """The conversations of the letters `where` says, newest first, `limit` at
        most (-1, all) past `skip`, each with when its latest was written."""
        rows = self.conn.execute(
            "SELECT conversation, MAX(at) AS latest FROM letters "
            f"WHERE hidden_at IS NULL AND {where} GROUP BY conversation "
            "ORDER BY MAX(at) DESC, MAX(id) DESC LIMIT ? OFFSET ?",
            (*params, limit, skip),
        ).fetchall()
        return [(row["conversation"], parse_db_time(row["latest"])) for row in rows]

    def _letters_of(self, chosen: list[int], own: str | None) -> list[list[Letter]]:
        """The letters of the conversations `chosen`, as `own` sees them."""
        if not chosen:
            return []
        where, params = _seen(own)
        marks = ", ".join("?" for _ in chosen)
        found: dict[int, list[Letter]] = {conversation: [] for conversation in chosen}
        for letter in self._select(
            f"{where} AND conversation IN ({marks}) ORDER BY at, id",
            (*params, *chosen),
        ):
            found[letter.conversation].append(letter)
        return [found[conversation] for conversation in chosen]

    def _hide(self, ids: list[int], at: datetime) -> None:
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE letters SET hidden_at = ? WHERE id = ? AND hidden_at IS NULL",
                [(db_time(at), letter_id) for letter_id in ids],
            )

    def _get(self, letter_id: int | None) -> Letter:
        [letter] = self._select("id = ?", (letter_id,))
        return letter

    def _any(self, where: str) -> bool:
        """Whether any letter is as `where` says, never a hidden one."""
        return exists(self.conn, "letters", f"hidden_at IS NULL AND {where}")

    def _select(self, where: str, params: tuple = ()) -> list[Letter]:
        """The letters `where` says, never hidden ones; `where` may end in ORDER BY,
        so any OR in it goes in brackets."""
        rows = self.conn.execute(
            "SELECT id, at, person, direction, text, in_reply_to, read_at, answered_at, "
            "about_wish, screening, answered_by, conversation FROM letters "
            f"WHERE hidden_at IS NULL AND {where}",
            params,
        ).fetchall()
        return [
            Letter(
                id=row["id"],
                at=parse_db_time(row["at"]),
                person=row["person"],
                direction=row["direction"],
                text=row["text"],
                in_reply_to=row["in_reply_to"],
                read_at=parse_db_time_or_none(row["read_at"]),
                answered_at=parse_db_time_or_none(row["answered_at"]),
                about_wish=row["about_wish"],
                screening=row["screening"],
                answered_by=row["answered_by"],
                conversation=row["conversation"],
            )
            for row in rows
        ]
