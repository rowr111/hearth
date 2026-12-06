"""World time.

Times are always stored in UTC and shown in local time, so day and night, diary dates
and moving to another machine all stay correct. Code asks a clock for the time instead
of calling datetime.now() directly, so tests can move time along by hand.

The town keeps its own time, which runs faster than real time (see TownClock), so
anyone who looks in, wherever they are, usually finds the resident awake; it stands
still while hearth is stopped, so no day goes by unlived. Its days
are numbered, not dated: day 1 is the town's first, counted from a starting date that
is never shown. They are told in years of YEAR_DAYS days, "day 12 of year 1", the
number underneath staying the count from day 1 (as the diary's files are named).
A few things keep to real time: the API allowance's day, how often
the weather is asked for, and the times shown to the owner, such as when they left a
note.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Protocol, Self

# A reflection day runs from 4 am to 4 am, so falling asleep after midnight still
# looks back on the day before.
DAY_STARTS_AT = timedelta(hours=4)


class Clock(Protocol):
    def now(self) -> datetime:
        """The current moment, as an aware datetime in UTC."""
        ...


class SystemClock:
    """Real time."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class ManualClock:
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


# The town's first moment: dawn on day 1, local time, on a starting date that is never
# shown (only day numbers counted from it are). TOWN_DAWN is the town's dawn every
# day, town time, not the real sunrise: sleep ends then if not before. (The town's day
# itself begins at 4 am, for reflection and the diary: DAY_STARTS_AT.)
TOWN_FIRST_DAY = date(2000, 1, 1)
TOWN_DAWN = time(7, 30)
# The town's year: this many of its days. Day 1 is the day the resident came to live
# in the town, so the first day of every year after the first is its birthday there.
YEAR_DAYS = 365


@dataclass(frozen=True, slots=True)
class Pace:
    """From the real moment `real` on, the town's time ran `pace` times as fast as real
    time, starting from the town moment `town`."""

    real: datetime
    town: datetime
    pace: float


class TownClock:
    """The town's time: real time run faster, at a pace set by the owner. Each change
    of pace carries on from the town's time then, so the town's time never jumps;
    and while hearth is stopped the town's time stands still, carrying on from
    where it stopped (see carry_on)."""

    def __init__(self, real: Clock, paces: Sequence[Pace]) -> None:
        if not paces:
            raise ValueError("A town clock needs at least one pace.")
        self.real = real
        self.paces = tuple(paces)

    @classmethod
    def carry_on(
        cls,
        real: Clock,
        pace: float,
        paces: Sequence[Pace] = (),
        stopped_at: datetime | None = None,
    ) -> Self:
        """The town clock from its saved paces, going on at `pace` from now: starting
        at dawn on day 1 if it never ran, and changing pace now if it was different.
        `stopped_at` is the town's time when it last stopped, if it was saved: it
        carries on from there, so no town time passes while it is stopped (nothing
        is lived then)."""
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

    def now(self) -> datetime:
        return self.town_of(self.real.now())

    def town_of(self, real: datetime) -> datetime:
        """The town's time at a real moment: while hearth was stopped, the time it
        stopped at, where the pace after it carries on from."""
        at = next(
            (n for n in reversed(range(len(self.paces))) if self.paces[n].real <= real),
            0,
        )
        pace = self.paces[at]
        town = pace.town + (real - pace.real) * pace.pace
        if at + 1 < len(self.paces):
            town = min(town, self.paces[at + 1].town)
        return town

    def real_of(self, town: datetime) -> datetime:
        """The real moment the town's time was `town`."""
        pace = next((p for p in reversed(self.paces) if p.town <= town), self.paces[0])
        return pace.real + (town - pace.town) / pace.pace


def real_clock(clock: Clock) -> Clock:
    """The real clock behind a town clock, or the clock itself."""
    return clock.real if isinstance(clock, TownClock) else clock


def real_time(clock: Clock, moment: datetime) -> datetime:
    """The real moment a town moment was, by a town clock; otherwise the moment."""
    return clock.real_of(moment) if isinstance(clock, TownClock) else moment


def town_at(clock: Clock, real: datetime) -> datetime:
    """The town's time at a real moment, by a town clock; otherwise the moment (the
    other way from real_time)."""
    return clock.town_of(real) if isinstance(clock, TownClock) else real


def paces_to_json(clock: TownClock) -> list[dict[str, Any]]:
    return [
        {"real": p.real.isoformat(), "town": p.town.isoformat(), "pace": p.pace}
        for p in clock.paces
    ]


def paces_from_json(data: list[dict[str, Any]] | None) -> list[Pace]:
    return [
        Pace(
            datetime.fromisoformat(item["real"]),
            datetime.fromisoformat(item["town"]),
            float(item["pace"]),
        )
        for item in data or []
    ]


def day_number(moment: datetime) -> int:
    """Which of the town's days a moment belongs to: 1 for its first (days begin at
    4 am)."""
    return (reflection_day(moment) - TOWN_FIRST_DAY).days + 1


def day_of(day: date) -> int:
    """The number of one of the town's days, given as its date."""
    return (day - TOWN_FIRST_DAY).days + 1


def date_of(number: int) -> date:
    """One of the town's days, given by its number, as its date (see day_of)."""
    return TOWN_FIRST_DAY + timedelta(days=number - 1)


def a_year_before(day: date) -> date:
    """The same day of the town's year before: YEAR_DAYS days earlier, as the town
    counts its years, not the calendar."""
    return day - timedelta(days=YEAR_DAYS)


def year_and_day(day: int) -> tuple[int, int]:
    """One of the town's days, by its number, as its year and its day in that year,
    each counted from 1: day 366 is day 1 of year 2."""
    return (day - 1) // YEAR_DAYS + 1, (day - 1) % YEAR_DAYS + 1


def day_text(day: int) -> str:
    """One of the town's days, by its number, as the resident is told it: "day 12
    of year 1"."""
    year, in_year = year_and_day(day)
    return f"day {in_year} of year {year}"


def years_here(day: int) -> int:
    """How many years the resident has lived in the town, if the day (by its number)
    is its birthday there, the first day of a year after the first; else 0."""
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
    """The real day a town moment was on, by the town's `clock` (see real_time),
    by this machine's local time."""
    return to_local(real_time(clock, moment)).date()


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
    """`at` o'clock, local time, on the local day of `moment`, in UTC. The time is
    put in the local zone on its own date, so it takes the UTC offset of then, not
    of `moment`, which differs across a change to or from daylight saving time."""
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
    """A plain name for the time of day at `moment`, local time.

    Fixed hours, the same all year.
    """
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
    """The time from `start` to `end` cut at each whole hour, local time, as pieces
    (from, to) in order, so each piece falls within one part of the day. Nothing if
    `end` is not after `start`."""
    while start < end:
        hour = to_local(start).replace(minute=0, second=0, microsecond=0)
        piece_end = min(end, (hour + timedelta(hours=1)).astimezone(start.tzinfo))
        yield start, piece_end
        start = piece_end
