"""What the resident is into: interests, on a ladder that plain code moves them along.

An interest is a thing or a topic in a word or two ("moths", "old clocks"). The
resident finds its own in nightly reflection; its identity file can give it a few to
start with, and it can let those go like any other. Each night reflection says which
interests the day fed, each with a quote from that day as evidence (as its own lines
need, see character), and which of the day's activities fed it, if one did. Code, not
the model, then places each one on the ladder from how often it has been fed lately,
each rung harder to reach than the last:

- a spark: new, and found by itself, often from something outside (a letter, a
  find, a sight); fed on SPARK_NIGHTS nights within SPARK_WITHIN, it becomes
  curious, and otherwise it goes out;
- curious: given to it to start with, or a spark fed again, or fed now and then;
- a hobby: fed on at least HOBBY_NIGHTS nights within HOBBY_WITHIN;
- mastered, the top of the ladder: a hobby once MASTERED_WORKS of its works about it
  have gone out into the world (see master), kept for good; it fades and drops in
  MASTERED_SLOWER times the time, and fed again while fading it is mastered again at
  once;
- fading: nothing has fed it for FADING_AFTER, or it was set fading because it had
  been too tired to keep it up;
- dropped: nothing has fed it for DROPPED_AFTER, or for FADED_DROPPED_AFTER since it
  was set fading.

An interest can stop doing it good: once the latest UNFULFILLING_FROM of its feeds that were measured (an activity
fed it, and how that left its mood is known, see growth) did not lift its mood on the
whole, it is unfulfilling. From then on only feeds that did lift it count (those
before still do), and it fades and drops in half the time.

At most MAX_INTERESTS are held at once; after TIRED_DAYS days of being quite tired
(the rest need at TIRED_REST or more, on average), at most TIRED_CAP are kept up, and
the weakest of the rest are set fading, a mastered one last. No word may run through too many of them (see
fixation). Nothing is deleted.
"""

import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from hearth.remembering.fixation import LINE_CEILING, over_ceiling
from hearth.resident.evidence import borne_out_by
from hearth.storage import db_time, parse_db_time, transaction
from hearth.town.clock import reflection_day
from hearth.words import one_line

MAX_INTERESTS = 5
MAX_NAME_CHARS = 40

SPARK_NIGHTS = 2
SPARK_WITHIN = timedelta(days=3)
HOBBY_NIGHTS = 5
HOBBY_WITHIN = timedelta(days=14)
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
    """An interest as it stands on a given day. `id` is internal and never shown.
    `last_fed` is the last night it was fed, if ever, and `recent_nights` how many
    nights within HOBBY_WITHIN it was fed (counting, while it is `unfulfilling`, only
    feeds since it turned that lifted its mood). `faded_on` is the day it was set
    fading for being
    too tired, if it was and nothing has fed it since, and `caught` is False while it
    is still a spark that has not been fed again. `first_fed` is the first night it
    was fed, from which a spark has SPARK_WITHIN to catch. `mastered` is whether it
    was ever mastered, which it stays, fading or not."""

    id: int
    name: str
    given: bool
    formed_at: datetime
    last_fed: date | None
    recent_nights: int
    stage: Stage
    unfulfilling: bool = False
    faded_on: date | None = None
    caught: bool = True
    first_fed: date | None = None
    mastered: bool = False


@dataclass(frozen=True, slots=True)
class ProposedInterest:
    """An interest the day fed, with the quote that shows it. `interest_id` is the
    interest it fed, or None for a new one, and `activity` the label of the day's
    activity that fed it, if one did."""

    name: str
    evidence: str
    interest_id: int | None = None
    activity: str | None = None


@dataclass(frozen=True, slots=True)
class FormerInterest:
    """Something it used to be into, and when it stopped, and whether it had
    mastered it."""

    name: str
    formed_at: datetime
    dropped_at: datetime
    mastered: bool = False


@dataclass(frozen=True, slots=True)
class InterestChanges:
    """What a night's reflection changed: interests new tonight, sparks that have
    just caught (become curious), ones that have just become hobbies, ones that have
    just become unfulfilling, and ones let go of."""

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


def describe(interest: Interest) -> str:
    """An interest as the resident is shown it, with where it stands."""
    if interest.stage == "fading":
        mastered = "mastered, " if interest.mastered else ""
        return f"{interest.name} ({mastered}fading)"
    notes = {"spark": ["a spark"], "hobby": ["a hobby"], "mastered": ["mastered"]}.get(
        interest.stage, []
    )
    if interest.unfulfilling:
        notes.append("no longer lifting you")
    return f"{interest.name} ({', '.join(notes)})" if notes else interest.name


class Interests:
    def __init__(self, conn: sqlite3.Connection, names: Collection[str] = ()) -> None:
        """`names` (the resident's own, the Keeper's) never count toward the
        fixation ceiling."""
        self.conn = conn
        self.names = names

    def active(self, day: date) -> list[Interest]:
        """The interests held now, oldest first, as they stand on `day` (a reflection
        day)."""
        rows = self.conn.execute(
            """
            SELECT id, name, given, formed_at, faded_on, mastered_at FROM interests
            WHERE dropped_at IS NULL ORDER BY formed_at, id
            """
        ).fetchall()
        return [self._as_of(row, day) for row in rows]

    def seed(self, names: Sequence[str], at: datetime) -> list[str]:
        """Give the resident interests to start with, from its identity file: each
        one it has never had, while there is room. Returns the names given."""
        given = []
        with transaction(self.conn):
            for name in names:
                words = one_line(name)
                held = self.conn.execute(
                    "SELECT COUNT(*) FROM interests WHERE dropped_at IS NULL"
                ).fetchone()[0]
                known = self.conn.execute(
                    "SELECT 1 FROM interests WHERE lower(name) = lower(?)", (words,)
                ).fetchone()
                if words and known is None and held < MAX_INTERESTS:
                    self.conn.execute(
                        "INSERT INTO interests (name, given, formed_at) VALUES (?, 1, ?)",
                        (words, db_time(at)),
                    )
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
        """Apply a night's reflection on `day`: let go of the interests it named,
        then feed each one the day bears out (`day_texts` is what it was shown of the
        day), adding new ones while there is room, and no more than `cap` that are
        not fading. `lifts` holds how much each of the day's activities lifted its
        mood, for the feeds an activity fed."""
        before = {interest.id: interest for interest in self.active(day)}
        lifts = lifts or {}
        dropped = []
        with transaction(self.conn):
            for interest_id in dict.fromkeys(let_go):
                interest = before.pop(interest_id, None)
                if interest is not None:
                    self._drop(interest.id, at)
                    dropped.append(interest)
            held = {interest.id: interest.name for interest in before.values()}
            kept_up = sum(1 for i in before.values() if i.stage != "fading")
            new_ids = []
            for item in fed:
                evidence = one_line(item.evidence)
                if not borne_out_by(evidence, day_texts):
                    continue
                lift = lifts.get(item.activity) if item.activity else None
                activity = item.activity if lift is not None else None
                if item.interest_id is not None:
                    if item.interest_id in held:
                        self._feed(item.interest_id, day, evidence, activity, lift)
                    continue
                name = one_line(item.name)
                if (
                    0 < len(name) <= MAX_NAME_CHARS
                    and len(held) < MAX_INTERESTS
                    and kept_up < cap
                    and name.lower() not in {n.lower() for n in held.values()}
                    and over_ceiling(name, held.values(), LINE_CEILING, self.names)
                    is None
                ):
                    [(interest_id,)] = self.conn.execute(
                        """
                        INSERT INTO interests (name, given, formed_at)
                        VALUES (?, 0, ?) RETURNING id
                        """,
                        (name, db_time(at)),
                    ).fetchall()
                    self._feed(interest_id, day, evidence, activity, lift)
                    held[interest_id] = name
                    kept_up += 1
                    new_ids.append(interest_id)
        after = {interest.id: interest for interest in self.active(day)}
        was = {
            interest.id: before[interest.id]
            for interest in after.values()
            if interest.id in before
        }
        return InterestChanges(
            new=tuple(after[i] for i in new_ids if i in after),
            caught=tuple(
                interest
                for interest in after.values()
                if interest.id in was
                and was[interest.id].stage == "spark"
                and interest.stage in ("curious", "hobby")
            ),
            hobbies=tuple(
                interest
                for interest in after.values()
                if interest.stage == "hobby"
                and interest.id in was
                and was[interest.id].stage != "hobby"
            ),
            unfulfilling=tuple(
                interest
                for interest in after.values()
                if interest.unfulfilling
                and interest.id in was
                and not was[interest.id].unfulfilling
            ),
            let_go=tuple(dropped),
        )

    def nights_fed(self, interest_id: int, first: date, last: date) -> set[date]:
        """The nights from `first` to `last` that fed an interest."""
        return {
            date.fromisoformat(day)
            for (day,) in self.conn.execute(
                """
                SELECT day FROM interest_feeds
                WHERE interest = ? AND day >= ? AND day <= ?
                """,
                (interest_id, first.isoformat(), last.isoformat()),
            )
        }

    def former(self, limit: int) -> list[FormerInterest]:
        """What it used to be into, the most recently dropped first."""
        rows = self.conn.execute(
            """
            SELECT name, formed_at, dropped_at, mastered_at FROM interests
            WHERE dropped_at IS NOT NULL ORDER BY dropped_at DESC, id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            FormerInterest(
                name=row["name"],
                formed_at=parse_db_time(row["formed_at"]),
                dropped_at=parse_db_time(row["dropped_at"]),
                mastered=row["mastered_at"] is not None,
            )
            for row in rows
        ]

    def master(
        self, day: date, at: datetime, works_out: Callable[[int], int]
    ) -> list[Interest]:
        """As of `day`, master every hobby with at least MASTERED_WORKS works about
        it gone out into the world, as `works_out` counts them by the interest's
        id. Returns those mastered now."""
        ready = [
            interest
            for interest in self.active(day)
            if interest.stage == "hobby" and works_out(interest.id) >= MASTERED_WORKS
        ]
        with transaction(self.conn):
            for interest in ready:
                self.conn.execute(
                    "UPDATE interests SET mastered_at = ? WHERE id = ?",
                    (db_time(at), interest.id),
                )
        mastered = {interest.id for interest in ready}
        return [interest for interest in self.active(day) if interest.id in mastered]

    def fade(self, day: date, at: datetime) -> Fadings:
        """As of `day`, put out every spark not fed again within SPARK_WITHIN, and
        drop every interest nothing has fed for DROPPED_AFTER (half that while it is
        unfulfilling) or for FADED_DROPPED_AFTER since it was set fading (each
        MASTERED_SLOWER times as long once it is mastered, see _waits)."""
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
        """Keep up at most `cap` interests on `day`, setting the weakest of the rest
        fading: sparks first, then the least fed lately, then the longest unfed, a
        mastered one last. Returns the ones set fading."""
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
            for interest in faded:
                self.conn.execute(
                    "UPDATE interests SET faded_on = ? WHERE id = ?",
                    (day.isoformat(), interest.id),
                )
        return faded

    def _as_of(self, row: sqlite3.Row, day: date) -> Interest:
        feeds = [
            (date.fromisoformat(fed["day"]), fed["lift"])
            for fed in self.conn.execute(
                """
                SELECT day, lift FROM interest_feeds WHERE interest = ? AND day <= ?
                ORDER BY day
                """,
                (row["id"], day.isoformat()),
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
        faded_on = date.fromisoformat(row["faded_on"]) if row["faded_on"] else None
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
        """Feed an interest on `day`, which also brings it back if it was set
        fading for being too tired."""
        self.conn.execute(
            """
            INSERT OR IGNORE INTO interest_feeds (interest, day, evidence, activity, lift)
            VALUES (?, ?, ?, ?, ?)
            """,
            (interest_id, day.isoformat(), evidence, activity, lift),
        )
        self.conn.execute(
            "UPDATE interests SET faded_on = NULL WHERE id = ?", (interest_id,)
        )

    def _drop(self, interest_id: int, at: datetime) -> None:
        self.conn.execute(
            "UPDATE interests SET dropped_at = ? WHERE id = ?",
            (db_time(at), interest_id),
        )


def _waits(
    unfulfilling: bool, mastered: bool
) -> tuple[timedelta, timedelta, timedelta]:
    """How long an interest waits, unfed, before it fades, and before it drops,
    and how long after it was set fading for being too tired it drops: half the
    time while it is unfulfilling, MASTERED_SLOWER times the time once mastered."""
    if unfulfilling:
        fading, dropped = UNFULFILLING_FADING_AFTER, UNFULFILLING_DROPPED_AFTER
    else:
        fading, dropped = FADING_AFTER, DROPPED_AFTER
    slower = MASTERED_SLOWER if mastered else 1
    return fading * slower, dropped * slower, FADED_DROPPED_AFTER * slower


def _quiet_from(last_fed: date | None, formed_at: datetime) -> date:
    """The day since which nothing has fed an interest: the night it was last fed,
    or else the town day it formed on (days begin at 4 am), from which its quiet
    time counts until something feeds it."""
    return last_fed or reflection_day(formed_at)
