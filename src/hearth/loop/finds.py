"""What the resident comes across exploring (see town.finds and thinking.finder): what
it finds or sees, what it keeps on its shelf, making room there or putting back what
it holds, and turning over what it kept."""

import logging
from datetime import date, datetime

from hearth.loop.life import Life
from hearth.storage import transaction
from hearth.thinking.finder import FindContext, Finder, ScriptedFinder
from hearth.town.clock import clock_text, part_of_day, reflection_day, to_local
from hearth.town.finds import Finds, Found, Kind, kind_to_find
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
        # What it said it would let go from its full shelf, until it keeps what it
        # holds (see _make_room).
        self.let_go: str | None = None
        # The day it last looked for a find still held from an earlier one.
        self._held_looked_on: date | None = None

    def look_for_finds(self, at: datetime, place: str, activity: Activity) -> None:
        """Maybe come across something, after an activity that explores: plain code
        decides whether, and which kind; the finder what (see finder)."""
        if self.finds is None or self.finder is None:
            return
        if self.life.rng.random() >= activity.may_find or not self.finds.may_find(at):
            return
        kind = kind_to_find(self.finds.held() is not None, self.life.rng)
        context = self._find_context(at, place, activity, kind)
        found = self.finder.find(context, self.life.rng)
        if found is None:
            return
        find, made_up = found
        if find.kind == "object":
            text, strength = f"found {find.text}", FIND_MEMORY_STRENGTH
        else:
            text, strength = f"saw {find.text}", SIGHT_MEMORY_STRENGTH
        with transaction(self.life.conn):
            self.finds.record(find, at, made_up)
            self.life.memory.note(at, "noticed", text, place, strength)
        if made_up:
            log.info("Came across something made up: %s.", find.text)

    def keep_held(self, at: datetime, at_bedtime: bool = False) -> None:
        """Keep what it is holding, if anything: on choosing to, or because it is
        still in its paws at bedtime. Making room for it, keeping it and remembering
        it go in together, or none of them."""
        if self.finds is None:
            return
        with transaction(self.life.conn):
            held = self.finds.held()
            if held is None:
                return
            if self.finds.shelf_full():
                if at_bedtime:
                    # It never chose to trade: what it carried home goes back instead.
                    self.put_back(at, shelf_full=True)
                    return
                self._make_room(at, held)
            # the first find it ever keeps is a big moment
            first = not self.finds.kept()
            kept = self.finds.keep_held(at)
            if kept is None:
                return
            if at_bedtime:
                text = f"carried {kept.name} home and kept it"
            else:
                text = f"kept {kept.name}, found {self._where(kept)}"
            self.life.memory.add_feed(at, "noticed", text)
            # The memory leaves out where: its place is already its cue for recall.
            self.life.memory.remember(
                at, kept.place, f"kept {kept.name}", FIND_MEMORY_STRENGTH, big=first
            )

    def keep_what_is_still_held(self, now: datetime) -> bool:
        """Keep anything still held from an earlier day (days begin at 4 am), for a
        night it did not sleep. Returns True if it kept something. Only looked at
        once a day, when the day changes: only then can a held find be an earlier
        day's."""
        if self.finds is None or self._held_looked_on == reflection_day(now):
            return False
        self._held_looked_on = reflection_day(now)
        held = self.finds.held()
        if held is None or reflection_day(held.at) >= reflection_day(now):
            return False
        self.keep_held(now, at_bedtime=True)
        return True

    def _make_room(self, at: datetime, held: Found) -> None:
        """Let one thing on the full shelf go, to keep what it holds: the one it
        said, when it chose to keep it, else the one it has paid least mind to."""
        if self.finds is None:
            return
        named = [f for f in self.finds.kept() if f.name == self.let_go]
        going = named[-1] if named else self.finds.least_cared_for()
        self.let_go = None
        if going is None:
            return
        self.finds.let_go(going, at)
        text = f"let {going.name} go to make room for {held.name}"
        self.life.memory.note(at, "noticed", text, going.place, SIGHT_MEMORY_STRENGTH)
        log.info("Made room on the shelf: let %s go for %s.", going.name, held.name)

    def put_back(self, at: datetime, shelf_full: bool = False) -> None:
        if self.finds is None:
            return
        with transaction(self.life.conn):
            left = self.finds.leave_held(at)
            if left is None:
                return
            text = f"put {left.name} back where it was found"
            if shelf_full:
                text += ": the shelf was full"
            self.life.memory.note(
                at, "noticed", text, left.place, SIGHT_MEMORY_STRENGTH
            )

    def _find_context(
        self, at: datetime, key: str, activity: Activity, kind: Kind
    ) -> FindContext:
        """Where it is and how things stand, for what it comes across now."""
        place = self.life.world.town.places[key]
        local = to_local(at)
        part = part_of_day(local)
        weather = self.life.world.weather
        return FindContext(
            place=key,
            place_name=place.name,
            description=place.description,
            things=tuple(place.things),
            at=at,
            part=part,
            time=clock_text(local),
            weather=weather.describe(daylight=part != "night") if weather else "",
            doing=activity.doing,
            kind=kind,
            avoid=tuple(self.finds.to_avoid(at)) if self.finds else (),
        )

    def look_over_finds(self, at: datetime, place: str) -> None:
        """Turn over the kept find it has looked at longest ago."""
        if self.finds is None:
            return
        found = self.finds.next_to_look_over()
        if found is None:
            return
        text = f"turned {found.name} over in its paws"
        with transaction(self.life.conn):
            self.finds.looked_over(found, at)
            self.life.memory.add_feed(
                at, "noticed", f"{text}, found {self._where(found)}"
            )
            self.life.memory.remember(at, place, text, LOOK_OVER_MEMORY_STRENGTH)

    def _where(self, found: Found) -> str:
        place = self.life.world.town.places.get(found.place)
        return place.where if place is not None else "somewhere"
