"""The resident's life, as every part of the loop shares it: the world it lives in and
its needs, what it remembers and knows, the people it knows, and what has grown in it
(its measurements, interests, threads and nights); and how its needs move along, with
the repetition guard (see situation)."""

import random
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from hearth.mail.people import People
from hearth.remembering.knowledge import Knowledge, Moment
from hearth.remembering.memory import FeedEntry, Memory
from hearth.remembering.nights import Night, Nights
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.interests import describe as describe_interest
from hearth.resident.needs import Needs
from hearth.resident.threads import Threads, describe
from hearth.situation import stale_on
from hearth.town.clock import (
    YEAR_DAYS,
    Clock,
    by_the_hour,
    part_of_day,
    reflection_day,
    to_local,
)
from hearth.town.moves import Activity, Move
from hearth.town.world import World

# Writing: how far back in the feed to look for today's events.
FEED_FOR_WRITING = 300

# The repetition guard (see situation): an activity that feels stale today, after so
# much of it yesterday, eases needs STALE_EASE as much.
STALE_EASE = 0.5


@dataclass
class Life:
    """What every part of the loop shares: the database, the town's clock, chance, and
    the owner's name; the world and the resident's needs; its memory, what it knows,
    and the people it knows; and, if it has them, its measurements (`growth`),
    interests, threads and nights."""

    conn: sqlite3.Connection
    clock: Clock
    rng: random.Random
    keeper: str
    world: World
    needs: Needs
    memory: Memory
    people: People
    knowledge: Knowledge
    growth: Growth | None = None
    interests: Interests | None = None
    threads: Threads | None = None
    nights: Nights | None = None
    # The activities that feel stale, worked out once a day: (day, labels).
    _stale_on: tuple[date, frozenset[str]] | None = field(default=None, init=False)

    def known_people(self) -> dict[str, str]:
        """The people the resident knows, by internal key."""
        return self.people.known(self.keeper)

    def described_interests(self, at: datetime) -> list[str]:
        if self.interests is None:
            return []
        return [describe_interest(i) for i in self.interests.active(reflection_day(at))]

    def described_threads(self) -> list[str]:
        if self.threads is None:
            return []
        return [describe(t, self.known_people()) for t in self.threads.open_threads()]

    def known_in_public(
        self, today: Sequence[FeedEntry], place: str, at: datetime
    ) -> list[str]:
        """What comes to mind as it makes something anyone may see: what it noticed
        `today`, and where it is, bring up what it knows, nothing tied to a
        person."""
        noticed = "\n".join(noticed_in(today))
        return self.knowledge.known(Moment(text=noticed, place=place, public=True), at)

    def year_ago(self, day: date) -> Night | None:
        """Its look back on the same day of the year before, if it had one."""
        if self.nights is None:
            return None
        return self.nights.on(day - timedelta(days=YEAR_DAYS))

    def feed_today(self, at: datetime) -> list[FeedEntry]:
        """What went in its feed today, up to `at` (days begin at 4 am), as far back
        as FEED_FOR_WRITING lines."""
        day = reflection_day(at)
        return [
            entry
            for entry in self.memory.recent_feed(FEED_FOR_WRITING)
            if reflection_day(entry.at) == day
        ]

    # --- The repetition guard -------------------------------------------------------

    def stale(self) -> frozenset[str]:
        """The labels of the activities that feel stale today, after yesterday."""
        if self.growth is None:
            return frozenset()
        today = reflection_day(self.clock.now())
        if self._stale_on is None or self._stale_on[0] != today:
            self._stale_on = (today, stale_on(today, self.growth, self.world.town))
        return self._stale_on[1]

    def _feels(self, activity: Activity | None) -> Activity | None:
        """The activity as it eases needs today: half as much if it feels stale."""
        if activity is None or activity.label not in self.stale():
            return activity
        eases = {
            need: amount * STALE_EASE for need, amount in activity.satisfies.items()
        }
        return replace(activity, satisfies=eases)

    def advance_needs(
        self,
        needs: Needs,
        until: datetime,
        move: Move | None,
        rises: Mapping[str, float] | None = None,
    ) -> None:
        """Move `needs` along to `until`, with `move` under way and the needs in
        `rises` rising that much faster per hour, an hour at a time, so each piece is
        all night or none of it."""
        activity = self._feels(_easing(move))
        for start, end in by_the_hour(needs.updated_at, until):
            night = part_of_day(to_local(start)) == "night"
            needs.advance(end, activity, rises, night=night)


def _easing(move: Move | None) -> Activity | None:
    """The activity easing needs right now, if any. Walking eases nothing."""
    return move if isinstance(move, Activity) else None


def noticed_in(today: Sequence[FeedEntry]) -> list[str]:
    """What it noticed in `today`'s feed, as written there."""
    return [entry.text for entry in today if entry.kind == "noticed"]
