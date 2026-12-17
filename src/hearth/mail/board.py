"""The noticeboard: wishes and questions the resident pins up for others to read.

It holds only a few, so the resident has to choose. Answers come by letter, each
beginning that person's own conversation (see letters). Taking one down takes the
one asked for, or else an answered pin, then the oldest; pins taken down are kept.
"""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hearth.mail.letters import LetterError, clean_letter_text
from hearth.storage import columns, db_time, from_row, how_many, transaction

BOARD_SIZE = 5
MAX_PIN_CHARS = 200
PIN_KINDS = ("wish", "question")
# In SQL: what is on the board now.
_UP = "taken_down_at IS NULL"

type PinKind = Literal["wish", "question"]


class BoardError(ValueError):
    """Something cannot be pinned as it is."""


@dataclass(frozen=True, slots=True)
class Pin:
    id: int
    at: datetime
    kind: PinKind
    text: str
    answered_at: datetime | None
    taken_down_at: datetime | None


class Board:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def pinned(self) -> list[Pin]:
        """What is on the board now, oldest first."""
        return self._select(f"{_UP} ORDER BY at, id")

    def how_many_pinned(self) -> int:
        return how_many(self.conn, "wishes", _UP)

    def pinned_between(self, start: datetime, end: datetime) -> list[Pin]:
        """Everything pinned from `start` until `end`, taken down since or not,
        oldest first."""
        return self._select(
            "at >= ? AND at < ? ORDER BY at, id", (db_time(start), db_time(end))
        )

    def has_room(self) -> bool:
        return self.how_many_pinned() < BOARD_SIZE

    def get(self, pin_id: int) -> Pin | None:
        found = self._select("id = ?", (pin_id,))
        return found[0] if found else None

    def pin(self, at: datetime, kind: str, text: str) -> Pin:
        if kind not in PIN_KINDS:
            raise BoardError(f"Only {PIN_KINDS} can be pinned, not {kind!r}.")
        try:
            cleaned = clean_letter_text(text)
        except LetterError as error:
            raise BoardError(str(error)) from None
        if len(cleaned) > MAX_PIN_CHARS:
            raise BoardError(f"A pin can be at most {MAX_PIN_CHARS} characters.")
        if not self.has_room():
            raise BoardError("The noticeboard is full.")
        with transaction(self.conn):
            row = self.conn.execute(
                "INSERT INTO wishes (at, kind, text) VALUES (?, ?, ?) "
                f"RETURNING {columns(Pin)}",
                (db_time(at), kind, cleaned),
            ).fetchone()
        return from_row(Pin, row)

    def answered(self, pin_id: int, at: datetime) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE wishes SET answered_at = ? WHERE id = ? AND answered_at IS NULL",
                (db_time(at), pin_id),
            )

    def take_down(self, at: datetime, pin_id: int | None = None) -> Pin | None:
        """Take one pin down: the one `pin_id` names, if it is up; or else an
        answered one if there is one, otherwise the oldest."""
        pinned = self.pinned()
        if pin_id is not None:
            pinned = [pin for pin in pinned if pin.id == pin_id]
        if not pinned:
            return None
        answered = [pin for pin in pinned if pin.answered_at is not None]
        chosen = answered[0] if answered else pinned[0]
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE wishes SET taken_down_at = ? WHERE id = ?",
                (db_time(at), chosen.id),
            )
        return self.get(chosen.id)

    def _select(self, where: str, values: Sequence[object] = ()) -> list[Pin]:
        rows = self.conn.execute(
            f"SELECT {columns(Pin)} FROM wishes WHERE {where}", values
        ).fetchall()
        return [from_row(Pin, row) for row in rows]
