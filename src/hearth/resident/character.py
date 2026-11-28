"""The resident's character: the owner's lines, and lines of its own.

The owner's lines come from the identity file and are only ever read. In nightly
reflection the resident may add lines of its own about who it is, reword them, or let
them go. Every line it gives needs evidence: a few words copied exactly from that day's
diary or memories, which plain code checks really are there. A line that nothing bears
out for UNSUPPORTED_FOR fades away.

The number of its own lines is capped. A model rewords the same trait many ways, and a
plain count catches every rewording, where comparing the words would miss most. The
fixation ceiling (see fixation) then keeps the few lines it holds from all being
about one thing.
"""

import logging
import sqlite3
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from hearth.remembering.fixation import LINE_CEILING, over_ceiling
from hearth.resident.identity import Identity
from hearth.storage import db_time, parse_db_time

log = logging.getLogger(__name__)

# At most this many lines of its own at a time, beside the owner's.
MAX_OWN_LINES = 3
MAX_LINE_CHARS = 160

# Evidence is a quote from the day of at least MIN_EVIDENCE_WORDS words, or, for
# writing without spaces between words such as Japanese, of at least
# MIN_EVIDENCE_CHARS such characters.
MIN_EVIDENCE_WORDS = 3
MIN_EVIDENCE_CHARS = 6
MAX_EVIDENCE_CHARS = 300

# A line of its own that nothing bears out for this long fades away.
UNSUPPORTED_FOR = timedelta(days=30)

# Quotes are compared ignoring case, spacing, the punctuation around them, and curly
# quotation marks. Letters are also compared in one standard form (NFKC), so a letter
# typed one way matches the same letter typed another, and full-width Latin letters
# and signs match ordinary ones.
_QUOTE_MARKS = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'}
)
_QUOTE_TRIM = (
    " \"'.,;:!?-"
    "\N{IDEOGRAPHIC FULL STOP}\N{IDEOGRAPHIC COMMA}"
    "\N{LEFT CORNER BRACKET}\N{RIGHT CORNER BRACKET}"
)


@dataclass(frozen=True, slots=True)
class OwnLine:
    """A line the resident wrote about itself. `id` is internal and never shown.
    `dropped_at` is when it let the line go or the line faded, if it has."""

    id: int
    text: str
    evidence: str
    formed_at: datetime
    borne_out_at: datetime
    nights: int
    dropped_at: datetime | None = None


def how_it_ended(line: OwnLine) -> str | None:
    """How a line ended: "faded" if nothing bore it out for too long, "let go" if the
    resident let it go, or None while it holds."""
    if line.dropped_at is None:
        return None
    if line.dropped_at - line.borne_out_at > UNSUPPORTED_FOR:
        return "faded"
    return "let go"


@dataclass(frozen=True, slots=True)
class ProposedLine:
    """A line from reflection, with tonight's evidence. `line_id` is the own line it
    keeps or rewords, or None for a new line."""

    text: str
    evidence: str
    line_id: int | None = None


@dataclass(frozen=True, slots=True)
class Revision:
    """What a night's reflection changed."""

    added: tuple[OwnLine, ...] = ()
    let_go: tuple[OwnLine, ...] = ()


class Character:
    def __init__(self, conn: sqlite3.Connection, identity: Identity) -> None:
        self.conn = conn
        self.identity = identity

    def own_lines(self) -> list[OwnLine]:
        """The lines of its own it holds now, oldest first."""
        return self._lines("WHERE dropped_at IS NULL")

    def history(self) -> list[OwnLine]:
        """Every line of its own it has ever held, oldest first, including those it
        let go of and those that faded."""
        return self._lines("")

    def _lines(self, where: str) -> list[OwnLine]:
        rows = self.conn.execute(
            f"""
            SELECT id, text, evidence, formed_at, borne_out_at, nights, dropped_at
            FROM character_lines {where}
            ORDER BY formed_at, id
            """
        ).fetchall()
        return [
            OwnLine(
                id=row["id"],
                text=row["text"],
                evidence=row["evidence"],
                formed_at=parse_db_time(row["formed_at"]),
                borne_out_at=parse_db_time(row["borne_out_at"]),
                nights=row["nights"],
                dropped_at=(
                    parse_db_time(row["dropped_at"]) if row["dropped_at"] else None
                ),
            )
            for row in rows
        ]

    def own_texts(self) -> list[str]:
        return [line.text for line in self.own_lines()]

    def revise(
        self,
        proposed: Sequence[ProposedLine],
        let_go: Sequence[int],
        day_texts: Sequence[str],
        at: datetime,
    ) -> Revision:
        """Apply a night's reflection: let go of the lines it named, then keep,
        reword or add each line it gave that its day bears out (`day_texts` is what it
        was shown of the day). A new line is added only while it holds fewer than
        MAX_OWN_LINES, and never one it already has, in its own lines or the owner's,
        nor one too like the lines it holds (see fixation); a line is reworded only
        within the same ceiling.
        """
        held = {line.id: line for line in self.own_lines()}
        dropped, added = [], []
        seen: set[int] = set()
        with self.conn:
            for line_id in dict.fromkeys(let_go):
                line = held.pop(line_id, None)
                if line is not None:
                    self._drop(line.id, at)
                    dropped.append(line)
            owner = [line.text for line in self.identity.lines]
            current = {line.id: line.text for line in held.values()}
            taken = {_normalized(text) for text in owner + list(current.values())}
            for item in proposed:
                text = " ".join(item.text.split())
                evidence = " ".join(item.evidence.split())
                if not (0 < len(text) <= MAX_LINE_CHARS):
                    continue
                if not borne_out_by(evidence, day_texts):
                    continue
                if item.line_id is not None:
                    if item.line_id not in held or item.line_id in seen:
                        continue
                    others = owner + [
                        t for i, t in current.items() if i != item.line_id
                    ]
                    if text != current[item.line_id] and self._crowded(text, others):
                        continue
                    seen.add(item.line_id)
                    taken.add(_normalized(text))
                    current[item.line_id] = text
                    self._bear_out(item.line_id, text, evidence, at)
                elif (
                    len(held) + len(added) < MAX_OWN_LINES
                    and _normalized(text) not in taken
                    and not self._crowded(text, owner + list(current.values()))
                ):
                    taken.add(_normalized(text))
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

    def drop_unsupported(self, at: datetime) -> list[OwnLine]:
        """Let fade every line of its own not borne out for UNSUPPORTED_FOR."""
        faded = [
            line
            for line in self.own_lines()
            if at - line.borne_out_at > UNSUPPORTED_FOR
        ]
        with self.conn:
            for line in faded:
                self._drop(line.id, at)
        return faded

    def _add(self, text: str, evidence: str, at: datetime) -> OwnLine:
        [(line_id,)] = self.conn.execute(
            """
            INSERT INTO character_lines
                (text, evidence, formed_at, updated_at, borne_out_at)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            (text, evidence, db_time(at), db_time(at), db_time(at)),
        ).fetchall()
        return OwnLine(line_id, text, evidence, at, at, nights=1)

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

    def _drop(self, line_id: int, at: datetime) -> None:
        self.conn.execute(
            "UPDATE character_lines SET dropped_at = ? WHERE id = ?",
            (db_time(at), line_id),
        )


def borne_out_by(evidence: str, texts: Sequence[str]) -> bool:
    """Whether `evidence` is a quote of at least MIN_EVIDENCE_WORDS words from one of
    the texts (or MIN_EVIDENCE_CHARS characters of writing without spaces)."""
    if len(evidence) > MAX_EVIDENCE_CHARS:
        return False
    quote = _normalized(evidence).strip(_QUOTE_TRIM)
    if not _long_enough(quote):
        return False
    return any(quote in _normalized(text) for text in texts)


def _long_enough(quote: str) -> bool:
    if len(quote.split()) >= MIN_EVIDENCE_WORDS:
        return True
    unspaced = sum(1 for c in quote if unicodedata.east_asian_width(c) in ("W", "F"))
    return unspaced >= MIN_EVIDENCE_CHARS


def _normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTE_MARKS)
    return " ".join(text.casefold().split())
