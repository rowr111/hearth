"""The resident's life, as every part of the loop shares it, and how its needs move
along."""

import logging
import random
import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Self

from hearth.mail.people import People
from hearth.making.works import SLOTS, Work, Works
from hearth.records import Records
from hearth.remembering.knowledge import Knowledge, Moment
from hearth.remembering.memory import FeedEntry, Memory
from hearth.remembering.nights import Night, Nights
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.interests import describe as describe_interest
from hearth.resident.needs import Needs
from hearth.resident.threads import Threads, describe
from hearth.situation import Able, Situation
from hearth.state import load_state
from hearth.storage import transaction
from hearth.thinking.about import names_it
from hearth.thinking.prompts import Surroundings
from hearth.town.clock import (
    Clock,
    a_year_before,
    by_the_hour,
    clock_text,
    is_night,
    part_of_day,
    reflection_day,
    to_local,
)
from hearth.town.moves import Activity, Move
from hearth.town.weather import Weather
from hearth.town.world import Town, World

log = logging.getLogger(__name__)

# Writing: how far back in the feed to look for today's events.
FEED_FOR_WRITING = 300

# An activity that feels stale, overdone yesterday, eases needs STALE_EASE as much.
STALE_EASE = 0.5

# How strong the memory of rereading something starts.
REREAD_MEMORY_STRENGTH = 0.5


@dataclass(frozen=True, slots=True)
class PutUpWords:
    """How the feed says a work went up: `up` with {title}, or `swapped`, in place of
    another, with {title} and {down}, the title taken down."""

    up: str
    swapped: str


@dataclass
class Life:
    """What every part of the loop shares; `growth`, `interests`, `threads` and
    `nights` are None when the run keeps none."""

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

    @classmethod
    def load(
        cls,
        conn: sqlite3.Connection,
        town: Town,
        clock: Clock,
        records: Records,
        *,
        keeper: str,
        names: Collection[str],
        able: Able,
        weather: Callable[[], Weather | None],
        rng: random.Random | None = None,
    ) -> Self:
        """Its life as it was saved, or starting out, with the run's `records`, and a
        people table of its own when they have none."""
        people = records.people if records.people is not None else People(conn)
        records = replace(records, people=people)
        world_state, needs = load_state(conn, town)
        needs = needs if needs is not None else Needs.start(clock.now())
        situation = Situation(town, clock, records, able, weather, needs)
        return cls(
            conn,
            clock,
            rng if rng is not None else random.Random(),
            keeper,
            World(town, clock, world_state, situation),
            needs,
            Memory(conn, names=names, mood=lambda: needs.mood),
            people,
            Knowledge(town, records, keeper, names),
            records.growth,
            records.interests,
            records.threads,
            records.nights,
        )

    @property
    def place(self) -> str:
        """The key of the place it is in, or set out from, while it walks."""
        return self.world.state.location

    def known_people(self) -> dict[str, str]:
        """The people the resident knows, by internal key."""
        return self.people.known(self.keeper)

    def described_interests(self, at: datetime) -> list[str]:
        if self.interests is None:
            return []
        return [describe_interest(i) for i in self.interests.active(reflection_day(at))]

    def interest_named(self, at: datetime, name: str | None) -> int | None:
        """The id of the interest held at `at` that `name` names, or None."""
        if self.interests is None or name is None:
            return None
        for interest in self.interests.active(reflection_day(at)):
            if names_it(name, interest.name):
                return interest.id
        return None

    def described_threads(self) -> list[str]:
        if self.threads is None:
            return []
        return [describe(t, self.known_people()) for t in self.threads.open_threads()]

    def known_in_public(
        self, today: Sequence[FeedEntry], place: str, at: datetime
    ) -> list[str]:
        """What it knows that what it noticed `today` at `place` brings to mind,
        nothing tied to a person, for something anyone may see."""
        noticed = "\n".join(noticed_in(today))
        return self.knowledge.known(Moment(text=noticed, place=place, public=True), at)

    def put_up(
        self,
        works: Works,
        work: Work,
        take_down: int | None,
        at: datetime,
        said: PutUpWords,
    ) -> None:
        """Show `work` at the gallery, in the first free slot of its kind or else in
        place of `take_down`, and say so in the feed as `said` words it. With none
        free and no real slot named it stays unshown; one shown already stays put."""
        if work.slot is not None:
            return
        most = SLOTS[work.kind]
        shown = works.shown(work.kind)
        free = next((s for s in range(1, most + 1) if s not in shown), None)
        slot = free if free is not None else take_down
        if slot not in range(1, most + 1):
            log.info('"%s" was not put up: no place was free.', work.title)
            return
        down = works.put_up(work.id, work.kind, slot)
        if down is None:
            self.memory.add_feed(at, "did", said.up.format(title=work.title))
        else:
            self.memory.add_feed(
                at, "did", said.swapped.format(title=work.title, down=down.title)
            )

    def reread(
        self,
        at: datetime,
        place: str,
        text: str,
        made_at: datetime | None = None,
        person: str | None = None,
        letter: int | None = None,
    ) -> int:
        """Remember rereading `text` (with its writer and note, for a note), and
        bring back the day it was made, if given: how many memories came back."""
        with transaction(self.conn):
            self.memory.note(
                at,
                "noticed",
                text,
                place,
                REREAD_MEMORY_STRENGTH,
                person=person,
                letter=letter,
            )
            if made_at is None:
                return 0
            return self.memory.strengthen_day(reflection_day(made_at), at)

    def year_ago(self, day: date) -> Night | None:
        """Its look back on the same day of the year before, if it had one."""
        if self.nights is None:
            return None
        return self.nights.on(a_year_before(day))

    def feed_today(self, at: datetime) -> list[FeedEntry]:
        """What went in its feed on `at`'s day, at most FEED_FOR_WRITING lines back."""
        day = reflection_day(at)
        return [
            entry
            for entry in self.memory.recent_feed(FEED_FOR_WRITING)
            if reflection_day(entry.at) == day
        ]

    def surroundings(self, at: datetime, key: str, doing: str) -> Surroundings:
        """The place `key` and how things stand there at `at`, `doing` what it does."""
        place = self.world.town.places[key]
        weather = self.world.weather
        return Surroundings(
            place=key,
            place_name=place.name,
            description=place.description,
            things=tuple(place.things),
            part=part_of_day(at),
            time=clock_text(to_local(at)),
            weather=weather.describe(daylight=not is_night(at)) if weather else "",
            doing=doing,
        )

    # --- The repetition guard -------------------------------------------------------

    def _feels(self, activity: Activity | None) -> Activity | None:
        """The activity as it eases needs today: less if it feels stale."""
        if activity is None or activity.label not in self.world.stale:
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
        """Move `needs` to `until` an hour at a time (each all night or none), with
        `move` under way and the needs in `rises` rising that much faster."""
        activity = self._feels(_easing(move))
        for start, end in by_the_hour(needs.updated_at, until):
            needs.advance(end, activity, rises, night=is_night(start))


def _easing(move: Move | None) -> Activity | None:
    """The activity easing needs right now, if any. Walking eases nothing."""
    return move if isinstance(move, Activity) else None


def noticed_in(today: Sequence[FeedEntry]) -> list[str]:
    """What it noticed in `today`'s feed, as written there."""
    return [entry.text for entry in today if entry.kind == "noticed"]
