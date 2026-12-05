"""People: who may write to the resident, and how it knows them.

The owner is not one of them here: their internal key is always KEEPER, and the
resident calls them what the identity file says. Everyone else is a person with an
invite: their internal key is a UUID, never shown, and they are known by the username
they chose, to the resident and to everyone who visits.

A username is checked before it is saved: letters and digits of any language, with a
single space, hyphen or underscore between them, and nothing that would stand for
someone else in what the resident is told ("you", "someone"), sound like hearth's own
voice ("system"), or have the owner's word, "keeper", anywhere in it. Names are
compared as they are folded (see words.fold), so "The_Keeper", "the keeper" and
"TheKeeper" are one name, and no two people can share one.

The owner can revoke a person's invite, for good. A revoked person keeps their name,
since their letters and the resident's memories of them do, and no one else can take
it.
"""

import re
import sqlite3
import unicodedata
import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime

from hearth.storage import db_time, parse_db_time, parse_db_time_or_none, transaction
from hearth.words import fold

KEEPER = "keeper"
# What the resident calls anyone it has no name for.
SOMEONE = "someone"

MIN_USERNAME_CHARS = 2
MAX_USERNAME_CHARS = 20
# Letters and digits of any language, with a single space, hyphen or underscore
# between them.
USERNAME = re.compile(r"[^\W_]+(?:[ _-][^\W_]+)*")
# The owner's word, which no username may have anywhere in it.
OWNERS_WORD = "keeper"


class PersonError(ValueError):
    """A username cannot be saved as it is. `reason` ("too_short", "too_long",
    "characters", "refused", "taken") lets a page say why in its own language; the
    message is for the log."""

    def __init__(self, message: str, reason: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Person:
    """A person with an invite. `id` is internal and never shown. `revoked_at` is
    when the owner revoked their invite, if they have."""

    id: str
    username: str
    came_at: datetime
    revoked_at: datetime | None = None


# Names no one may choose, as folded: words that stand for someone else in what the
# resident is told, or that would sound like hearth's own voice, since a username
# goes into its prompts and is shown to everyone.
REFUSED = frozenset(
    fold(name)
    for name in (
        "me",
        "myself",
        "you",
        "yourself",
        "yourselves",
        "we",
        "us",
        "ourselves",
        "he",
        "him",
        "she",
        "her",
        "it",
        "they",
        "them",
        "someone",
        "somebody",
        "anyone",
        "anybody",
        "everyone",
        "everybody",
        "nobody",
        "no one",
        "owner",
        "admin",
        "administrator",
        "moderator",
        "mod",
        "resident",
        "system",
        "assistant",
        "user",
        "human",
        "hearth",
        "guest",
        "anonymous",
    )
)


def clean_username(text: str, taken: Collection[str] = ()) -> str:
    """The username as it is saved (in one form, NFKC, without spaces around it),
    or PersonError if it cannot be one. `taken` are names no one may choose besides
    REFUSED, such as the resident's own and the owner's."""
    name = unicodedata.normalize("NFKC", text).strip()
    if len(name) < MIN_USERNAME_CHARS:
        raise PersonError(
            f"A username needs at least {MIN_USERNAME_CHARS} characters.",
            reason="too_short",
        )
    if len(name) > MAX_USERNAME_CHARS:
        raise PersonError(
            f"A username can be at most {MAX_USERNAME_CHARS} characters.",
            reason="too_long",
        )
    if not USERNAME.fullmatch(name):
        raise PersonError(
            "A username is letters and digits, with a single space, hyphen or "
            "underscore between them.",
            reason="characters",
        )
    folded = fold(name)
    if (
        OWNERS_WORD in folded
        or folded in REFUSED
        or folded in {fold(other) for other in taken}
    ):
        raise PersonError(f'"{name}" cannot be a username.', reason="refused")
    return name


def name_of(person: str, known: Mapping[str, str]) -> str:
    """How a person is named to the resident, from everyone it knows (`known`, by
    internal key, see People.known): anyone it has no name for as "someone"."""
    return known.get(person, SOMEONE)


class People:
    def __init__(self, conn: sqlite3.Connection, taken: Collection[str] = ()) -> None:
        """`taken` are names no one may choose besides REFUSED: the resident's own
        and the owner's, in each language."""
        self.conn = conn
        self.taken = taken

    def add(self, username: str, at: datetime) -> Person:
        """Save a new person, who came at `at`, under `username`. Raises
        PersonError if the username cannot be one, or is someone else's."""
        name = clean_username(username, self.taken)
        person = Person(str(uuid.uuid4()), name, at)
        try:
            with transaction(self.conn):
                self.conn.execute(
                    "INSERT INTO people (id, username, folded, came_at) "
                    "VALUES (?, ?, ?, ?)",
                    (person.id, name, fold(name), db_time(at)),
                )
        except sqlite3.IntegrityError as error:
            raise PersonError(
                f'"{name}" is someone else\'s username.', reason="taken"
            ) from error
        return person

    def get(self, person_id: str) -> Person | None:
        """The person with the internal key `person_id`, if there is one."""
        found = self._select("WHERE id = ?", (person_id,))
        return found[0] if found else None

    def friend(self, person_id: str) -> Person | None:
        """The person with the internal key `person_id`, if there is one and their
        invite is not revoked."""
        person = self.get(person_id)
        return person if person is not None and person.revoked_at is None else None

    def everyone(self) -> list[Person]:
        """Everyone with an invite, revoked or not, by their names."""
        return self._select("ORDER BY folded")

    def search(self, words: str) -> list[Person]:
        """Everyone whose username has `words` in it, compared as names are (see
        fold), by their names; everyone if `words` has no letters or digits."""
        folded = fold(words)
        if not folded:
            return self.everyone()
        return self._select("WHERE instr(folded, ?) > 0 ORDER BY folded", (folded,))

    def revoke(self, person_id: str, at: datetime) -> Person | None:
        """Revoke a person's invite at `at`, for good, and return them; one revoked
        already keeps when it was. None if there is no such person."""
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE people SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (db_time(at), person_id),
            )
        return self.get(person_id)

    def known(self, keeper: str) -> dict[str, str]:
        """Everyone the resident knows, by internal key: the owner by `keeper`, what
        it calls them, and everyone else by their username, revoked or not."""
        rows = self.conn.execute("SELECT id, username FROM people").fetchall()
        return {KEEPER: keeper} | {row["id"]: row["username"] for row in rows}

    def _select(self, rest: str, params: tuple = ()) -> list[Person]:
        rows = self.conn.execute(
            f"SELECT id, username, came_at, revoked_at FROM people {rest}", params
        ).fetchall()
        return [
            Person(
                id=row["id"],
                username=row["username"],
                came_at=parse_db_time(row["came_at"]),
                revoked_at=parse_db_time_or_none(row["revoked_at"]),
            )
            for row in rows
        ]
