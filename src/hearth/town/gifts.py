"""Gifts from visitors: food, a trinket or something to mend, left in the hollow of
the old willow by the stream.

Each real day, EACH_KIND of each kind are offered, the same for everyone: made up by
the small model (see thinking.offering), or picked from content/gifts.toml when it
cannot be asked, none like what was offered within OFFERED_WITHIN when that can be
helped. Leaving one of the latest day's offerings, by name or anonymously, makes a
gift in finds (see Finds.leave_gift): it waits in the hollow until the resident
takes it out, and is held as anything it finds is. Each giver leaves each offering
once: who left which is kept apart from the gift (see Offerings.mark_left), so a
gift left anonymously still says no one. Food is washed in the stream and eaten, or
turned down; a trinket is kept in its collection, or turned down; and something to
mend may go to the workshop's shelf of half-mended things too.

A gift is only a gift: nothing written goes with it, so the resident knows only who
left it, or that it was left anonymously.
"""

import random
import sqlite3
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from hearth.config import CONTENT_DIR
from hearth.storage import db_day, db_time, parse_db_day, transaction
from hearth.toml_files import choice, entry_list, load_toml, repeated, text
from hearth.town.happenings import too_close

# The gifts to offer when the model cannot make them up.
GIFTS_FILE = CONTENT_DIR / "gifts.toml"

type GiftKind = Literal["food", "trinket", "mend"]
GIFT_KINDS: tuple[GiftKind, ...] = ("food", "trinket", "mend")

# How many of each kind are offered each real day.
EACH_KIND = 2
# Where every gift is left, and found: the stream, where the old willow stands.
HOLLOW_PLACE = "stream"
# How long an offering is not offered again, nor one much like it.
OFFERED_WITHIN = timedelta(days=14)
# Who left a gift left anonymously, as the resident knows it.
ANONYMOUS = "someone who didn't say"


def from_whom(given_by: str | None, known: Mapping[str, str]) -> str:
    """Who left a gift, as the resident knows them, from its internal key and the
    people it knows (see People.known): "Mossy"; or ANONYMOUS when it was left
    anonymously, or by someone it no longer knows."""
    if given_by is None:
        return ANONYMOUS
    return known.get(given_by, ANONYMOUS)


class GiftsError(Exception):
    """The list of gifts (content/gifts.toml) has a mistake in it."""


@dataclass(frozen=True, slots=True)
class Gift:
    """Something that can be given, listed or made up: `name` is how it is listed
    ("a honey cake"), `text` how coming across it reads ("a honey cake wrapped in a
    fig leaf"), and `wrong` what is wrong with something to mend ("its key will not
    turn"), as a broken find's is."""

    kind: GiftKind
    name: str
    text: str
    wrong: str | None = None


@dataclass(frozen=True, slots=True)
class Offering:
    """A gift offered on a real `day`, and whether the model `made_up` it (else it
    is listed). `id` is internal and never shown."""

    id: int
    day: date
    kind: GiftKind
    name: str
    text: str
    wrong: str | None
    made_up: bool


def load_gifts(path: Path) -> tuple[Gift, ...]:
    data = load_toml(path, GiftsError, missing=f"No list of gifts at {path}.")
    return parse_gifts(data)


def parse_gifts(data: Mapping[str, Any]) -> tuple[Gift, ...]:
    raw_gifts = entry_list(data, "gifts", GiftsError)
    gifts = tuple(
        _parse_gift(raw, f"gift {number}")
        for number, raw in enumerate(raw_gifts, start=1)
    )
    shared = repeated(gift.name for gift in gifts)
    if shared:
        raise GiftsError(f"These gifts share a name: {shared}.")
    few = [
        kind for kind in GIFT_KINDS if sum(g.kind == kind for g in gifts) < EACH_KIND
    ]
    if few:
        raise GiftsError(
            f"Each kind needs at least {EACH_KIND} gifts listed; these have fewer: "
            f"{few}."
        )
    return gifts


def _parse_gift(raw: Any, where: str) -> Gift:
    if not isinstance(raw, Mapping):
        raise GiftsError(f"In {where}: a gift must be a table.")
    kind = choice(raw, "kind", where, GiftsError, GIFT_KINDS)
    if kind != "mend" and "wrong" in raw:
        raise GiftsError(
            f"In {where}, only something to mend says what is wrong with it."
        )
    return Gift(
        kind=kind,
        name=text(raw, "name", where, GiftsError),
        text=text(raw, "text", where, GiftsError),
        wrong=text(raw, "wrong", where, GiftsError) if kind == "mend" else None,
    )


def pick_listed(
    gifts: Sequence[Gift],
    kind: GiftKind,
    count: int,
    avoid: Sequence[str],
    rng: random.Random,
    taken: Collection[str] = (),
) -> list[Gift]:
    """`count` listed gifts of `kind`, none like the names to `avoid` when that can
    be helped, and never one named as one `taken` already (the day's, as no two of
    a day's gifts share a name); fewer only if fewer of that kind are left."""
    of_kind = [gift for gift in gifts if gift.kind == kind and gift.name not in taken]
    fresh = [gift for gift in of_kind if not too_close(gift.name, avoid)]
    picked = rng.sample(fresh, min(count, len(fresh)))
    rest = [gift for gift in of_kind if gift not in picked]
    return picked + rng.sample(rest, min(count - len(picked), len(rest)))


# An offering's columns, as _offering_from reads them.
OFFERING_COLUMNS = "id, day, kind, name, text, wrong, made_up"


def _offering_from(row: sqlite3.Row) -> Offering:
    return Offering(
        id=row["id"],
        day=parse_db_day(row["day"]),
        kind=row["kind"],
        name=row["name"],
        text=row["text"],
        wrong=row["wrong"],
        made_up=bool(row["made_up"]),
    )


class Offerings:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def offer(
        self, day: date, offered: Sequence[tuple[Gift, bool]], at: datetime
    ) -> list[Offering]:
        """Offer gifts on a real `day`, each with whether it was made up, unless
        that day's are offered already. The day's offerings, either way."""
        with transaction(self.conn):
            if not self.on(day):
                self.conn.executemany(
                    """
                    INSERT INTO offerings (day, kind, name, text, wrong, made_up, at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            db_day(day),
                            gift.kind,
                            gift.name,
                            gift.text,
                            gift.wrong,
                            int(made_up),
                            db_time(at),
                        )
                        for gift, made_up in offered
                    ],
                )
        return self.on(day)

    def on(self, day: date) -> list[Offering]:
        """The gifts offered on a real `day`, in the order they were offered."""
        return self._select("day = ?", (db_day(day),))

    def latest(self) -> list[Offering]:
        """The latest day's offerings, the ones that may be left: today's once they
        are offered, else the day before's."""
        return self._select("day = (SELECT MAX(day) FROM offerings)")

    def to_leave(self, offering_id: int) -> Offering | None:
        """The offering with this id, if it is one of the latest day's, the only
        ones that may be left."""
        chosen = [o for o in self.latest() if o.id == offering_id]
        return chosen[0] if chosen else None

    def left_by(self, giver: str) -> frozenset[int]:
        """The ids of the latest day's offerings `giver` (an internal key) has left,
        named or anonymously."""
        rows = self.conn.execute(
            """
            SELECT offering FROM offerings_left
            WHERE giver = ?
              AND offering IN (
                  SELECT id FROM offerings
                  WHERE day = (SELECT MAX(day) FROM offerings)
              )
            """,
            (giver,),
        ).fetchall()
        return frozenset(row["offering"] for row in rows)

    def mark_left(self, offering: Offering, giver: str, at: datetime) -> bool:
        """Note that `giver` (an internal key) left `offering` at `at`, whether by
        name or anonymously; False, noting nothing, if they had left it already."""
        with transaction(self.conn):
            cursor = self.conn.execute(
                """
                INSERT INTO offerings_left (offering, giver, at) VALUES (?, ?, ?)
                ON CONFLICT DO NOTHING
                """,
                (offering.id, giver, db_time(at)),
            )
        return cursor.rowcount == 1

    def offered_lately(self, day: date) -> list[str]:
        """The names of what was offered within OFFERED_WITHIN before a real `day`,
        not to be offered again."""
        since = day - OFFERED_WITHIN
        offered = self._select("day >= ? AND day < ?", (db_day(since), db_day(day)))
        return list(dict.fromkeys(offering.name for offering in offered))

    def _select(self, where: str, values: Sequence[Any] = ()) -> list[Offering]:
        rows = self.conn.execute(
            f"SELECT {OFFERING_COLUMNS} FROM offerings WHERE {where} ORDER BY id",
            values,
        ).fetchall()
        return [_offering_from(row) for row in rows]
