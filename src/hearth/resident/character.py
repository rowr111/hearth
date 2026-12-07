"""The resident's character: the owner's lines, and lines of its own.

The owner's lines are written into the database once, from the lines file, when it is
new (see seed). A locked line of theirs is never changed; in nightly reflection the
resident may reword the others or let them go, and may add lines of its own about who
it is, reword them, or let them go. Every line it gives, and every line of the
owner's it lets go of, needs evidence: a few words copied exactly from that day's
diary or memories, which plain code checks really are there (see evidence). A line of
its own that nothing bears out for UNSUPPORTED_FOR fades away; the owner's hold until
it changes them.

The number of its own lines is capped. A model rewords the same trait many ways, and a
plain count catches every rewording, where comparing the words would miss most. The
fixation ceiling (see fixation) then keeps the few lines it holds from all being
about one thing.
"""

import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from hearth.remembering.fixation import LINE_CEILING, over_ceiling
from hearth.resident.evidence import borne_out_by, normalized
from hearth.resident.identity import CharacterLine, Identity
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none, transaction
from hearth.words import one_line

log = logging.getLogger(__name__)

# At most this many lines of its own at a time, beside the owner's.
MAX_OWN_LINES = 3
MAX_LINE_CHARS = 160

# A line of its own that nothing bears out for this long fades away.
UNSUPPORTED_FOR = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class Line:
    """A line of who the resident is: one it wrote about itself, or one of the
    owner's. `id` is internal and never shown. `given` is the owner's words as they
    gave one of theirs (its `text` is the same until the resident rewords it), or None
    for one of its own; a `locked` one of theirs it never changes. `evidence` is what
    last bore it out, empty for one of the owner's it has never reworded (and for one
    it let go of, what showed it no longer fit). `dropped_at` is when it let the line
    go or the line faded, if it has."""

    id: int
    text: str
    evidence: str
    formed_at: datetime
    borne_out_at: datetime
    nights: int
    dropped_at: datetime | None = None
    given: str | None = None
    locked: bool = False

    @property
    def from_owner(self) -> bool:
        """Whether the line is one of the owner's."""
        return self.given is not None


def how_it_ended(line: Line) -> str | None:
    """How a line ended: "faded" if nothing bore it out for too long (as only a line
    of its own can), "let go" if the resident let it go, or None while it holds."""
    if line.dropped_at is None:
        return None
    if not line.from_owner and line.dropped_at - line.borne_out_at > UNSUPPORTED_FOR:
        return "faded"
    return "let go"


@dataclass(frozen=True, slots=True)
class ProposedLine:
    """A line from reflection, with tonight's evidence. `line_id` is the line it
    keeps or rewords (its own, or one of the owner's not locked), or None for a new
    line."""

    text: str
    evidence: str
    line_id: int | None = None


@dataclass(frozen=True, slots=True)
class LetGo:
    """A line reflection lets go of, by `line_id`, with tonight's evidence that it no
    longer fits, which only one of the owner's needs."""

    line_id: int
    evidence: str = ""


@dataclass(frozen=True, slots=True)
class Revision:
    """What a night's reflection changed."""

    added: tuple[Line, ...] = ()
    let_go: tuple[Line, ...] = ()


class Character:
    def __init__(self, conn: sqlite3.Connection, identity: Identity) -> None:
        self.conn = conn
        self.identity = identity

    def seeded(self) -> bool:
        """Whether the owner's lines have been written in, even if it has let every
        one go since."""
        row = self.conn.execute(
            "SELECT 1 FROM character_lines WHERE given IS NOT NULL LIMIT 1"
        ).fetchone()
        return row is not None

    def seed(self, lines: Sequence[CharacterLine], at: datetime) -> None:
        """Write in the owner's lines, from the lines file, in its order."""
        now = db_time(at)
        with transaction(self.conn):
            self.conn.executemany(
                """
                INSERT INTO character_lines (
                    text, evidence, given, locked, formed_at, updated_at,
                    borne_out_at, nights
                )
                VALUES (?, '', ?, ?, ?, ?, ?, 0)
                """,
                [(line.text, line.text, line.locked, now, now, now) for line in lines],
            )

    def held(self) -> list[Line]:
        """Every line it holds now, oldest first: the owner's, written in first, and
        then its own."""
        return self._lines("WHERE dropped_at IS NULL")

    def owners_lines(self) -> list[Line]:
        """The owner's lines it holds now, in their order, in its own words where it
        has reworded them."""
        return self._lines("WHERE dropped_at IS NULL AND given IS NOT NULL")

    def own_lines(self) -> list[Line]:
        """The lines of its own it holds now, oldest first."""
        return self._lines("WHERE dropped_at IS NULL AND given IS NULL")

    def changeable(self) -> list[Line]:
        """The lines it holds that it may change, oldest first: all but the owner's
        locked ones."""
        return self._lines("WHERE dropped_at IS NULL AND locked = 0")

    def history(self) -> list[Line]:
        """Every line it has ever held, oldest first, including those it let go of
        and those that faded."""
        return self._lines("")

    def _lines(self, where: str) -> list[Line]:
        rows = self.conn.execute(
            f"""
            SELECT id, text, evidence, given, locked, formed_at, borne_out_at,
                nights, dropped_at
            FROM character_lines {where}
            ORDER BY formed_at, id
            """
        ).fetchall()
        return [
            Line(
                id=row["id"],
                text=row["text"],
                evidence=row["evidence"],
                formed_at=parse_db_time(row["formed_at"]),
                borne_out_at=parse_db_time(row["borne_out_at"]),
                nights=row["nights"],
                dropped_at=parse_db_time_or_none(row["dropped_at"]),
                given=row["given"],
                locked=bool(row["locked"]),
            )
            for row in rows
        ]

    def texts(self) -> list[str]:
        """What every line it holds says, the owner's and its own."""
        return [line.text for line in self.held()]

    def locked_texts(self) -> list[str]:
        """What the owner's locked lines say, in their order."""
        return [line.text for line in self.owners_lines() if line.locked]

    def revise(
        self,
        proposed: Sequence[ProposedLine],
        let_go: Sequence[LetGo],
        day_texts: Sequence[str],
        at: datetime,
    ) -> Revision:
        """Apply a night's reflection: let go of the lines it named (one of the
        owner's only with evidence its day bears out), then keep, reword or add each
        line it gave that its day bears out (`day_texts` is what it was shown of the
        day). A locked line of the owner's is never changed. A new line is added only
        while it holds fewer than MAX_OWN_LINES of its own, and never one it already
        holds, nor one too like the lines it holds (see fixation); a line is reworded
        only within the same ceiling.
        """
        held = {line.id: line for line in self.changeable()}
        locked = self.locked_texts()
        dropped, added = [], []
        seen: set[int] = set()
        with transaction(self.conn):
            for going in let_go:
                line = held.get(going.line_id)
                evidence = one_line(going.evidence)
                if line is None or (
                    line.from_owner and not borne_out_by(evidence, day_texts)
                ):
                    continue
                del held[line.id]
                self._drop(line.id, at, evidence if line.from_owner else None)
                dropped.append(line)
            own = sum(not line.from_owner for line in held.values())
            current = {line.id: line.text for line in held.values()}
            taken = {normalized(text) for text in locked + list(current.values())}
            for item in proposed:
                text = one_line(item.text)
                evidence = one_line(item.evidence)
                if not (0 < len(text) <= MAX_LINE_CHARS):
                    continue
                if not borne_out_by(evidence, day_texts):
                    continue
                if item.line_id is not None:
                    if item.line_id not in held or item.line_id in seen:
                        continue
                    others = locked + [
                        t for i, t in current.items() if i != item.line_id
                    ]
                    if text != current[item.line_id] and self._crowded(text, others):
                        continue
                    seen.add(item.line_id)
                    taken.add(normalized(text))
                    current[item.line_id] = text
                    self._bear_out(item.line_id, text, evidence, at)
                elif (
                    own + len(added) < MAX_OWN_LINES
                    and normalized(text) not in taken
                    and not self._crowded(text, locked + list(current.values()))
                ):
                    taken.add(normalized(text))
                    line = self._add(text, evidence, at)
                    added.append(line)
                    current[line.id] = text
        return Revision(added=tuple(added), let_go=tuple(dropped))

    def _crowded(self, text: str, others: Sequence[str]) -> bool:
        """Whether `text` would go over the fixation ceiling of the lines held."""
        names = (self.identity.name, self.identity.keeper)
        crowded = over_ceiling(text, others, LINE_CEILING, names)
        if crowded is not None:
            log.info('Not taking the line "%s": enough is about "%s".', text, crowded)
        return crowded is not None

    def drop_unsupported(self, at: datetime) -> list[Line]:
        """Let fade every line of its own not borne out for UNSUPPORTED_FOR."""
        faded = [
            line
            for line in self.own_lines()
            if at - line.borne_out_at > UNSUPPORTED_FOR
        ]
        with transaction(self.conn):
            for line in faded:
                self._drop(line.id, at)
        return faded

    def _add(self, text: str, evidence: str, at: datetime) -> Line:
        [(line_id,)] = self.conn.execute(
            """
            INSERT INTO character_lines
                (text, evidence, formed_at, updated_at, borne_out_at)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            (text, evidence, db_time(at), db_time(at), db_time(at)),
        ).fetchall()
        return Line(line_id, text, evidence, at, at, nights=1)

    def _bear_out(self, line_id: int, text: str, evidence: str, at: datetime) -> None:
        self.conn.execute(
            """
            UPDATE character_lines
            SET text = ?, evidence = ?, updated_at = ?, borne_out_at = ?,
                nights = nights + 1
            WHERE id = ?
            """,
            (text, evidence, db_time(at), db_time(at), line_id),
        )

    def _drop(self, line_id: int, at: datetime, evidence: str | None = None) -> None:
        """Let a line go, keeping the `evidence` it was let go with, if it needed
        any."""
        self.conn.execute(
            """
            UPDATE character_lines
            SET dropped_at = ?, evidence = coalesce(?, evidence)
            WHERE id = ?
            """,
            (db_time(at), evidence, line_id),
        )
