"""Letters: notes people leave for the resident, and its replies.

A person is an internal key, such as 'keeper' for the owner, or a person's id (see
people), and is never shown. Every letter is checked before it is kept: it must have
some text, is kept to a sensible length, and loses control characters, so whatever
arrives is safe to store and show. A note to the resident may not hold a link, from
anyone (see has_link): everything said in hearth can be read by everyone. A friend's
note is checked before the resident can find it, and the resident reads only the
notes that passed, or that the owner let through (see screening). The owner can take
any letter down, for good (see hiding): a hidden letter is kept, but never read or
shown again.
"""

import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hearth.mail.people import KEEPER
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none, transaction

MAX_LETTER_CHARS = 2000
# How many notes a friend may leave in a real day; the owner has no limit.
FRIEND_NOTES_A_DAY = 3

# An address with a scheme ("https://", "ftp://"), or one starting "www.".
SCHEME_OR_WWW = re.compile(r"\b[a-z][a-z0-9+.-]*://|\bwww\.", re.IGNORECASE)
# What could be a domain's ending in a bare address: a dot right after a letter or
# digit, then letters ("example.com", "bit.ly"; an email address ends in one too).
# Every such ending is looked at, so "moss.example.com" is found by its ".com".
BARE_ADDRESS = re.compile(r"(?<=[^\W_])\.([A-Za-z]{2,24})\b")
# The endings of bare addresses taken for links, besides every two-letter one (nearly
# every two-letter ending is a country's): the ones most addresses use.
ENDINGS = frozenset(
    {
        "ai",
        "app",
        "art",
        "biz",
        "blog",
        "club",
        "cloud",
        "com",
        "dev",
        "edu",
        "email",
        "fun",
        "gov",
        "info",
        "int",
        "link",
        "live",
        "mil",
        "net",
        "news",
        "online",
        "org",
        "page",
        "shop",
        "site",
        "space",
        "store",
        "tech",
        "top",
        "town",
        "website",
        "wiki",
        "xyz",
    }
)
# The Japanese full stop, which browsers take for the dot in an address (NFKC has
# made its half-width form this one already).
OTHER_DOTS = str.maketrans({chr(0x3002): "."})

type Direction = Literal["to resident", "from resident"]
# Where a note to the resident stands (see screening): the owner's pass at once; a
# friend's waits to be checked, then passes or is held for the owner, who may let it
# through or throw it away.
type Screening = Literal["waiting", "passed", "held", "let through", "thrown away"]
# A note's screening, in SQL, for each kind of note: the ones the resident may read
# and everyone may see, and the ones waiting for the owner (held, or not checked
# yet).
CLEARED_SQL = "screening IN ('passed', 'let through')"
FOR_THE_OWNER_SQL = "screening IN ('held', 'waiting')"


def has_link(text: str) -> bool:
    """Whether a text holds a link: an address with a scheme ("https://"), one
    starting "www.", or a bare address ("example.com"). A two-letter ending counts
    only in lowercase, so a sentence that runs on without a space ("today.We") is not
    taken for one. Full-width letters and Japanese full stops count as plain ones."""
    plain = unicodedata.normalize("NFKC", text).translate(OTHER_DOTS)
    if SCHEME_OR_WWW.search(plain):
        return True
    for match in BARE_ADDRESS.finditer(plain):
        ending = match.group(1)
        if ending.lower() in ENDINGS or (len(ending) == 2 and ending.islower()):
            return True
    return False


class LetterError(ValueError):
    """A letter cannot be kept as it is. `reason`, where it is one a person sending
    a note could meet ("empty", "too_long", "link", "unpinned", "no_friend",
    "daily_limit"), lets the note page say why in its own language; the message is
    for the log."""

    def __init__(self, message: str, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Letter:
    """A letter. `screening` is where a note to the resident stands, and
    `screened_why` why it was held, if it was; both are None for the resident's own
    letters. `answered_by` is the reply that answered a note, if one has."""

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
    screened_why: str | None = None
    answered_by: int | None = None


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


class Letters:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def leave(
        self, person: str, at: datetime, text: str, about_wish: int | None = None
    ) -> Letter:
        """Leave a letter for the resident from `person`, answering a pin on the
        noticeboard if `about_wish` names one. The owner's passes at once; anyone
        else's waits to be checked (see screening). Raises LetterError if it cannot
        be kept, or holds a link."""
        cleaned = clean_letter_text(text)
        if has_link(cleaned):
            raise LetterError("A note cannot include a link.", reason="link")
        screening = "passed" if person == KEEPER else "waiting"
        with transaction(self.conn):
            cursor = self.conn.execute(
                """
                INSERT INTO letters
                    (at, person, direction, text, about_wish, screening, screened_at)
                VALUES (?, ?, 'to resident', ?, ?, ?, ?)
                """,
                (db_time(at), person, cleaned, about_wish, screening, db_time(at)),
            )
        return self._get(cursor.lastrowid)

    def unread(self) -> list[Letter]:
        """Letters waiting for the resident, oldest first: only the ones it may read,
        that passed or were let through."""
        return self._select(
            f"direction = 'to resident' AND read_at IS NULL AND {CLEARED_SQL} "
            "ORDER BY at, id"
        )

    def waiting_to_screen(self) -> list[Letter]:
        """The notes waiting to be checked, oldest first."""
        return self._select("screening = 'waiting' ORDER BY at, id")

    def screened(
        self, letter: Letter, passes: bool, at: datetime, why: str | None = None
    ) -> None:
        """Keep how a note waiting to be checked was found: passed, or held for the
        owner, and `why`. A note no longer waiting is left as it is."""
        with transaction(self.conn):
            self.conn.execute(
                """
                UPDATE letters SET screening = ?, screened_why = ?, screened_at = ?
                WHERE id = ? AND screening = 'waiting'
                """,
                ("passed" if passes else "held", why, db_time(at), letter.id),
            )

    def held(self) -> list[Letter]:
        """The notes waiting for the owner, oldest first: held, or not checked
        yet."""
        return self._select(f"{FOR_THE_OWNER_SQL} ORDER BY at, id")

    def let_through(self, letter_id: int, at: datetime) -> Letter | None:
        """Let a note waiting for the owner through to the resident, and return it;
        None if no such note is waiting for the owner."""
        return self._decide(letter_id, "let through", at)

    def throw_away(self, letter_id: int, at: datetime) -> Letter | None:
        """Throw away a note waiting for the owner, for good: it is kept, but never
        read or shown. Returns it; None if no such note is waiting for the owner."""
        return self._decide(letter_id, "thrown away", at)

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
        first, hidden or thrown away too: they were still sent."""
        rows = self.conn.execute(
            "SELECT at FROM letters "
            "WHERE direction = 'to resident' AND person = ? AND at >= ? "
            "ORDER BY at, id",
            (person, db_time(since)),
        )
        return [parse_db_time(row["at"]) for row in rows]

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
        with transaction(self.conn):
            cursor = self.conn.execute(
                """
                INSERT INTO letters (at, person, direction, text, in_reply_to)
                VALUES (?, ?, 'from resident', ?, ?)
                """,
                (db_time(at), people.pop(), cleaned, answering[-1].id),
            )
            self.conn.executemany(
                """
                UPDATE letters SET answered_at = ?, answered_by = ?
                WHERE id = ? AND answered_at IS NULL
                """,
                [(db_time(at), cursor.lastrowid, letter.id) for letter in answering],
            )
        return self._get(cursor.lastrowid)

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

    def people(self) -> list[str]:
        """Everyone with letters to or from the resident, not hidden, by internal
        key."""
        rows = self.conn.execute(
            "SELECT DISTINCT person FROM letters WHERE hidden_at IS NULL ORDER BY person"
        ).fetchall()
        return [row["person"] for row in rows]

    def tallies(self, read: bool = False) -> dict[str, Tally]:
        """Each person's notes to the resident, by internal key: all of them but the
        ones thrown away or hidden, or only the ones it has read if `read`."""
        where = (
            "direction = 'to resident' AND screening != 'thrown away' "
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

    def latest(
        self, limit: int = 20, public: bool = False, own: str | None = None
    ) -> list[Letter]:
        """The latest letters to and from anyone, oldest first, but none thrown
        away; if `public`, only what everyone may see: the resident's letters, and
        the notes that passed or were let through, with the notes of the person
        `own` names, if any, that are not checked yet or are held, as they alone
        see them."""
        where = "(screening IS NULL OR screening != 'thrown away')"
        params: tuple = ()
        if public:
            where = f"(screening IS NULL OR {CLEARED_SQL})"
        if public and own is not None:
            where = (
                f"(screening IS NULL OR {CLEARED_SQL} "
                f"OR (person = ? AND {FOR_THE_OWNER_SQL}))"
            )
            params = (own,)
        rows = self._select(
            f"{where} ORDER BY at DESC, id DESC LIMIT ?", (*params, limit)
        )
        return list(reversed(rows))

    def _decide(
        self, letter_id: int, screening: Screening, at: datetime
    ) -> Letter | None:
        """The owner's word on a note waiting for them (see let_through)."""
        with transaction(self.conn):
            cursor = self.conn.execute(
                f"""
                UPDATE letters SET screening = ?, screened_at = ?
                WHERE id = ? AND hidden_at IS NULL AND {FOR_THE_OWNER_SQL}
                """,
                (screening, db_time(at), letter_id),
            )
        return self._get(letter_id) if cursor.rowcount else None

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
            "about_wish, screening, screened_why, answered_by FROM letters "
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
                screened_why=row["screened_why"],
                answered_by=row["answered_by"],
            )
            for row in rows
        ]
