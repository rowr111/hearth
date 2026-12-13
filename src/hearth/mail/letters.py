"""Letters: notes people leave for the resident, and its replies.

A person is an internal key, such as 'keeper' for the owner, or a person's id (see
people), and is never shown. Every letter is checked before it is kept: it must have
some text, is kept to a sensible length, and loses control characters, so whatever
arrives is safe to store and show. A note to the resident may not hold a link, from
anyone (see has_link): everything said in hearth can be read by everyone. A friend's
note is checked before the resident can find it, and the resident reads only the
notes that passed; one that does not pass is discarded (see screening). The owner
can take any letter down, for good (see hiding): a hidden letter is kept, but never
read or shown again.

Letters go in conversations, each between the resident and one person. A note
begins one, or adds to one of its writer's own; a note answering a pin on the
noticeboard always begins one, so each person who answers a pin has a conversation
of their own about it. The resident writes back to a conversation, answering every
note in it not answered yet, or lets it rest: the notes are answered, with no
reply (see rest).
"""

import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hearth.mail.people import KEEPER
from hearth.storage import (
    db_time,
    parse_db_time,
    parse_db_time_or_none,
    times_by_key,
    transaction,
)
from hearth.words import has_link

MAX_LETTER_CHARS = 2000

type Direction = Literal["to resident", "from resident"]
# Where a note to the resident stands (see screening): the owner's pass at once; a
# friend's waits to be checked, then passes or is discarded, its text wiped.
type Screening = Literal["waiting", "passed", "discarded"]
# A note's screening, in SQL, for each kind of note: the ones the resident may read
# and everyone may see, and the ones only the friend who wrote them sees (not checked
# yet, or discarded).
CLEARED_SQL = "screening = 'passed'"
WRITER_ONLY_SQL = "screening IN ('waiting', 'discarded')"


class LetterError(ValueError):
    """A letter cannot be kept as it is. `reason`, where it is one a person sending
    a note could meet ("empty", "too_long", "link", "unpinned", "no_friend",
    "daily_limit", "not_yours", "answered_already"), lets the note page say why in
    its own language; the message is for the log."""

    def __init__(self, message: str, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Letter:
    """A letter. `screening` is where a note to the resident stands, None for the
    resident's own letters. `answered_by` is the reply that answered a note, if one
    has; a note answered with none was let rest. `conversation` is the first letter
    of the conversation it is in."""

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
    """How many notes a person has written to the resident, and when the first and
    the latest came."""

    notes: int
    first_at: datetime
    latest_at: datetime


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


def _one_conversation(answering: list[Letter]) -> int | None:
    """The conversation the letters `answering` are all in, or LetterError if there
    are none, or they are in more than one."""
    if not answering:
        raise LetterError("A reply needs a letter to answer.")
    conversations = {letter.conversation for letter in answering}
    if len(conversations) != 1:
        raise LetterError("A reply answers the letters of one conversation at a time.")
    return conversations.pop()


def _seen(own: str | None) -> tuple[str, tuple]:
    """In SQL, in brackets, with what it asks: the letters everyone may see, the
    owner too (the resident's letters, and the notes that passed), with the notes of
    the person `own` names, if any, that are not checked yet or were discarded, as
    they alone see them."""
    if own is None:
        return f"(screening IS NULL OR {CLEARED_SQL})", ()
    return (
        f"(screening IS NULL OR {CLEARED_SQL} OR (person = ? AND {WRITER_ONLY_SQL}))",
        (own,),
    )


def _among(
    own: str | None, person: str | None, besides: str | None
) -> tuple[str, tuple]:
    """In SQL, with what it asks: the letters `own` sees (see _seen), only
    `person`'s, if given, and not `besides`'s, if given."""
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
        """Leave a letter for the resident from `person`: in the conversation of
        theirs `conversation` names, answering the latest letter in it the resident
        may read; or beginning one, answering a pin on the noticeboard if
        `about_wish` names one. The owner's passes at once; anyone else's waits to
        be checked (see screening). Raises LetterError if it cannot be kept, holds a
        link, or the conversation is not theirs (or is hidden)."""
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
        """The latest letter the resident may read in `person`'s conversation
        `conversation`, if any (their notes in it may all be waiting to be checked
        yet). Raises LetterError if no letter of it is shown, or it is someone
        else's."""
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
        """Letters waiting for the resident, oldest first: only the ones it may read,
        that passed."""
        return self._select(
            f"direction = 'to resident' AND read_at IS NULL AND {CLEARED_SQL} "
            "ORDER BY at, id"
        )

    def waiting_to_screen(self) -> list[Letter]:
        """The notes waiting to be checked, oldest first."""
        return self._select("screening = 'waiting' ORDER BY at, id")

    def screened(self, letter: Letter, passes: bool, at: datetime) -> None:
        """Keep how a note waiting to be checked was found: passed, or discarded,
        its text wiped, so all that is kept of it is that it was sent. A note no
        longer waiting is left as it is."""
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
        return self._select(
            "direction = 'to resident' AND read_at IS NOT NULL AND answered_at IS NULL "
            "ORDER BY at, id"
        )

    def read_notes(self) -> list[Letter]:
        """Every note the resident has read, from anyone, oldest first, so it can
        reread them."""
        return self._select(
            "direction = 'to resident' AND read_at IS NOT NULL ORDER BY at, id"
        )

    def notes_since(self, person: str, since: datetime) -> list[datetime]:
        """When a person left each note to the resident from `since` on, oldest
        first, hidden or discarded too: they were still sent."""
        rows = self.conn.execute(
            "SELECT at FROM letters "
            "WHERE direction = 'to resident' AND person = ? AND at >= ? "
            "ORDER BY at, id",
            (person, db_time(since)),
        )
        return [parse_db_time(row["at"]) for row in rows]

    def read_note_times(self, person: str | None = None) -> dict[str, list[datetime]]:
        """When each person wrote each note to the resident that it has read (so one
        that was cleared), and that is not hidden, oldest first, by internal key;
        only `person`'s, if given (see friendship)."""
        rows = self.conn.execute(
            "SELECT person AS key, at FROM letters "
            "WHERE direction = 'to resident' AND read_at IS NOT NULL "
            "AND hidden_at IS NULL AND (? IS NULL OR person = ?) ORDER BY at, id",
            (person, person),
        )
        return times_by_key(rows)

    def read_from(self, person: str) -> list[Letter]:
        """The letters from a person that the resident has read, oldest first, so it
        can reread them."""
        return self._select(
            "direction = 'to resident' AND person = ? AND read_at IS NOT NULL "
            "ORDER BY at, id",
            (person,),
        )

    def reply(self, answering: list[Letter], at: datetime, text: str) -> Letter:
        """The resident's reply to the letters in one conversation, marking them all
        answered."""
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
        """Let the conversation the letters `answering` are in rest, as the resident
        chose not to write back: they are answered, with no reply."""
        _one_conversation(answering)
        with transaction(self.conn):
            self._answer(answering, at, None)

    def _answer(self, answering: list[Letter], at: datetime, by: int | None) -> None:
        """Mark the letters `answering` answered at `at`, by the reply `by`, or by
        none if the resident let them rest; one answered already stays as it was."""
        self.conn.executemany(
            """
            UPDATE letters SET answered_at = ?, answered_by = ?
            WHERE id = ? AND answered_at IS NULL
            """,
            [(db_time(at), by, letter.id) for letter in answering],
        )

    def get(self, letter_id: int) -> Letter | None:
        """The letter with the id `letter_id`, if there is one, and it is not
        hidden."""
        found = self._select("id = ?", (letter_id,))
        return found[0] if found else None

    def hide(self, letter_id: int, at: datetime) -> list[int]:
        """Take a letter down at `at`, for good, and with a note the reply that
        answered it, even if that reply answered other notes too. Returns the ids of
        the letters taken down, or none if there is no such letter, or it is hidden
        already."""
        letter = self.get(letter_id)
        if letter is None:
            return []
        ids = [letter.id]
        if letter.answered_by is not None:
            ids.append(letter.answered_by)
        self._hide(ids, at)
        return ids

    def hide_from(self, person: str, at: datetime) -> list[int]:
        """Take down every letter to and from a person at `at`, for good. Returns
        their ids."""
        rows = self.conn.execute(
            "SELECT id FROM letters WHERE person = ? AND hidden_at IS NULL", (person,)
        ).fetchall()
        ids = [row["id"] for row in rows]
        self._hide(ids, at)
        return ids

    def written_between(self, start: datetime, end: datetime) -> list[Letter]:
        """The resident's own letters written from `start` until `end`, oldest
        first."""
        return self._select(
            "direction = 'from resident' AND at >= ? AND at < ? ORDER BY at, id",
            (db_time(start), db_time(end)),
        )

    def answered_pins(self) -> set[int]:
        """The ids of the pins on the noticeboard someone has sent a note about,
        whether or not the resident has read it yet, counting only notes it may
        read."""
        rows = self.conn.execute(
            "SELECT DISTINCT about_wish FROM letters "
            "WHERE direction = 'to resident' AND about_wish IS NOT NULL "
            f"AND hidden_at IS NULL AND {CLEARED_SQL}"
        ).fetchall()
        return {row["about_wish"] for row in rows}

    def pin_conversations(self, person: str) -> dict[int, int]:
        """The conversation each pin `person` answered began, by the pin's id: their
        answer is waiting to be checked or passed, as a discarded one does not count
        (they may answer again)."""
        rows = self.conn.execute(
            "SELECT about_wish, conversation FROM letters "
            "WHERE direction = 'to resident' AND person = ? AND about_wish IS NOT NULL "
            "AND hidden_at IS NULL AND screening != 'discarded'",
            (person,),
        ).fetchall()
        return {row["about_wish"]: row["conversation"] for row in rows}

    def pin_answers(self) -> dict[int, int]:
        """How many people's answers to each pin the resident has read, by the pin's
        id."""
        rows = self.conn.execute(
            "SELECT about_wish, COUNT(DISTINCT person) AS people FROM letters "
            "WHERE direction = 'to resident' AND about_wish IS NOT NULL "
            "AND read_at IS NOT NULL AND hidden_at IS NULL GROUP BY about_wish"
        ).fetchall()
        return {row["about_wish"]: row["people"] for row in rows}

    def people(self) -> list[str]:
        """Everyone with letters to or from the resident, not hidden, by internal
        key."""
        rows = self.conn.execute(
            "SELECT DISTINCT person FROM letters WHERE hidden_at IS NULL ORDER BY person"
        ).fetchall()
        return [row["person"] for row in rows]

    def tallies(self, read: bool = False) -> dict[str, Tally]:
        """Each person's notes to the resident, by internal key: all of them but the
        ones discarded or hidden, or only the ones it has read if `read`."""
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

    def recent(self, person: str, limit: int = 20) -> list[Letter]:
        """The latest letters to and from a person, oldest first."""
        rows = self._select(
            "person = ? ORDER BY at DESC, id DESC LIMIT ?", (person, limit)
        )
        return list(reversed(rows))

    def latest(self, limit: int = 20, own: str | None = None) -> list[Letter]:
        """The latest letters to and from anyone, oldest first, as everyone may see
        them, the owner too: the resident's letters, and the notes that passed;
        with the notes of the person `own` names, if any, that are not checked yet
        or were discarded, as they alone see them."""
        where, params = _seen(own)
        rows = self._select(
            f"{where} ORDER BY at DESC, id DESC LIMIT ?", (*params, limit)
        )
        return list(reversed(rows))

    def conversation(self, conversation: int) -> list[Letter]:
        """The letters in a conversation the resident may read, oldest first: its
        own, and the notes that passed."""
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
        """The latest conversations, newest first by their latest letter, each its
        letters oldest first, as everyone may see them (see latest), with `own`'s
        notes not checked yet or discarded, as they alone see them: only `person`'s,
        if given, and not `besides`'s, if given."""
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
        """Every conversation past the latest `after` that conversations gives with
        the same `person`, `besides` and `own`, newest first by its latest letter:
        each by its first letter's id, with when its latest letter was written."""
        where, params = _among(own, person, besides)
        return self._newest(where, params, -1, after)

    def these_conversations(
        self, chosen: list[int], own: str | None = None
    ) -> list[list[Letter]]:
        """The conversations `chosen`, by their first letters' ids, in that order,
        each its letters oldest first, as everyone may see them (see latest), with
        `own`'s notes not checked yet or discarded, as they alone see them."""
        return self._letters_of(chosen, own)

    def _newest(
        self, where: str, params: tuple, limit: int, skip: int = 0
    ) -> list[tuple[int, datetime]]:
        """The conversations of the letters `where` says, newest first by their
        latest letter, `limit` at most (-1 for every one), past the first `skip`:
        each by its first letter's id, with when its latest letter was written."""
        rows = self.conn.execute(
            "SELECT conversation, MAX(at) AS latest FROM letters "
            f"WHERE hidden_at IS NULL AND {where} GROUP BY conversation "
            "ORDER BY MAX(at) DESC, MAX(id) DESC LIMIT ? OFFSET ?",
            (*params, limit, skip),
        ).fetchall()
        return [(row["conversation"], parse_db_time(row["latest"])) for row in rows]

    def _letters_of(self, chosen: list[int], own: str | None) -> list[list[Letter]]:
        """The letters of the conversations `chosen`, in that order, each its
        letters oldest first, as `own` sees them (see _seen)."""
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

    def _select(self, where: str, params: tuple = ()) -> list[Letter]:
        """The letters `where` says, never a hidden one. `where` may end in ORDER BY
        and LIMIT, so it goes after the check for hidden letters, and any OR in it
        is in brackets."""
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
