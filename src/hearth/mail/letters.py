"""Letters: notes people leave for the resident, and its replies.

A person is an internal key, such as 'keeper' for the owner, and is never shown. Every
letter is checked before it is kept: it must have some text, is kept to a sensible
length, and loses control characters, so whatever arrives is safe to store and show.
"""

import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hearth.storage import db_time, parse_db_time, parse_db_time_or_none

KEEPER = "keeper"
MAX_LETTER_CHARS = 2000

type Direction = Literal["to resident", "from resident"]


class LetterError(ValueError):
    """A letter cannot be kept as it is. `reason`, where it is one a person sending
    a note could meet ("empty", "too_long", "unpinned"), lets the note page say
    why in its own language; the message is for the log."""

    def __init__(self, message: str, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


def name_of(person: str, keeper: str) -> str:
    """How a person is named to the resident: the Keeper by their name (`keeper`),
    anyone else as "someone"."""
    return keeper if person == KEEPER else "someone"


@dataclass(frozen=True, slots=True)
class Letter:
    id: int
    at: datetime
    person: str
    direction: Direction
    text: str
    in_reply_to: int | None
    read_at: datetime | None
    answered_at: datetime | None
    about_wish: int | None = None


def clean_letter_text(text: str) -> str:
    """The letter's text with control characters removed, or LetterError if it is
    empty or too long. Every kind of space is kept as it was typed, such as the
    full-width space in Japanese, though Python counts only the plain one as
    printable."""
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


class Letters:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def leave(
        self, person: str, at: datetime, text: str, about_wish: int | None = None
    ) -> Letter:
        """Leave a letter for the resident from `person`, answering a pin on the
        noticeboard if `about_wish` names one."""
        cleaned = clean_letter_text(text)
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO letters (at, person, direction, text, about_wish)
                VALUES (?, ?, 'to resident', ?, ?)
                """,
                (db_time(at), person, cleaned, about_wish),
            )
        return self._get(cursor.lastrowid)

    def unread(self) -> list[Letter]:
        """Letters waiting for the resident, oldest first."""
        return self._select(
            "direction = 'to resident' AND read_at IS NULL ORDER BY at, id"
        )

    def mark_read(self, letters: list[Letter], at: datetime) -> None:
        """Mark letters read at `at`; one read already keeps when it was first read."""
        with self.conn:
            self.conn.executemany(
                "UPDATE letters SET read_at = ? WHERE id = ? AND read_at IS NULL",
                [(db_time(at), letter.id) for letter in letters],
            )

    def unanswered(self) -> list[Letter]:
        """Letters the resident has read but not yet answered, oldest first."""
        return self._select(
            "direction = 'to resident' AND read_at IS NOT NULL AND answered_at IS NULL "
            "ORDER BY at, id"
        )

    def read_from(self, person: str) -> list[Letter]:
        """The letters from a person that the resident has read, oldest first, so it
        can reread them."""
        return self._select(
            "direction = 'to resident' AND person = ? AND read_at IS NOT NULL "
            "ORDER BY at, id",
            (person,),
        )

    def reply(self, answering: list[Letter], at: datetime, text: str) -> Letter:
        """The resident's reply to one person's letters, marking them all answered."""
        if not answering:
            raise LetterError("A reply needs a letter to answer.")
        people = {letter.person for letter in answering}
        if len(people) != 1:
            raise LetterError("A reply answers one person's letters at a time.")
        cleaned = clean_letter_text(text)
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO letters (at, person, direction, text, in_reply_to)
                VALUES (?, ?, 'from resident', ?, ?)
                """,
                (db_time(at), people.pop(), cleaned, answering[-1].id),
            )
            self.conn.executemany(
                "UPDATE letters SET answered_at = ? WHERE id = ? AND answered_at IS NULL",
                [(db_time(at), letter.id) for letter in answering],
            )
        return self._get(cursor.lastrowid)

    def written_between(self, start: datetime, end: datetime) -> list[Letter]:
        """The resident's own letters written from `start` until `end`, oldest
        first."""
        return self._select(
            "direction = 'from resident' AND at >= ? AND at < ? ORDER BY at, id",
            (db_time(start), db_time(end)),
        )

    def answered_pins(self) -> set[int]:
        """The ids of the pins on the noticeboard someone has sent a note about,
        whether or not the resident has read it yet."""
        rows = self.conn.execute(
            "SELECT DISTINCT about_wish FROM letters "
            "WHERE direction = 'to resident' AND about_wish IS NOT NULL"
        ).fetchall()
        return {row[0] for row in rows}

    def people(self) -> list[str]:
        """Everyone with letters to or from the resident, by internal key."""
        rows = self.conn.execute(
            "SELECT DISTINCT person FROM letters ORDER BY person"
        ).fetchall()
        return [row[0] for row in rows]

    def recent(self, person: str, limit: int = 20) -> list[Letter]:
        """The latest letters to and from a person, oldest first."""
        rows = self._select(
            "person = ? ORDER BY at DESC, id DESC LIMIT ?", (person, limit)
        )
        return list(reversed(rows))

    def _get(self, letter_id: int | None) -> Letter:
        [letter] = self._select("id = ?", (letter_id,))
        return letter

    def _select(self, where: str, params: tuple = ()) -> list[Letter]:
        rows = self.conn.execute(
            "SELECT id, at, person, direction, text, in_reply_to, read_at, answered_at, "
            f"about_wish FROM letters WHERE {where}",
            params,
        ).fetchall()
        return [
            Letter(
                id=row[0],
                at=parse_db_time(row[1]),
                person=row[2],
                direction=row[3],
                text=row[4],
                in_reply_to=row[5],
                read_at=parse_db_time_or_none(row[6]),
                answered_at=parse_db_time_or_none(row[7]),
                about_wish=row[8],
            )
            for row in rows
        ]
