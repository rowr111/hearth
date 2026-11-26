"""World time.

Times are always stored in UTC and shown in local time, so day and night, diary dates
and moving to another machine all stay correct. Code asks a clock for the time instead
of calling datetime.now() directly, so tests can move time along by hand.
"""

from datetime import UTC, datetime, timedelta
from typing import Protocol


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


def to_local(moment: datetime) -> datetime:
    """The same moment in this machine's local time zone."""
    return moment.astimezone()


def part_of_day(local: datetime) -> str:
    """A plain name for the time of day, from a local time.

    Fixed hours for now; real sunrise and sunset can replace them later.
    """
    hour = local.hour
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
