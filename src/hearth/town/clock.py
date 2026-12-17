"""World time: stored in UTC, shown in local time, and asked of a clock so tests can
move it by hand. The town keeps its own time, faster than real time so visitors find
the resident awake, standing still while hearth is stopped (see TownClock). A few
things keep real time: the allowance's day, the weather and times shown to the owner.
"""

from abc import ABC, abstractmethod
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Self

# A reflection day runs 4 am to 4 am, so a late night still looks back on that day.
DAY_STARTS_AT = timedelta(hours=4)


class Clock(ABC):
    """Where the time comes from: real time, unless it is the town's (see TownClock),
    so a moment is the same in the town and in real time."""

    @abstractmethod
    def now(self) -> datetime:
        """The current moment, as an aware datetime in UTC."""

    @property
    def real(self) -> Clock:
        """The real clock behind this one: itself, unless it is the town's."""
        return self

    @property
    def pace(self) -> float:
        """How many times as fast as real time it runs now."""
        return 1.0

    def real_of(self, town: datetime) -> datetime:
        """The real moment a town moment was."""
        return town

    def town_of(self, real: datetime) -> datetime:
        """The town's time at a real moment."""
        return real


def same_moment(moment: datetime) -> datetime:
    """A town moment as its real moment, as a clock that keeps real time has it."""
    return moment


class SystemClock(Clock):
    """Real time."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class ManualClock(Clock):
    """A clock that only moves when told to, for tests."""

    def __init__(self, start: datetime) -> None:
        if start.tzinfo is None:
            raise ValueError("ManualClock needs an aware datetime")
        self._now = start.astimezone(UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        if delta < timedelta(0):
            raise ValueError("time only moves forward")
        self._now += delta


# The town's first day, never shown, and its dawn each day, town time: sleep ends
# then if not before. (Its days begin at 4 am: DAY_STARTS_AT.)
TOWN_FIRST_DAY = date(2000, 1, 1)
TOWN_DAWN = time(7, 30)
# Days in the town's year; day 1 of each year after the first is its birthday.
YEAR_DAYS = 365


@dataclass(frozen=True, slots=True)
class Pace:
    """From `real` on, the town ran `pace` times as fast as real time, from `town`."""

    real: datetime
    town: datetime
    pace: float

    def to_json(self) -> dict[str, Any]:
        return {
            "real": self.real.isoformat(),
            "town": self.town.isoformat(),
            "pace": self.pace,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        return cls(
            datetime.fromisoformat(data["real"]),
            datetime.fromisoformat(data["town"]),
            float(data["pace"]),
        )


class TownClock(Clock):
    """The town's time: real time run faster, at the owner's pace, never jumping at
    a change of pace and standing still while hearth is stopped (see carry_on)."""

    def __init__(self, real: Clock, paces: Sequence[Pace]) -> None:
        if not paces:
            raise ValueError("A town clock needs at least one pace.")
        self._real = real
        self.paces = tuple(paces)
        # When each pace began, in real and in town time, in order, to search.
        self._reals = [pace.real for pace in self.paces]
        self._towns = [pace.town for pace in self.paces]

    @classmethod
    def carry_on(
        cls,
        real: Clock,
        pace: float,
        paces: Sequence[Pace] = (),
        stopped_at: datetime | None = None,
    ) -> Self:
        """The town clock from its saved paces, going on at `pace` from now (from dawn
        on day 1 if it never ran), and from `stopped_at`, when it last stopped, if
        saved, so no town time passes while stopped."""
        now = real.now()
        if not paces:
            first = datetime.combine(TOWN_FIRST_DAY, TOWN_DAWN).astimezone()
            return cls(real, [Pace(now, first.astimezone(UTC), pace)])
        clock = cls(real, paces)
        if stopped_at is not None and stopped_at < clock.now():
            return cls(real, [*paces, Pace(now, stopped_at, pace)])
        if paces[-1].pace != pace:
            clock = cls(real, [*paces, Pace(now, clock.now(), pace)])
        return clock

    @property
    def real(self) -> Clock:
        return self._real

    @property
    def pace(self) -> float:
        return self.paces[-1].pace

    def now(self) -> datetime:
        return self.town_of(self._real.now())

    def town_of(self, real: datetime) -> datetime:
        """The town's time at a real moment (while stopped, the time it stopped at)."""
        at = max(0, bisect_right(self._reals, real) - 1)
        pace = self.paces[at]
        town = pace.town + (real - pace.real) * pace.pace
        if at + 1 < len(self.paces):
            town = min(town, self.paces[at + 1].town)
        return town

    def real_of(self, town: datetime) -> datetime:
        """The real moment the town's time was `town`."""
        pace = self.paces[max(0, bisect_right(self._towns, town) - 1)]
        return pace.real + (town - pace.town) / pace.pace


def day_number(moment: datetime) -> int:
    """Which town day a moment belongs to: 1 for the first (days begin at 4 am)."""
    return (reflection_day(moment) - TOWN_FIRST_DAY).days + 1


def day_of(day: date) -> int:
    """The number of one of the town's days, given as its date."""
    return (day - TOWN_FIRST_DAY).days + 1


def date_of(number: int) -> date:
    """One of the town's days, given by its number, as its date (see day_of)."""
    return TOWN_FIRST_DAY + timedelta(days=number - 1)


def a_year_before(day: date) -> date:
    """The same day a town year (YEAR_DAYS days) before, not a calendar year."""
    return day - timedelta(days=YEAR_DAYS)


def year_and_day(day: int) -> tuple[int, int]:
    """A day's number as its year and its day in it: day 366 is day 1 of year 2."""
    return (day - 1) // YEAR_DAYS + 1, (day - 1) % YEAR_DAYS + 1


def day_text(day: int) -> str:
    """A day's number as the resident is told it: "day 12 of year 1"."""
    year, in_year = year_and_day(day)
    return f"day {in_year} of year {year}"


def years_here(day: int) -> int:
    """How many years it has lived in the town, on its birthday there; else 0."""
    year, in_year = year_and_day(day)
    return year - 1 if in_year == 1 and year > 1 else 0


def birthday_text(years: int) -> str:
    """The resident's birthday in the town, as it is told it."""
    ago = "A year ago today" if years == 1 else f"{years} years ago today"
    return f"{ago} you came to live in the town: it is your birthday here."


def town_moment(moment: datetime) -> str:
    """A moment as the town tells it: "day 12 of year 1, 9:40 am"."""
    local = to_local(moment)
    return f"{day_text(day_number(moment))}, {clock_text(local)}"


def clock_text(local: datetime) -> str:
    """A time of day, from a local time: "9:40 am"."""
    hour = local.hour % 12 or 12
    return f"{hour}:{local.minute:02d} {'am' if local.hour < 12 else 'pm'}"


def to_local(moment: datetime) -> datetime:
    """The same moment in this machine's local time zone."""
    return moment.astimezone()


def real_day(clock: Clock, moment: datetime) -> date:
    """The local real day a town moment was on, by the town's `clock`."""
    return date.fromtimestamp(clock.real_of(moment).timestamp())


def reflection_day(moment: datetime) -> date:
    """The day a moment belongs to, for reflection: days begin at 4 am, local time."""
    return (to_local(moment) - DAY_STARTS_AT).date()


def next_dawn(after: datetime) -> datetime:
    """The town's next dawn after `after`: TOWN_DAWN, town time."""
    dawn = _local_time(after, TOWN_DAWN)
    if dawn <= after:
        dawn = _local_time(after + timedelta(days=1), TOWN_DAWN)
    return dawn


def _local_time(moment: datetime, at: time) -> datetime:
    """`at` o'clock on `moment`'s local day, in UTC, with that day's own UTC offset
    (which differs across daylight saving)."""
    local = to_local(moment)
    return datetime.combine(local.date(), at).astimezone(UTC)


def when_text(at: datetime, now: datetime) -> str:
    """When something happened, in plain words, relative to now, in town days (which
    begin at 4 am): "earlier today", "yesterday", "12 days ago"."""
    days = (reflection_day(now) - reflection_day(at)).days
    if days <= 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    return f"{days} days ago"


def reflection_span(day: date) -> tuple[datetime, datetime]:
    """When a reflection day begins and ends: 4 am to 4 am, local time."""
    start = (datetime.combine(day, time()) + DAY_STARTS_AT).astimezone()
    end = (
        datetime.combine(day + timedelta(days=1), time()) + DAY_STARTS_AT
    ).astimezone()
    return start, end


def today_span(moment: datetime) -> tuple[datetime, datetime]:
    """When the day `moment` belongs to begins and ends (see reflection_span)."""
    return reflection_span(reflection_day(moment))


def day_start(moment: datetime) -> datetime:
    """When the day `moment` belongs to began: at 4 am, local time."""
    start, _ = today_span(moment)
    return start


def part_of_day(moment: datetime) -> str:
    """A plain name for the time of day at `moment`, local time, by fixed hours."""
    hour = to_local(moment).hour
    if hour < 5:
        return "night"
    if hour < 8:
        return "early morning"
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    if hour < 21:
        return "evening"
    return "night"


def is_night(moment: datetime) -> bool:
    """Whether `moment` falls in the night (see part_of_day)."""
    return part_of_day(moment) == "night"


# Every part of the day part_of_day can name, in the day's order from early morning.
PARTS_OF_DAY = ("early morning", "morning", "afternoon", "evening", "night")


def by_the_hour(start: datetime, end: datetime) -> Iterator[tuple[datetime, datetime]]:
    """The time from `start` to `end` cut at each whole local hour, as (from, to)
    pieces, so each falls within one part of the day."""
    while start < end:
        hour = to_local(start).replace(minute=0, second=0, microsecond=0)
        piece_end = min(end, (hour + timedelta(hours=1)).astimezone(start.tzinfo))
        yield start, piece_end
        start = piece_end
