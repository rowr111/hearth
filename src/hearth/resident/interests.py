"""What the resident is into ("moths", "old clocks"), moved by its feeds from a spark
to curious, a hobby and mastered, or to fading and dropped. Feeds that do not lift its
mood stop counting; at most MAX_INTERESTS are held, and none is deleted.
"""

import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from hearth.remembering.fixation import LINE_CEILING, over_ceiling
from hearth.resident.evidence import quoted, same_words
from hearth.storage import (
    columns,
    db_day,
    db_time,
    exists,
    from_row,
    how_many,
    parse_db_day,
    parse_db_time,
    transaction,
)
from hearth.town.clock import reflection_day
from hearth.words import line_within, one_line

MAX_INTERESTS = 5
MAX_NAME_CHARS = 40

# A spark catches if fed on SPARK_NIGHTS nights within SPARK_WITHIN, else it goes out.
SPARK_NIGHTS = 2
SPARK_WITHIN = timedelta(days=3)
# A hobby is fed on HOBBY_NIGHTS nights within HOBBY_WITHIN.
HOBBY_NIGHTS = 5
HOBBY_WITHIN = timedelta(days=14)
# Unfed this long, it fades, and then it drops.
FADING_AFTER = timedelta(days=7)
DROPPED_AFTER = timedelta(days=30)

# When unfulfilling, it fades and drops in half the time.
UNFULFILLING_FROM = 3
UNFULFILLING_FADING_AFTER = timedelta(days=3)
UNFULFILLING_DROPPED_AFTER = timedelta(days=14)

# Tired for days, it keeps up fewer; one set fading for that drops unless fed soon.
TIRED_DAYS = 3
TIRED_REST = 0.6
TIRED_CAP = 3
FADED_DROPPED_AFTER = timedelta(days=7)

# A hobby is mastered once this many of its works about it have gone out into the
# world; mastered, it fades and drops in this many times the time.
MASTERED_WORKS = 3
MASTERED_SLOWER = 2

type Stage = Literal["spark", "curious", "hobby", "mastered", "fading"]


@dataclass(frozen=True, slots=True)
class Interest:
    """An interest on a given day."""

    # Internal, never shown.
    id: int
    name: str
    given: bool
    formed_at: datetime
    last_fed: date | None
    # Nights fed within HOBBY_WITHIN (lifting feeds only, while unfulfilling).
    recent_nights: int
    stage: Stage
    unfulfilling: bool = False
    # The night it was set fading, tired, and unfed since.
    faded_on: date | None = None
    # False for a spark not fed again.
    caught: bool = True
    # A spark has SPARK_WITHIN from then to catch.
    first_fed: date | None = None
    mastered: bool = False

    def describe(self) -> str:
        """The interest as the resident is shown it, with where it stands."""
        if self.stage == "fading":
            mastered = "mastered, " if self.mastered else ""
            return f"{self.name} ({mastered}fading)"
        notes = {
            "spark": ["a spark"],
            "hobby": ["a hobby"],
            "mastered": ["mastered"],
        }.get(self.stage, [])
        if self.unfulfilling:
            notes.append("no longer lifting you")
        return f"{self.name} ({', '.join(notes)})" if notes else self.name


@dataclass(frozen=True, slots=True)
class ProposedInterest:
    """An interest the day fed, with its quote; `interest_id` is None for a new one, and
    `activity` is the label of the activity that fed it, if any."""

    name: str
    evidence: str
    interest_id: int | None = None
    activity: str | None = None


@dataclass(frozen=True, slots=True)
class FormerInterest:
    """Something it used to be into."""

    name: str
    formed_at: datetime
    dropped_at: datetime
    mastered: bool = False


@dataclass(frozen=True, slots=True)
class InterestChanges:
    """What a night's reflection changed; `caught` are sparks just become curious."""

    new: tuple[Interest, ...] = ()
    caught: tuple[Interest, ...] = ()
    hobbies: tuple[Interest, ...] = ()
    unfulfilling: tuple[Interest, ...] = ()
    let_go: tuple[Interest, ...] = ()


@dataclass(frozen=True, slots=True)
class Fadings:
    """What a night's fading took away: interests dropped, and sparks gone out."""

    dropped: tuple[Interest, ...] = ()
    went_out: tuple[Interest, ...] = ()


class Interests:
    def __init__(self, conn: sqlite3.Connection, names: Collection[str] = ()) -> None:
        """`names` (its own, the Keeper's) never count toward the fixation ceiling."""
        self.conn = conn
        self.names = names

    def active(self, day: date) -> list[Interest]:
        """The interests held, oldest first, as they stand on reflection day `day`."""
        rows = self.conn.execute(
            """
            SELECT id, name, given, formed_at, faded_on, mastered_at FROM interests
            WHERE dropped_at IS NULL ORDER BY formed_at, id
            """
        ).fetchall()
        return [self._as_of(row, day) for row in rows]

    def seed(self, names: Sequence[str], at: datetime) -> list[str]:
        """Give it starting interests it never had, while there is room: those given."""
        given = []
        with transaction(self.conn):
            for name in names:
                words = one_line(name)
                held = how_many(self.conn, "interests", "dropped_at IS NULL")
                known = exists(
                    self.conn, "interests", "lower(name) = lower(?)", (words,)
                )
                if words and not known and held < MAX_INTERESTS:
                    self._add(words, at, given=True)
                    given.append(words)
        return given

    def revise(
        self,
        fed: Sequence[ProposedInterest],
        let_go: Sequence[int],
        day_texts: Sequence[str],
        day: date,
        at: datetime,
        cap: int = MAX_INTERESTS,
        lifts: Mapping[str, float] | None = None,
    ) -> InterestChanges:
        """Let go of those named, then feed each `day_texts` bears out, adding new ones
        within room and `cap`; `lifts` is how much each activity lifted its mood."""
        before = {interest.id: interest for interest in self.active(day)}
        lifts = lifts or {}
        with transaction(self.conn):
            dropped = [before.pop(i) for i in dict.fromkeys(let_go) if i in before]
            for interest in dropped:
                self._drop(interest.id, at)
            held = {interest.id: interest.name for interest in before.values()}
            kept_up = sum(1 for i in before.values() if i.stage != "fading")
            new_ids = []
            for item in fed:
                evidence = quoted(item.evidence, day_texts)
                if evidence is None:
                    continue
                lift = lifts.get(item.activity) if item.activity else None
                activity = item.activity if lift is not None else None
                if item.interest_id is not None:
                    if item.interest_id in held:
                        self._feed(item.interest_id, day, evidence, activity, lift)
                    continue
                name = line_within(item.name, MAX_NAME_CHARS)
                if name is not None and kept_up < cap and self._may_add(name, held):
                    interest_id = self._add(name, at)
                    self._feed(interest_id, day, evidence, activity, lift)
                    held[interest_id] = name
                    kept_up += 1
                    new_ids.append(interest_id)
        after = {interest.id: interest for interest in self.active(day)}
        return _changed(before, after, new_ids, dropped)

    def nights_fed(self, interest_id: int, first: date, last: date) -> set[date]:
        """The nights from `first` to `last` that fed an interest."""
        return {
            parse_db_day(day)
            for (day,) in self.conn.execute(
                """
                SELECT day FROM interest_feeds
                WHERE interest = ? AND day >= ? AND day <= ?
                """,
                (interest_id, db_day(first), db_day(last)),
            )
        }

    def former(self, limit: int) -> list[FormerInterest]:
        """What it used to be into, the most recently dropped first."""
        rows = self.conn.execute(
            f"""
            SELECT {columns(FormerInterest, leave_out={"mastered"})},
                mastered_at IS NOT NULL AS mastered
            FROM interests
            WHERE dropped_at IS NOT NULL ORDER BY dropped_at DESC, id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [from_row(FormerInterest, row) for row in rows]

    def master(
        self, day: date, at: datetime, works_out: Callable[[int], int]
    ) -> list[Interest]:
        """Master each hobby with MASTERED_WORKS works gone out: those mastered now."""
        ready = [
            interest
            for interest in self.active(day)
            if interest.stage == "hobby" and works_out(interest.id) >= MASTERED_WORKS
        ]
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE interests SET mastered_at = ? WHERE id = ?",
                [(db_time(at), interest.id) for interest in ready],
            )
        mastered = {interest.id for interest in ready}
        return [interest for interest in self.active(day) if interest.id in mastered]

    def fade(self, day: date, at: datetime) -> Fadings:
        """Put out sparks not caught within SPARK_WITHIN, and drop those unfed too long
        (as _waits says)."""
        dropped, went_out = [], []
        for interest in self.active(day):
            if not interest.caught:
                # A spark has SPARK_WITHIN from its first feed to catch, however
                # often it is fed in the meantime.
                first = interest.first_fed or self._quiet_since(interest)
                if day - first >= SPARK_WITHIN:
                    went_out.append(interest)
                continue
            quiet = day - self._quiet_since(interest)
            _, gone_after, faded_gone_after = _waits(
                interest.unfulfilling, interest.mastered
            )
            faded_long = (
                interest.faded_on is not None
                and day - interest.faded_on >= faded_gone_after
            )
            if quiet >= gone_after or faded_long:
                dropped.append(interest)
        with transaction(self.conn):
            for interest in dropped + went_out:
                self._drop(interest.id, at)
        return Fadings(dropped=tuple(dropped), went_out=tuple(went_out))

    def hold_to(self, cap: int, day: date) -> list[Interest]:
        """Keep up at most `cap`, setting the weakest fading: those set fading."""
        kept_up = [i for i in self.active(day) if i.stage != "fading"]
        weakest_first = sorted(
            kept_up,
            key=lambda i: (
                i.mastered,
                i.caught,
                i.recent_nights,
                self._quiet_since(i),
            ),
        )
        faded = weakest_first[: max(0, len(kept_up) - cap)]
        with transaction(self.conn):
            self.conn.executemany(
                "UPDATE interests SET faded_on = ? WHERE id = ?",
                [(db_day(day), interest.id) for interest in faded],
            )
        return faded

    def _as_of(self, row: sqlite3.Row, day: date) -> Interest:
        feeds = [
            (parse_db_day(fed["day"]), fed["lift"])
            for fed in self.conn.execute(
                """
                SELECT day, lift FROM interest_feeds WHERE interest = ? AND day <= ?
                ORDER BY day
                """,
                (row["id"], db_day(day)),
            )
        ]
        # Unfulfilling: its latest measured feeds did not lift it on the whole, so
        # only feeds that did lift it count from then on.
        latest = [(fed_day, lift) for fed_day, lift in feeds if lift is not None][
            -UNFULFILLING_FROM:
        ]
        unfulfilling = (
            len(latest) == UNFULFILLING_FROM and sum(lift for _, lift in latest) <= 0
        )
        # From then on: the feeds before the first of those still count.
        since = latest[0][0] if unfulfilling else None
        counted = [
            fed_day
            for fed_day, lift in feeds
            if since is None or fed_day < since or (lift is not None and lift > 0)
        ]
        last_fed = max(counted) if counted else None
        recent = sum(1 for fed_day in counted if day - fed_day < HOBBY_WITHIN)
        caught = bool(row["given"]) or (
            sum(1 for fed_day, _ in feeds if fed_day - feeds[0][0] < SPARK_WITHIN)
            >= SPARK_NIGHTS
        )
        formed_at = parse_db_time(row["formed_at"])
        faded_on = parse_db_day(row["faded_on"]) if row["faded_on"] else None
        mastered = row["mastered_at"] is not None
        quiet_since = _quiet_from(last_fed, formed_at)
        fading_after, _, _ = _waits(unfulfilling, mastered)
        if faded_on is not None or day - quiet_since >= fading_after:
            stage: Stage = "fading"
        elif mastered:
            # Fed again while fading, it is mastered again at once.
            stage = "mastered"
        elif not caught:
            stage = "spark"
        elif recent >= HOBBY_NIGHTS:
            stage = "hobby"
        else:
            stage = "curious"
        return Interest(
            id=row["id"],
            name=row["name"],
            given=bool(row["given"]),
            formed_at=formed_at,
            last_fed=last_fed,
            recent_nights=recent,
            stage=stage,
            unfulfilling=unfulfilling,
            faded_on=faded_on,
            caught=caught,
            first_fed=feeds[0][0] if feeds else None,
            mastered=mastered,
        )

    def _quiet_since(self, interest: Interest) -> date:
        """The day since which nothing has fed it: when it was last fed, or formed."""
        return _quiet_from(interest.last_fed, interest.formed_at)

    def _feed(
        self,
        interest_id: int,
        day: date,
        evidence: str,
        activity: str | None = None,
        lift: float | None = None,
    ) -> None:
        """Feed an interest on `day`, bringing it back if set fading when tired."""
        self.conn.execute(
            """
            INSERT OR IGNORE INTO interest_feeds (interest, day, evidence, activity, lift)
            VALUES (?, ?, ?, ?, ?)
            """,
            (interest_id, db_day(day), evidence, activity, lift),
        )
        self.conn.execute(
            "UPDATE interests SET faded_on = NULL WHERE id = ?", (interest_id,)
        )

    def _may_add(self, name: str, held: Mapping[int, str]) -> bool:
        """Whether there is room for `name`, new words, under LINE_CEILING."""
        return (
            len(held) < MAX_INTERESTS
            and not any(same_words(name, other) for other in held.values())
            and over_ceiling(name, held.values(), LINE_CEILING, self.names) is None
        )

    def _add(self, name: str, at: datetime, given: bool = False) -> int:
        [(interest_id,)] = self.conn.execute(
            """
            INSERT INTO interests (name, given, formed_at)
            VALUES (?, ?, ?) RETURNING id
            """,
            (name, given, db_time(at)),
        ).fetchall()
        return interest_id

    def _drop(self, interest_id: int, at: datetime) -> None:
        self.conn.execute(
            "UPDATE interests SET dropped_at = ? WHERE id = ?",
            (db_time(at), interest_id),
        )


def _changed(
    before: Mapping[int, Interest],
    after: Mapping[int, Interest],
    new_ids: Sequence[int],
    dropped: Sequence[Interest],
) -> InterestChanges:
    """What a night changed, from the interests held `before` and `after` it."""
    pairs = [(before[now.id], now) for now in after.values() if now.id in before]
    return InterestChanges(
        new=tuple(after[i] for i in new_ids if i in after),
        caught=tuple(
            now
            for was, now in pairs
            if was.stage == "spark" and now.stage in ("curious", "hobby")
        ),
        hobbies=tuple(
            now for was, now in pairs if was.stage != "hobby" and now.stage == "hobby"
        ),
        unfulfilling=tuple(
            now for was, now in pairs if now.unfulfilling and not was.unfulfilling
        ),
        let_go=tuple(dropped),
    )


def _waits(
    unfulfilling: bool, mastered: bool
) -> tuple[timedelta, timedelta, timedelta]:
    """How long an unfed interest waits to fade, to drop, and to drop once set fading
    when tired; shorter while unfulfilling, MASTERED_SLOWER times longer mastered."""
    if unfulfilling:
        fading, dropped = UNFULFILLING_FADING_AFTER, UNFULFILLING_DROPPED_AFTER
    else:
        fading, dropped = FADING_AFTER, DROPPED_AFTER
    slower = MASTERED_SLOWER if mastered else 1
    return fading * slower, dropped * slower, FADED_DROPPED_AFTER * slower


def _quiet_from(last_fed: date | None, formed_at: datetime) -> date:
    """The day its quiet time counts from: the night it was last fed, or else the town
    day it formed on (days begin at 4 am)."""
    return last_fed or reflection_day(formed_at)
