"""The workbench and the workshop's shelf of half-mended things (see town.mending and
thinking.mending): putting something broken it found on the shelf, looking the shelf
over, and a go at the workbench on the next thing on it, its last go mending it into
its collection (see loop.finds)."""

import logging
from datetime import datetime

from hearth.loop.finds import Finding
from hearth.loop.life import Life
from hearth.storage import transaction
from hearth.thinking.mending import Mender, ScriptedMender
from hearth.town.mending import HalfMended, Mending, goes_to_mend

# How strong the memory of putting something on the shelf starts, of putting
# something in storage, and of mending something.
SHELVE_MEMORY_STRENGTH = 0.5
STORE_MEMORY_STRENGTH = 0.5
MENDED_MEMORY_STRENGTH = 0.8

log = logging.getLogger(__name__)


class Workbench:
    def __init__(
        self, life: Life, finding: Finding, mender: Mender | None = None
    ) -> None:
        """`finding` keeps what it finds, and its collection, where what it mends
        goes; without its finds there is no shelf. `mender` makes its choices at the
        shelf, by simple rules if not given."""
        self.life = life
        self.finding = finding
        self.mender = mender if mender is not None else ScriptedMender()
        self.mending = Mending(life.conn) if finding.finds is not None else None

    def shelve_held(self, at: datetime, place: str) -> None:
        """Put the broken thing it is holding on the shelf, mending it to take as
        many goes as plain code says. With the shelf full, it chooses which thing on
        it to put in storage to make room, or puts back what it brought instead."""
        finds = self.finding.finds
        if self.mending is None or finds is None:
            return
        held = finds.held()
        if held is None or held.wrong is None:
            return
        shelf = self.mending.shelf()
        making_room = None
        if not self.mending.has_room():
            number = self.mender.room_on_shelf(at, shelf, held)
            if number is None:
                self.finding.put_back(at, full="the shelf of half-mended things")
                return
            making_room = shelf[number - 1]
        with transaction(self.life.conn):
            if making_room is not None:
                self._store(at, making_room, place, f"to make room for {held.name}")
            thing = self.mending.take_held(at, goes_to_mend(self.life.rng))
            if thing is None:
                return
            text = f"put {thing.found.name} on the shelf of half-mended things"
            self.life.memory.note(at, "did", text, place, SHELVE_MEMORY_STRENGTH)

    def look_over(self, at: datetime, place: str) -> None:
        """Look over the shelf, if anything is on it: choose what to work on next,
        if it minds, and give up on one thing, if it does, putting it in storage."""
        if self.mending is None:
            return
        shelf = self.mending.shelf()
        if not shelf:
            return
        looked = self.mender.look_over(at, shelf)
        with transaction(self.life.conn):
            if looked.give_up is not None:
                self._store(at, shelf[looked.give_up - 1], place, "giving up on it")
            if looked.next is None or looked.next == looked.give_up:
                return
            chosen = shelf[looked.next - 1]
            if chosen.chosen:
                return
            self.mending.choose(chosen)
            self.life.memory.add_feed(
                at, "did", f"chose to work on {chosen.found.name} next"
            )

    def next_up(self) -> HalfMended | None:
        """What a go at the workbench works on now, if anything (see
        Mending.next_up)."""
        return self.mending.next_up() if self.mending is not None else None

    def told(self, thing: HalfMended) -> list[str]:
        """The thing a go at the workbench worked on, as the note on the go is told
        it: what it is, where it was found and what is wrong with it; its note after
        its last go at it, or that this was its first; and whether this go mended
        it."""
        name, wrong = thing.found.name, thing.found.wrong
        lines = [
            (
                f"What you worked on at the workbench: {name}, which you found "
                f"{self.finding.where(thing.found)}: {wrong}."
            )
        ]
        if thing.had == 0:
            lines.append("This was your first go at mending it.")
        elif thing.note:
            lines.append(f'Your note after your last go at it: "{thing.note}"')
        if thing.last_go:
            lines.append("With this go it is mended: it goes into your collection.")
        else:
            lines.append("It is not mended yet.")
        return lines

    def work(
        self, at: datetime, thing: HalfMended, note: str | None, place: str
    ) -> None:
        """A go at mending `thing`, with the note on it, if it wrote one. Its last
        go mends it: it goes into its collection, and if that is full, the thing it
        chooses there is let go to make room."""
        finds = self.finding.finds
        if self.mending is None or finds is None:
            return
        named = None
        if thing.last_go and finds.collection_full():
            collection = finds.kept()
            number = self.mender.room_in_collection(at, collection, thing.found)
            named = collection[number - 1].name if number is not None else None
        name = thing.found.name
        with transaction(self.life.conn):
            first = not self.mending.mended()
            if thing.last_go:
                self.finding.make_room(at, thing.found, named)
            go = self.mending.work(thing, note, at)
            if go.thing.mended_at is None:
                self.life.memory.add_feed(at, "did", f"worked on {name}")
                return
            # The first thing it ever mends is a big moment.
            self.life.memory.note(
                at, "did", f"mended {name}", place, MENDED_MEMORY_STRENGTH, big=first
            )
        log.info("Mended %s.", name)

    def _store(self, at: datetime, thing: HalfMended, place: str, why: str) -> None:
        """Put `thing` in storage, off the shelf for good, `why` it did."""
        assert self.mending is not None
        self.mending.store(thing, at)
        text = f"put {thing.found.name} in storage, {why}"
        self.life.memory.note(at, "did", text, place, STORE_MEMORY_STRENGTH)
