"""Know-how: what the resident has worked out about doing each of its crafts well.

Each night, for each craft it practiced that day, reflection may add a tip to a short
list, reword one, or drop one that turned out wrong (see reflection). Every new or
reworded tip needs evidence quoted from the day, as its own lines do (see character),
usually from what it noted after practicing, and no one idea may fill a craft's list
(see fixation). Coming back to a craft after it went rusty (see practice) makes a few
tips hazy; each go after that brings one back.
"""

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from hearth.remembering.fixation import LINE_CEILING, over_ceiling
from hearth.resident.evidence import borne_out_by
from hearth.storage import db_time, parse_db_time, transaction
from hearth.words import one_line

# At most this many tips per craft, each at most MAX_TIP_CHARS long. A rusty return
# makes HAZY_ON_RETURN of them hazy.
MAX_PER_CRAFT = 6
MAX_TIP_CHARS = 160
HAZY_ON_RETURN = 2


@dataclass(frozen=True, slots=True)
class Tip:
    """One thing it has worked out about a craft. `id` is internal and never shown."""

    id: int
    craft: str
    text: str
    evidence: str
    formed_at: datetime
    hazy: bool = False

    def describe(self) -> str:
        return f"{self.text} (hazy)" if self.hazy else self.text


@dataclass(frozen=True, slots=True)
class ProposedTip:
    """A tip reflection gives: new when `tip_id` is None, otherwise a rewording of
    that tip, or, with `drop`, letting it go."""

    craft: str
    text: str
    evidence: str
    tip_id: int | None = None
    drop: bool = False


@dataclass(frozen=True, slots=True)
class TipChanges:
    added: tuple[Tip, ...] = ()
    reworded: tuple[Tip, ...] = ()
    dropped: tuple[Tip, ...] = ()


class KnowHow:
    def __init__(self, conn: sqlite3.Connection, names: Collection[str] = ()) -> None:
        """`names` (the resident's own, the owner's) never count toward the ceiling
        on one idea."""
        self.conn = conn
        self.names = names

    def tips(self, craft: str) -> list[Tip]:
        """A craft's tips, the earliest first."""
        rows = self.conn.execute(
            """
            SELECT id, craft, text, evidence, formed_at, hazy FROM know_how
            WHERE craft = ? AND dropped_at IS NULL ORDER BY formed_at, id
            """,
            (craft,),
        ).fetchall()
        return [_tip(row) for row in rows]

    def described(self, craft: str) -> list[str]:
        """A craft's tips in words, hazy ones marked."""
        return [tip.describe() for tip in self.tips(craft)]

    def revise(
        self, proposed: Sequence[ProposedTip], day_texts: Sequence[str], at: datetime
    ) -> TipChanges:
        """Take in a night's tips: new ones while there is room, rewordings and
        drops of tips the craft has. A new or reworded tip needs plain words of a
        sensible length, evidence from the day (`day_texts`), and no idea already
        filling the craft's list. All at once: a failure partway takes in none of
        them."""
        added: list[Tip] = []
        reworded: list[Tip] = []
        dropped: list[Tip] = []
        # The tips reworded or dropped tonight: one change a night each.
        changed_tonight: set[int] = set()
        with transaction(self.conn):
            for item in proposed:
                held = {tip.id: tip for tip in self.tips(item.craft)}
                if item.tip_id is not None and (
                    item.tip_id not in held or item.tip_id in changed_tonight
                ):
                    continue
                if item.drop and item.tip_id is not None:
                    self._drop(item.tip_id, at)
                    dropped.append(held[item.tip_id])
                    changed_tonight.add(item.tip_id)
                    continue
                text = one_line(item.text)
                evidence = one_line(item.evidence)
                others = [t.text for tid, t in held.items() if tid != item.tip_id]
                if (
                    not 0 < len(text) <= MAX_TIP_CHARS
                    or not borne_out_by(evidence, day_texts)
                    or over_ceiling(text, others, LINE_CEILING, self.names) is not None
                ):
                    continue
                if item.tip_id is None:
                    if len(held) >= MAX_PER_CRAFT:
                        continue
                    added.append(self._add(item.craft, text, evidence, at))
                else:
                    reworded.append(self._reword(held[item.tip_id], text, evidence, at))
                    changed_tonight.add(item.tip_id)
        return TipChanges(
            added=tuple(added), reworded=tuple(reworded), dropped=tuple(dropped)
        )

    def go_hazy(self, craft: str, count: int = HAZY_ON_RETURN) -> list[Tip]:
        """After a rusty return, make up to `count` clear tips hazy, the earliest
        learned first. Returns them."""
        clear = [tip for tip in self.tips(craft) if not tip.hazy][:count]
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE know_how SET hazy = 1 WHERE id = ?",
                [(tip.id,) for tip in clear],
            )
        return clear

    def clear_one(self, craft: str) -> Tip | None:
        """A go brings back one hazy tip, the earliest. Returns it, if any."""
        hazy = [tip for tip in self.tips(craft) if tip.hazy]
        if not hazy:
            return None
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE know_how SET hazy = 0 WHERE id = ?", (hazy[0].id,)
            )
        return hazy[0]

    def _add(self, craft: str, text: str, evidence: str, at: datetime) -> Tip:
        with transaction(self.conn):
            [(tip_id,)] = self.conn.execute(
                """
                INSERT INTO know_how (craft, text, evidence, formed_at, updated_at)
                VALUES (?, ?, ?, ?, ?) RETURNING id
                """,
                (craft, text, evidence, db_time(at), db_time(at)),
            ).fetchall()
        return Tip(tip_id, craft, text, evidence, at)

    def _reword(self, tip: Tip, text: str, evidence: str, at: datetime) -> Tip:
        with transaction(self.conn):
            self.conn.execute(
                """
                UPDATE know_how SET text = ?, evidence = ?, updated_at = ?, hazy = 0
                WHERE id = ?
                """,
                (text, evidence, db_time(at), tip.id),
            )
        return Tip(tip.id, tip.craft, text, evidence, tip.formed_at)

    def _drop(self, tip_id: int, at: datetime) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE know_how SET dropped_at = ? WHERE id = ?", (db_time(at), tip_id)
            )


def _tip(row: sqlite3.Row) -> Tip:
    return Tip(
        id=row["id"],
        craft=row["craft"],
        text=row["text"],
        evidence=row["evidence"],
        formed_at=parse_db_time(row["formed_at"]),
        hazy=bool(row["hazy"]),
    )
