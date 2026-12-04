"""What the resident has settled about itself: the small things it has said about
itself in its own writing, so it says the same next time.

Each night, reflection may pick out up to SETTLED_A_NIGHT things it said about itself
that day, in its diary, a reply or a pin: a favorite, something it likes or dislikes, a
habit, the name it gave something. Each is one short sentence in the first person, with
what it is about in a word or two, and needs evidence quoted from its own words that
day (see character), never from what anyone wrote to it. No one idea may fill the list
(see fixation). Saying something new about the same thing replaces what it said
before, which is kept, with when, but no longer handed back.

These are not who it is (its own lines are, see character): there can be many, each
handed back only when what it is about comes up (see knowledge). They are about itself,
so they are tied to nobody: what it told one person it may tell anyone.
"""

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from hearth.remembering.fixation import SETTLED_CEILING, content_words, over_ceiling
from hearth.resident.evidence import borne_out_by
from hearth.storage import db_time, parse_db_time, transaction
from hearth.words import one_line

# At most SETTLED_A_NIGHT new or changed statements a night, and MOST_HELD held at a
# time; each statement at most MAX_STATEMENT_CHARS long, and what it is about at most
# MAX_ABOUT_CHARS.
SETTLED_A_NIGHT = 3
MOST_HELD = 30
MAX_STATEMENT_CHARS = 160
MAX_ABOUT_CHARS = 40


@dataclass(frozen=True, slots=True)
class Statement:
    """Something it has said about itself. `id` is internal and never shown; `about`
    is what it is about ("favorite color"), and `evidence` the quote that showed it."""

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
        """`names` (the resident's own, the owner's) never count toward the ceiling
        on one idea."""
        self.conn = conn
        self.names = names

    def held(self) -> list[Statement]:
        """What it holds to now, the earliest said first."""
        rows = self.conn.execute(
            """
            SELECT id, about, text, evidence, said_at FROM settled
            WHERE replaced_at IS NULL ORDER BY said_at, id
            """
        ).fetchall()
        return [_statement(row) for row in rows]

    def revise(
        self,
        proposed: Sequence[ProposedStatement],
        own_words: Sequence[str],
        at: datetime,
    ) -> SettledChanges:
        """Take in a night's statements, up to SETTLED_A_NIGHT of them. Each needs
        plain words of a sensible length, evidence from its own words that day
        (`own_words`), and no idea already filling the list; one about the same thing
        as a statement it holds replaces that one, and a new one needs room. All at
        once: a failure partway takes in none of them."""
        added: list[Statement] = []
        replaced: list[tuple[Statement, Statement]] = []
        # What it has said something about tonight: one statement a night each.
        settled_tonight: list[str] = []
        with transaction(self.conn):
            for item in proposed:
                if len(added) + len(replaced) >= SETTLED_A_NIGHT:
                    break
                about = one_line(item.about)
                text = one_line(item.text)
                evidence = one_line(item.evidence)
                if (
                    not 0 < len(about) <= MAX_ABOUT_CHARS
                    or not 0 < len(text) <= MAX_STATEMENT_CHARS
                    or not content_words(about)
                    or not borne_out_by(evidence, own_words)
                    or any(_same_thing(done, about) for done in settled_tonight)
                ):
                    continue
                held = self.held()
                same = next((s for s in held if _same_thing(s.about, about)), None)
                if same is not None and same.text.casefold() == text.casefold():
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
            [(statement_id,)] = self.conn.execute(
                """
                INSERT INTO settled (about, text, evidence, said_at)
                VALUES (?, ?, ?, ?) RETURNING id
                """,
                (about, text, evidence, db_time(at)),
            ).fetchall()
        return Statement(statement_id, about, text, evidence, at)

    def _replace(self, statement: Statement, at: datetime) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE settled SET replaced_at = ? WHERE id = ?",
                (db_time(at), statement.id),
            )


def _same_thing(about: str, other: str) -> bool:
    """Whether two statements are about the same thing: the same content words."""
    return content_words(about) == content_words(other)


def _statement(row: sqlite3.Row) -> Statement:
    return Statement(
        id=row["id"],
        about=row["about"],
        text=row["text"],
        evidence=row["evidence"],
        said_at=parse_db_time(row["said_at"]),
    )
