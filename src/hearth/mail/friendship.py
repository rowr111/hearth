"""Friendship: how well the resident knows each friend, from the real days they wrote
or left a gift by name, never from what it liked, so no one can play to its taste. It
fades after GRACE_DAYS away, is told in words, never a number, and unlocks nothing.
"""

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime

from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.town.clock import Clock, real_day, to_local
from hearth.town.finds import Finds

# How many days a friend can be away before anything fades, and then how many days
# away fade one day's worth.
GRACE_DAYS = 14
FADE_DAYS = 7
# The levels, by name, each with the days of contact it takes, from the first.
LEVELS = (("getting_to_know", 1), ("knows", 5), ("friend", 15), ("close_friend", 40))
# What the resident is told of each level, of the friend {friend}.
TOLD = {
    "getting_to_know": "You are getting to know {friend}",
    "knows": "You know {friend}",
    "friend": "{friend} is your friend",
    "close_friend": "{friend} is one of your close friends",
}
# From how many days of something a friend did the resident is told "many days".
MANY_DAYS = 5


@dataclass(frozen=True, slots=True)
class Friendship:
    """How well it knows a friend: `standing` is days of contact less what faded, and
    `wrote` and `gave` the real days they wrote a note it read or left a gift."""

    standing: int
    wrote: int
    gave: int

    @property
    def level(self) -> str | None:
        """The level it has reached (see LEVELS), or None once all of it faded."""
        reached = [level for level, days in LEVELS if self.standing >= days]
        return reached[-1] if reached else None


class Friendships:
    def __init__(self, conn: sqlite3.Connection, clock: Clock) -> None:
        """`clock` is the town's, as letters and gifts keep the town's time: days
        are counted in real time (see real_day)."""
        self.conn = conn
        self.clock = clock

    def of(self, person: str) -> Friendship | None:
        """The friendship with `person` (a friend's id), or None before any contact."""
        return self._made(person).get(person)

    def everyone(self) -> dict[str, Friendship]:
        """The friendship with every friend who has been in touch, by their id."""
        return self._made(None)

    def _made(self, person: str | None) -> dict[str, Friendship]:
        """Each friendship, or only `person`'s, if given."""
        wrote = self._days(Letters(self.conn).read_note_times(person))
        gave = self._days(Finds(self.conn, ()).gift_times(person))
        today = to_local(self.clock.real.now()).date()
        return {
            key: Friendship(
                standing(wrote.get(key, set()) | gave.get(key, set()), today),
                wrote=len(wrote.get(key, ())),
                gave=len(gave.get(key, ())),
            )
            for key in (wrote.keys() | gave.keys()) - {KEEPER}
        }

    def _days(self, times: Mapping[str, list[datetime]]) -> dict[str, set[date]]:
        """The real days of each person's town `times`."""
        return {
            key: {real_day(self.clock, at) for at in moments}
            for key, moments in times.items()
        }


def standing(days: Iterable[date], today: date) -> int:
    """Days of contact less what faded in each time away up to `today`, at least 0."""
    left, last = 0, None
    for day in sorted(set(days)):
        if last is not None:
            left = max(0, left - faded(last, day))
        left, last = left + 1, day
    return left if last is None else max(0, left - faded(last, today))


def faded(since: date, until: date) -> int:
    """How many days' worth fade between two days of contact."""
    return max(0, ((until - since).days - GRACE_DAYS) // FADE_DAYS)


def told(friend: str, friendship: Friendship) -> str | None:
    """What the resident is told of `friend` as it writes back, or None once faded."""
    level = friendship.level
    if level is None:
        return None
    did = []
    if friendship.wrote:
        did.append(f"written to you on {_how_often(friendship.wrote)}")
    if friendship.gave:
        did.append(f"left you gifts on {_how_often(friendship.gave)}")
    return f"{TOLD[level].format(friend=friend)}: they have {' and '.join(did)}."


def _how_often(days: int) -> str:
    """So many days, in rough words."""
    if days == 1:
        return "one day"
    return "a few days" if days < MANY_DAYS else "many days"
