"""Gifts from visitors: food, a trinket or something to mend, left in the hollow of
the old willow by the stream. Each real day each giver is offered EACH_KIND of each
kind, made up from the day's ideas or picked from content/gifts.toml, none like what
they were offered lately. Who left a gift is kept apart from it, so an anonymous one
says no one; nothing written goes with it.
"""

import json
import random
import sqlite3
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from hearth.config import CONTENT_DIR
from hearth.errors import HearthError
from hearth.literals import literal_values
from hearth.remembering.fixation import too_close
from hearth.storage import columns, db_day, db_time, from_row, transaction
from hearth.toml_files import Entry, entries, load_toml, repeated

# The gifts to offer when the model cannot make them up.
GIFTS_FILE = CONTENT_DIR / "gifts.toml"

type GiftKind = Literal["food", "trinket", "mend"]
GIFT_KINDS: tuple[GiftKind, ...] = literal_values(GiftKind)

# How many of each kind are offered each real day.
EACH_KIND = 2
# Where every gift is left, and found: the stream, where the old willow stands.
HOLLOW_PLACE = "stream"
# How long an offering is not offered again, nor one much like it.
OFFERED_WITHIN = timedelta(days=14)
# How many examples of each kind and themes the big model thinks up each real day,
# how many each set is shown, and how long none much like them is thought up again.
IDEAS_EACH_KIND = 10
IDEA_THEMES = 20
EXAMPLES_SHOWN = 2
THEMES_SHOWN = 3
IDEAS_WITHIN = timedelta(days=7)
# Who left a gift left anonymously, as the resident knows it.
ANONYMOUS = "someone who didn't say"


def from_whom(given_by: str | None, known: Mapping[str, str]) -> str:
    """Who left a gift, as the resident knows them, from its internal key and the
    people it knows (see People.known): "Mossy"; or ANONYMOUS when it was left
    anonymously, or by someone it no longer knows."""
    if given_by is None:
        return ANONYMOUS
    return known.get(given_by, ANONYMOUS)


class GiftsError(HearthError):
    """The list of gifts (content/gifts.toml) has a mistake in it."""


@dataclass(frozen=True, slots=True)
class Gift:
    """Something that can be given: `name` as listed ("a honey cake"), `text` as
    coming across it reads, and `wrong` what is wrong with something to mend."""

    kind: GiftKind
    name: str
    text: str
    wrong: str | None = None


@dataclass(frozen=True, slots=True)
class Offering:
    """A gift offered to `giver` (an internal key, 'keeper' or a person's id) on a
    real `day`, and whether the model `made_up` it (else it is listed). `id` and
    `giver` are internal and never shown."""

    id: int
    giver: str
    day: date
    kind: GiftKind
    name: str
    text: str
    wrong: str | None
    made_up: bool


@dataclass(frozen=True, slots=True)
class GiftIdeas:
    """What the big model thought up on a real `day` for the gifts made that day:
    `examples` of each kind, by name, to show the small model what a kind can be
    (never to offer), and `themes` for it to lean toward. Never shown."""

    day: date
    examples: Mapping[GiftKind, tuple[str, ...]]
    themes: tuple[str, ...]

    def dealt(self, turn: int) -> GiftIdeas:
        """The ideas the day's set number `turn` (from 0) is shown: EXAMPLES_SHOWN of
        each kind's examples and THEMES_SHOWN themes, dealt on from where the set
        before stopped (see _dealt), so the day's first sets share none."""
        return GiftIdeas(
            day=self.day,
            examples={
                kind: _dealt(names, turn, EXAMPLES_SHOWN)
                for kind, names in self.examples.items()
            },
            themes=_dealt(self.themes, turn, THEMES_SHOWN),
        )

    def shuffled(self, rng: random.Random) -> GiftIdeas:
        """These ideas in a random order, so ideas thought up side by side, which
        are often alike, are not dealt to the same set."""
        return GiftIdeas(
            day=self.day,
            examples={
                kind: tuple(rng.sample(names, len(names)))
                for kind, names in self.examples.items()
            },
            themes=tuple(rng.sample(self.themes, len(self.themes))),
        )


def _dealt(items: Sequence[str], turn: int, each: int) -> tuple[str, ...]:
    """The `each` of `items` dealt to set number `turn`, taken in turn from where
    the set before stopped, round again from the start once they run out; all of
    them, if there are no more than `each`."""
    if len(items) <= each:
        return tuple(items)
    start = turn * each
    return tuple(items[(start + step) % len(items)] for step in range(each))


def load_gifts(path: Path) -> tuple[Gift, ...]:
    data = load_toml(path, GiftsError, missing=f"No list of gifts at {path}.")
    return parse_gifts(data)


def parse_gifts(data: Mapping[str, Any]) -> tuple[Gift, ...]:
    gifts = tuple(
        _parse_gift(entry) for entry in entries(data, "gifts", GiftsError, "gift")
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


def _parse_gift(entry: Entry) -> Gift:
    kind = entry.choice("kind", GIFT_KINDS)
    if kind != "mend" and "wrong" in entry.raw:
        raise entry.mistake("only something to mend says what is wrong with it.")
    return Gift(
        kind=kind,
        name=entry.text("name"),
        text=entry.text("text"),
        wrong=entry.text("wrong") if kind == "mend" else None,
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


# Whether an offering is one of its giver's latest day's, the only ones that may be
# left, as a condition on the offerings table.
LATEST = (
    "day = (SELECT MAX(theirs.day) FROM offerings AS theirs "
    "WHERE theirs.giver = offerings.giver)"
)


class Offerings:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def offer(
        self,
        giver: str,
        day: date,
        offered: Sequence[tuple[Gift, bool]],
        at: datetime,
    ) -> list[Offering]:
        """Offer `giver` (an internal key) gifts on a real `day`, each with whether
        it was made up, unless theirs for that day are offered already. Their
        offerings for the day, either way."""
        with transaction(self.conn):
            if not self.on(giver, day):
                self.conn.executemany(
                    """
                    INSERT INTO offerings (
                        giver, day, kind, name, text, wrong, made_up, at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            giver,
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
        return self.on(giver, day)

    def on(self, giver: str, day: date) -> list[Offering]:
        """The gifts offered to `giver` on a real `day`, in the order they were
        offered."""
        return self._select("giver = ? AND day = ?", (giver, db_day(day)))

    def givers_on(self, day: date) -> int:
        """How many givers were offered gifts on a real `day`."""
        [(count,)] = self.conn.execute(
            "SELECT COUNT(DISTINCT giver) FROM offerings WHERE day = ?",
            (db_day(day),),
        ).fetchall()
        return count

    def latest(self, giver: str) -> list[Offering]:
        """`giver`'s latest day's offerings, the ones they may leave: today's once
        they are offered, else those of the last day they were offered any."""
        return self._select(f"giver = ? AND {LATEST}", (giver,))

    def to_leave(self, offering_id: int) -> Offering | None:
        """The offering with this id, if it is one of its giver's latest day's, the
        only ones that may be left; whose it is says who may leave it."""
        chosen = self._select(f"id = ? AND {LATEST}", (offering_id,))
        return chosen[0] if chosen else None

    def left_by(self, giver: str) -> frozenset[int]:
        """The ids of `giver`'s (an internal key) latest day's offerings they have
        left, named or anonymously."""
        rows = self.conn.execute(
            f"""
            SELECT offering FROM offerings_left
            WHERE giver = ?
              AND offering IN (SELECT id FROM offerings WHERE giver = ? AND {LATEST})
            """,
            (giver, giver),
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

    def offered_lately(self, giver: str, day: date) -> list[str]:
        """The names of what `giver` was offered within OFFERED_WITHIN before a real
        `day`, not to be offered them again."""
        since = day - OFFERED_WITHIN
        offered = self._select(
            "giver = ? AND day >= ? AND day < ?", (giver, db_day(since), db_day(day))
        )
        return list(dict.fromkeys(offering.name for offering in offered))

    def _select(self, where: str, values: Sequence[Any] = ()) -> list[Offering]:
        rows = self.conn.execute(
            f"SELECT {columns(Offering)} FROM offerings WHERE {where} ORDER BY id",
            values,
        ).fetchall()
        return [from_row(Offering, row) for row in rows]

    def keep_ideas(self, ideas: GiftIdeas, at: datetime) -> GiftIdeas:
        """Keep the ideas thought up at `at` for their day, unless that day's are
        kept already. The day's ideas, either way."""
        examples = {kind: list(ideas.examples.get(kind, ())) for kind in GIFT_KINDS}
        with transaction(self.conn):
            self.conn.execute(
                """
                INSERT INTO gift_ideas (day, examples, themes, at) VALUES (?, ?, ?, ?)
                ON CONFLICT (day) DO NOTHING
                """,
                (
                    db_day(ideas.day),
                    json.dumps(examples),
                    json.dumps(list(ideas.themes)),
                    db_time(at),
                ),
            )
        kept = self.ideas_on(ideas.day)
        return kept if kept is not None else ideas

    def ideas_on(self, day: date) -> GiftIdeas | None:
        """The ideas kept for a real `day`, if any."""
        kept = self._ideas("day = ?", (db_day(day),))
        return kept[0] if kept else None

    def latest_ideas(self) -> GiftIdeas | None:
        """The ideas of the latest day any were kept for, if any."""
        kept = self._ideas("day = (SELECT MAX(day) FROM gift_ideas)")
        return kept[0] if kept else None

    def ideas_lately(self, day: date) -> list[GiftIdeas]:
        """The ideas kept for the days within IDEAS_WITHIN before a real `day`,
        newest first, not to be thought up again."""
        since = day - IDEAS_WITHIN
        return self._ideas("day >= ? AND day < ?", (db_day(since), db_day(day)))

    def _ideas(self, where: str, values: Sequence[Any] = ()) -> list[GiftIdeas]:
        rows = self.conn.execute(
            f"""
            SELECT {columns(GiftIdeas)} FROM gift_ideas WHERE {where}
            ORDER BY day DESC
            """,
            values,
        ).fetchall()
        return [_ideas_from(row) for row in rows]


def _ideas_from(row: sqlite3.Row) -> GiftIdeas:
    examples = json.loads(row["examples"])
    return from_row(
        GiftIdeas,
        row,
        examples={kind: tuple(examples.get(kind, ())) for kind in GIFT_KINDS},
    )
