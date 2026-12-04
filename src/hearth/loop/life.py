"""The resident's life, as every part of the loop shares it: the world it lives in and
its needs, what it remembers and knows, the people it knows, and what has grown in it
(its measurements, interests, threads and nights); and how its needs move along, with
the repetition guard (see situation), and how what it made is shown at the gallery
(see Life.put_up)."""

import logging
import random
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from hearth.mail.people import People
from hearth.making.works import SLOTS, Work, Works
from hearth.remembering.knowledge import Knowledge, Moment
from hearth.remembering.memory import FeedEntry, Memory
from hearth.remembering.nights import Night, Nights
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.interests import describe as describe_interest
from hearth.resident.needs import Needs
from hearth.resident.threads import Threads, describe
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
from hearth.town.world import World

log = logging.getLogger(__name__)

# Writing: how far back in the feed to look for today's events.
FEED_FOR_WRITING = 300

# The repetition guard (see situation): an activity that feels stale today, after so
# much of it yesterday, eases needs STALE_EASE as much.
STALE_EASE = 0.5

# How strong the memory of rereading an old entry starts (and a piece of its own,
# or a note).
REREAD_MEMORY_STRENGTH = 0.5


@dataclass(frozen=True, slots=True)
class PutUpWords:
    """How the feed says a work went up at the gallery (see Life.put_up): `up`, put
    up where nothing was, and `swapped`, put up in place of another, taken down;
    each with {title}, and `swapped` with {down}, the title of what came down."""

    up: str
    swapped: str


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
        """The interest held at `at` that `name` names, as a work it made says it is
        about (see thinking.about), by its id; or None for none, or a name that is
        not one it holds."""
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
        """What comes to mind as it makes something anyone may see: what it noticed
        `today`, and where it is, bring up what it knows, nothing tied to a
        person."""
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
        """Show `work` at the gallery, as it chose (see making.works' put_up): in
        the first slot free of its kind, or, every one full, in place of the one it
        named in `take_down`, whose work is taken down. Named no slot there is, with
        none free, it stays where it was kept; shown already (a reworking, in its
        tune's place), it stays there. The feed says what went up, and what came
        down, as `said` words it."""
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
        """Remember rereading something, or taking in a work of its own again, as
        `text` says it, and bring back the day it was made (`made_at`), if given,
        all at once; a note it reread is remembered with who wrote it (`person`)
        and the note (`letter`). Returns how many memories from that day came
        back."""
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
        """What went in its feed today, up to `at` (days begin at 4 am), as far back
        as FEED_FOR_WRITING lines."""
        day = reflection_day(at)
        return [
            entry
            for entry in self.memory.recent_feed(FEED_FOR_WRITING)
            if reflection_day(entry.at) == day
        ]

    def surroundings(self, at: datetime, key: str, doing: str) -> Surroundings:
        """Where it is (the place `key`) and how things stand at `at`, `doing`
        what it is doing, for what it comes across and what happens to it."""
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
        """The activity as it eases needs today: half as much if it feels stale
        (see situation's stale_on)."""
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
        """Move `needs` along to `until`, with `move` under way and the needs in
        `rises` rising that much faster per hour, an hour at a time, so each piece is
        all night or none of it."""
        activity = self._feels(_easing(move))
        for start, end in by_the_hour(needs.updated_at, until):
            needs.advance(end, activity, rises, night=is_night(start))


def _easing(move: Move | None) -> Activity | None:
    """The activity easing needs right now, if any. Walking eases nothing."""
    return move if isinstance(move, Activity) else None


def noticed_in(today: Sequence[FeedEntry]) -> list[str]:
    """What it noticed in `today`'s feed, as written there."""
    return [entry.text for entry in today if entry.kind == "noticed"]
