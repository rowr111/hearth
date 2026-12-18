"""What the resident has settled about itself (a favorite, a habit, the name it gave
something), from its own writing, so it says the same next time. Saying something new
about the same thing replaces the old, which is kept.
"""

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from hearth.remembering.fixation import SETTLED_CEILING, content_words, over_ceiling
from hearth.resident.evidence import quoted, same_words
from hearth.storage import columns, db_time, from_row, transaction
from hearth.words import line_within

# At most this many new or changed statements a night, and held at a time.
SETTLED_A_NIGHT = 3
MOST_HELD = 30
MAX_STATEMENT_CHARS = 160
MAX_ABOUT_CHARS = 40


@dataclass(frozen=True, slots=True)
class Statement:
    """Something it has said about itself, `about` a thing ("favorite color")."""

    id: int
    about: str
    text: str
    evidence: str
    said_at: datetime


@dataclass(frozen=True, slots=True)
class ProposedStatement:
    """A statement reflection gives, checked when it is taken in."""

    about: str
    text: str
    evidence: str


@dataclass(frozen=True, slots=True)
class SettledChanges:
    """`replaced` pairs each statement given up with the one that replaced it."""

    added: tuple[Statement, ...] = ()
    replaced: tuple[tuple[Statement, Statement], ...] = ()


class Settled:
    def __init__(self, conn: sqlite3.Connection, names: Collection[str] = ()) -> None:
        """`names` (its own, the owner's) never count toward the fixation ceiling."""
        self.conn = conn
        self.names = names

    def held(self) -> list[Statement]:
        """What it holds to now, the earliest said first."""
        rows = self.conn.execute(
            f"""
            SELECT {columns(Statement)} FROM settled
            WHERE replaced_at IS NULL ORDER BY said_at, id
            """
        ).fetchall()
        return [from_row(Statement, row) for row in rows]

    def revise(
        self,
        proposed: Sequence[ProposedStatement],
        own_words: Sequence[str],
        at: datetime,
    ) -> SettledChanges:
        """Take in up to SETTLED_A_NIGHT statements, all or none, with evidence from
        `own_words`; one about the same thing replaces the old, a new one needs room."""
        added: list[Statement] = []
        replaced: list[tuple[Statement, Statement]] = []
        # What it has said something about tonight: one statement a night each.
        settled_tonight: list[str] = []
        with transaction(self.conn):
            for item in proposed:
                if len(added) + len(replaced) >= SETTLED_A_NIGHT:
                    break
                about = line_within(item.about, MAX_ABOUT_CHARS)
                text = line_within(item.text, MAX_STATEMENT_CHARS)
                evidence = quoted(item.evidence, own_words)
                if (
                    about is None
                    or text is None
                    or evidence is None
                    or not content_words(about)
                    or any(_same_thing(done, about) for done in settled_tonight)
                ):
                    continue
                held = self.held()
                same = next((s for s in held if _same_thing(s.about, about)), None)
                if same is not None and same_words(same.text, text):
                    continue
                others = [statement.text for statement in held if statement != same]
                if over_ceiling(text, others, SETTLED_CEILING, self.names) is not None:
                    continue
                if same is None and len(held) >= MOST_HELD:
                    continue
                statement = self._add(about, text, evidence, at)
                if same is None:
                    added.append(statement)
                else:
                    self._replace(same, at)
                    replaced.append((same, statement))
                settled_tonight.append(about)
        return SettledChanges(added=tuple(added), replaced=tuple(replaced))

    def _add(self, about: str, text: str, evidence: str, at: datetime) -> Statement:
        with transaction(self.conn):
            row = self.conn.execute(
                f"""
                INSERT INTO settled (about, text, evidence, said_at)
                VALUES (?, ?, ?, ?) RETURNING {columns(Statement)}
                """,
                (about, text, evidence, db_time(at)),
            ).fetchone()
        return from_row(Statement, row)

    def _replace(self, statement: Statement, at: datetime) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE settled SET replaced_at = ? WHERE id = ?",
                (db_time(at), statement.id),
            )


def _same_thing(about: str, other: str) -> bool:
    """Whether two statements are about the same thing: the same content words."""
    return content_words(about) == content_words(other)
