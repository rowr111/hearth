"""Letters: notes people leave for the resident, and its replies.

A person is an internal key, such as 'keeper' for the owner, and is never shown. Every
letter is checked before it is kept: it must have some text, is kept to a sensible
length, and loses control characters, so whatever arrives is safe to store and show.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hearth.storage import db_time, parse_db_time

KEEPER = "keeper"
MAX_LETTER_CHARS = 2000

type Direction = Literal["to resident", "from resident"]


class LetterError(ValueError):
    """A letter cannot be kept as it is."""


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


def clean_letter_text(text: str) -> str:
    """The letter's text with control characters removed, or LetterError if it is
    empty or too long."""
    kept = "".join(ch for ch in text if ch in "\n\t" or ch.isprintable()).strip()
    if not kept:
        raise LetterError("A letter needs some words in it.")
    if len(kept) > MAX_LETTER_CHARS:
        raise LetterError(f"A letter can be at most {MAX_LETTER_CHARS} characters.")
    return kept


class Letters:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def leave(self, person: str, at: datetime, text: str) -> Letter:
        """Leave a letter for the resident from `person`."""
        cleaned = clean_letter_text(text)
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO letters (at, person, direction, text)
                VALUES (?, ?, 'to resident', ?)
                """,
                (db_time(at), person, cleaned),
            )
        return self._get(cursor.lastrowid)

    def unread(self) -> list[Letter]:
        """Letters waiting for the resident, oldest first."""
        return self._select(
            "direction = 'to resident' AND read_at IS NULL ORDER BY at, id"
        )

    def mark_read(self, letters: list[Letter], at: datetime) -> None:
        with self.conn:
            self.conn.executemany(
                "UPDATE letters SET read_at = ? WHERE id = ?",
                [(db_time(at), letter.id) for letter in letters],
            )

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
            "SELECT id, at, person, direction, text, in_reply_to, read_at, answered_at "
            f"FROM letters WHERE {where}",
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
                read_at=parse_db_time(row[6]) if row[6] else None,
                answered_at=parse_db_time(row[7]) if row[7] else None,
            )
            for row in rows
        ]
