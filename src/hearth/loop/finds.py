"""What the resident comes across exploring, keeps, puts back or turns over; a gift is
kept the same way."""

import logging
from datetime import date, datetime

from hearth.loop.life import Life
from hearth.storage import transaction
from hearth.thinking.finder import FindContext, Finder, ScriptedFinder
from hearth.town.clock import reflection_day
from hearth.town.finds import FindKind, Finds, Found, broken_to_find, kind_to_find
from hearth.town.gifts import from_whom
from hearth.town.moves import Activity

# How strong the memory of finding something starts, of seeing something, and of
# looking over something it kept.
FIND_MEMORY_STRENGTH = 0.7
SIGHT_MEMORY_STRENGTH = 0.6
LOOK_OVER_MEMORY_STRENGTH = 0.5

log = logging.getLogger(__name__)


class Finding:
    def __init__(
        self, life: Life, finds: Finds | None = None, finder: Finder | None = None
    ) -> None:
        """`finds` keeps what it comes across, and `finder` what it comes across,
        the listed finds if not given."""
        self.life = life
        self.finds = finds
        # What it comes across: the list's, with nothing else to ask.
        self.finder = (
            finder
            if finder is not None
            else ScriptedFinder(finds)
            if finds is not None
            else None
        )
        # What it said to let go of its full collection, until it keeps what it holds.
        self.let_go: str | None = None
        # The day it last looked for a find still held from an earlier one.
        self._held_looked_on: date | None = None

    def look_for_finds(self, at: datetime, place: str, activity: Activity) -> None:
        """Maybe come across something, after an activity that explores: plain code
        decides whether, which kind, and if an object is broken; the finder, what."""
        if self.finds is None or self.finder is None:
            return
        if self.life.rng.random() >= activity.may_find or not self.finds.may_find(at):
            return
        kind = kind_to_find(self.finds.held() is not None, self.life.rng)
        broken = broken_to_find(kind, self.life.rng)
        context = self._find_context(at, place, activity, kind, broken)
        found = self.finder.find(context, self.life.rng)
        if found is None:
            return
        find, made_up = found
        if find.kind == "object":
            text, strength = f"found {find.text}", FIND_MEMORY_STRENGTH
            if find.wrong:
                text += f": {find.wrong}"
        else:
            text, strength = f"saw {find.text}", SIGHT_MEMORY_STRENGTH
        with transaction(self.life.conn):
            self.finds.record(find, at, made_up)
            self.life.memory.note(at, "noticed", place, text, strength)
        if made_up:
            log.info("Came across something made up: %s.", find.text)

    def keep_held(self, at: datetime) -> None:
        """Keep what it is holding by choice, if anything but food, making room for it
        as it said if its collection is full (making room, keeping and remembering go
        in together)."""
        finds = self.finds
        if finds is None:
            return
        with transaction(self.life.conn):
            held = finds.held()
            if held is None or held.gift == "food":
                return
            if finds.collection_full():
                self.make_room(at, held, self.let_go)
                self.let_go = None
            kept = self._keep(finds, at)
            if kept is not None:
                given = self.given(kept)
                text = f"kept {kept.name}" + (given or f", found {self.where(kept)}")
                self.life.memory.add_feed(at, "noticed", text)

    def carry_home(self, at: datetime) -> None:
        """At bedtime, keep what it is still holding, if anything: food is eaten
        instead, and with its collection full what it carried home goes back."""
        finds = self.finds
        if finds is None:
            return
        with transaction(self.life.conn):
            held = finds.held()
            if held is None:
                return
            if held.gift == "food":
                eaten = finds.eat_held(at)
                if eaten is not None:
                    text = f"ate {eaten.name} at the end of the day{self.given(eaten)}"
                    self.life.memory.note(
                        at,
                        "noticed",
                        self.life.place,
                        text,
                        SIGHT_MEMORY_STRENGTH,
                        person=eaten.given_by,
                    )
                return
            if finds.collection_full():
                # It never chose to trade: what it carried home goes back instead.
                self.put_back(at, full="its collection")
                return
            kept = self._keep(finds, at)
            if kept is not None:
                text = f"carried {kept.name} home and kept it{self.given(kept)}"
                self.life.memory.add_feed(at, "noticed", text)

    def _keep(self, finds: Finds, at: datetime) -> Found | None:
        """Keep what it is holding and remember keeping it: what it kept, if any."""
        # the first find it ever keeps is a big moment
        first = not finds.any_kept()
        kept = finds.keep_held(at)
        if kept is not None:
            # The memory leaves out where: its place is already its cue for recall.
            self.life.memory.remember(
                at,
                kept.place,
                f"kept {kept.name}{self.given(kept)}",
                FIND_MEMORY_STRENGTH,
                person=kept.given_by,
                big=first,
            )
        return kept

    def keep_what_is_still_held(self, now: datetime) -> bool:
        """Keep anything still held from an earlier day, for a night it did not sleep;
        whether it kept something. Looked at once a day, as the day changes."""
        if self.finds is None or self._held_looked_on == reflection_day(now):
            return False
        self._held_looked_on = reflection_day(now)
        held = self.finds.held()
        if held is None or reflection_day(held.at) >= reflection_day(now):
            return False
        self.carry_home(now)
        return True

    def make_room(self, at: datetime, keeping: Found, named: str | None = None) -> None:
        """Let one thing in the full collection go, to keep `keeping`, what it holds
        or something it mended: the one `named`, as it chose, else the one it has
        paid least mind to."""
        if self.finds is None:
            return
        going = self.finds.make_room(at, named)
        if going is None:
            return
        text = f"let {going.name} go to make room for {keeping.name}"
        self.life.memory.note(at, "noticed", going.place, text, SIGHT_MEMORY_STRENGTH)
        log.info(
            "Made room in the collection: let %s go for %s.", going.name, keeping.name
        )

    def put_back(self, at: datetime, full: str | None = None) -> None:
        """Put back what it is holding, if anything, where it was found, or turn it
        down, if it was a gift; `full` is what had no room for it, if that is why
        ("its collection")."""
        if self.finds is None:
            return
        with transaction(self.life.conn):
            left = self.finds.leave_held(at)
            if left is None:
                return
            if left.gift is not None:
                text = f"turned down {left.name}{self.given(left)}"
            else:
                text = f"put {left.name} back where it was found"
            if full is not None:
                text += f": {full} was full"
            self.life.memory.note(
                at,
                "noticed",
                left.place,
                text,
                SIGHT_MEMORY_STRENGTH,
                person=left.given_by,
            )

    def _find_context(
        self, at: datetime, key: str, activity: Activity, kind: FindKind, broken: bool
    ) -> FindContext:
        """Where it is and how things stand, for what it comes across now, and
        whether it is broken."""
        return FindContext(
            around=self.life.surroundings(at, key, activity.doing),
            at=at,
            kind=kind,
            avoid=tuple(self.finds.to_avoid(at)) if self.finds else (),
            broken=broken,
        )

    def look_over_finds(self, at: datetime, place: str) -> None:
        """Turn over the kept find it has looked at longest ago."""
        if self.finds is None:
            return
        found = self.finds.next_to_look_over()
        if found is None:
            return
        text = f"turned {found.name} over in its paws"
        origin = self.given(found) or f", found {self.where(found)}"
        with transaction(self.life.conn):
            self.finds.looked_over(found, at)
            self.life.memory.add_feed(at, "noticed", f"{text}{origin}")
            self.life.memory.remember(at, place, text, LOOK_OVER_MEMORY_STRENGTH)

    def given(self, found: Found) -> str:
        """Who gave something, if it was a gift, to follow its name (", a gift from
        Mossy"); nothing for anything else."""
        if found.gift is None:
            return ""
        return f", a gift from {from_whom(found.given_by, self.life.known_people())}"

    def where(self, found: Found) -> str:
        """Where it found something, as being there reads ("by the stream")."""
        place = self.life.world.town.places.get(found.place)
        return place.where if place is not None else "somewhere"
