"""The resident's crafts (see resident.crafts, practice and knowhow): its goes at
them and its notes on how each went, the crafts of its own it asks the owner to
learn, and hears the answers to, sets aside or takes up again, and what it works out
about them."""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta

from hearth.loop.life import Life
from hearth.mail.people import KEEPER
from hearth.resident.crafts import Craft, Crafts, PracticeNote
from hearth.resident.knowhow import KnowHow
from hearth.resident.practice import RUST_AFTER, Practice, climbed
from hearth.storage import transaction
from hearth.thinking.reflection import ReflectionContext
from hearth.thinking.reflection_answer import Reflection
from hearth.thinking.writer import PracticeContext, Writer
from hearth.town.clock import day_start
from hearth.town.moves import MAKINGS, Activity

# How strong the memory of asking to learn a craft starts, and of hearing the answer;
# and how many of its latest notes on a craft it looks back on after a go at it.
ASK_MEMORY_STRENGTH = 0.6
ANSWER_MEMORY_STRENGTH = 0.7
EARLIER_PRACTICE_NOTES = 3

# How strong the memory of setting a craft aside, or taking it up again, starts.
SET_ASIDE_STRENGTH = 0.5
# How strong the memory of working something out about a craft starts.
TIP_STRENGTH = 0.5

log = logging.getLogger(__name__)


class Crafting:
    def __init__(
        self,
        life: Life,
        crafts: Crafts | None = None,
        practice: Practice | None = None,
        know_how: KnowHow | None = None,
        writer: Writer | None = None,
    ) -> None:
        """`crafts` keeps the crafts of its own and its notes on its goes, which
        `writer` writes, `practice` how it stands at its crafts, and `know_how` what
        it has worked out about them."""
        self.life = life
        self.crafts = crafts
        self.practice = practice
        self.know_how = know_how
        self.writer = writer

    def own_activities(self, place: str) -> tuple[Activity, ...]:
        """What its own crafts add to a place, by the place's key."""
        return self.crafts.activities_at(place) if self.crafts else ()

    def ask(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Ask the owner if it can learn the craft a night's reflection asked for."""
        if self.crafts is None or reflection.new_craft is None:
            return
        craft = self.crafts.ask(reflection.new_craft, context.day_texts(), at)
        if craft is None:
            log.info("An ask to learn %r was not taken.", reflection.new_craft.name)
            return
        text = f"asked {self.life.keeper} if it could learn {craft.name}"
        self.life.memory.note(
            at,
            "did",
            text,
            self.life.world.state.location,
            ASK_MEMORY_STRENGTH,
            person=KEEPER,
        )

    def hear_answers(self, now: datetime) -> bool:
        """Hear the owner's answers to its asks, each once: what it makes of one and
        that it was told go in together. Returns True if it heard any."""
        if self.crafts is None:
            return False
        heard = self.crafts.untold()
        for craft in heard:
            text = self._answer_text(craft)
            with transaction(self.life.conn):
                self.life.memory.note(
                    now,
                    "noticed",
                    text,
                    self.life.world.state.location,
                    ANSWER_MEMORY_STRENGTH,
                    person=KEEPER,
                    # being told yes to a craft is a big moment
                    big=craft.answer == "yes",
                )
                self.crafts.told(craft, now)
        return bool(heard)

    def _answer_text(self, craft: Craft) -> str:
        keeper = self.life.keeper
        if craft.answer == "yes":
            place = self.life.world.town.places.get(craft.place)
            where = f" {place.where}" if place is not None else ""
            return f"{keeper} said yes: it can learn {craft.name}{where}"
        return f"{keeper} said no to learning {craft.name}, for now"

    def practice_go(
        self, at: datetime, activity: Activity, place: str, made: Sequence[str] = ()
    ) -> str | None:
        """Credit a go at a craft, and write itself a note on how it went if the go
        left no written work of its own, or, if it made a work of its own at the
        desk, the easel or the keyboard, on what it made. `place` is where the go
        was, and `made` what it made or mended, as the note is told it. Returns the
        note, if it wrote one."""
        if activity.skill is None:
            return None
        # The go, a new level, and its tips coming and going go in together; the note
        # after it, which waits on the model, on its own.
        with transaction(self.life.conn):
            before = self.practice.standing(activity.skill) if self.practice else None
            after = self.practice.go(activity.skill, at) if self.practice else None
            away = before.away(at) if before is not None else None
            # Reaching a new level at a craft is a big moment.
            new_level = climbed(before, after) if after is not None else None
            if new_level is not None:
                self.life.memory.note(
                    at, "noticed", new_level, place, TIP_STRENGTH, big=True
                )
            if self.know_how is not None:
                # A rusty return makes a few tips hazy; each go after it brings one
                # back.
                if away is not None and away >= RUST_AFTER:
                    self.know_how.go_hazy(activity.skill)
                else:
                    self.know_how.clear_one(activity.skill)
        if activity.writes is not None and activity.writes not in MAKINGS:
            return None
        return self._note_practice(
            at,
            activity,
            standing=after.describe(at) if after is not None else "",
            away_days=away.days if away is not None and away >= RUST_AFTER else None,
            made=made,
        )

    def practiced(self, start: datetime, end: datetime) -> list[str]:
        """The crafts it had a go at from `start` up to `end`, the most practiced
        first."""
        if self.practice is None:
            return []
        return [
            craft
            for craft, standing in self.practice.standings().items()
            if start <= standing.last_go < end
        ]

    def revise_know_how(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the tips a night's reflection added, reworded or dropped."""
        if self.know_how is None:
            return
        changes = self.know_how.revise(reflection.know_how, context.day_texts(), at)
        for tip in changes.added:
            text = f'worked out something about {tip.craft}: "{tip.text}"'
            self.life.memory.note(
                at, "noticed", text, self.life.world.state.location, TIP_STRENGTH
            )
        for tip in changes.dropped:
            text = f'let go of a tip about {tip.craft}: "{tip.text}"'
            self.life.memory.add_feed(at, "noticed", text)

    def set_aside_idle(self, at: datetime) -> None:
        """Set aside the crafts of its own it has not practiced for a while."""
        if self.crafts is None:
            return

        def last_go(name: str) -> datetime | None:
            standing = self.practice.standing(name) if self.practice else None
            return standing.last_go if standing is not None else None

        with transaction(self.life.conn):
            for craft in self.crafts.set_aside_idle(at, last_go):
                text = f"set {craft.name} aside for now"
                self.life.memory.note(
                    at,
                    "noticed",
                    text,
                    self.life.world.state.location,
                    SET_ASIDE_STRENGTH,
                )

    def take_up(self, reflection: Reflection, at: datetime) -> None:
        """Take up again the set-aside craft a night's reflection named, if any."""
        if self.crafts is None or reflection.take_up is None:
            return
        craft = self.crafts.take_up(reflection.take_up, at)
        if craft is None:
            log.info("Could not take up %r again: no room.", reflection.take_up)
            return
        text = f"took up {craft.name} again"
        self.life.memory.note(
            at, "did", text, self.life.world.state.location, SET_ASIDE_STRENGTH
        )

    def _note_practice(
        self,
        at: datetime,
        activity: Activity,
        standing: str = "",
        away_days: int | None = None,
        made: Sequence[str] = (),
    ) -> str | None:
        """Write itself a note on how a go at a craft went, and on what it made or
        mended, if anything (`made`, as it is told it). Returns the note, if it
        wrote one."""
        if self.writer is None or self.crafts is None or activity.skill is None:
            return None
        craft = activity.skill
        threads = self.life.threads
        context = PracticeContext(
            now=at,
            craft=craft,
            doing=activity.doing,
            feelings=self.life.needs.describe(),
            earlier_notes=self.earlier_notes(craft),
            projects=(
                [
                    thread.text
                    for thread in threads.open_threads()
                    if thread.kind == "project" and thread.craft == craft
                ]
                if threads
                else ()
            ),
            standing=standing,
            away_days=away_days,
            know_how=self.know_how.described(craft) if self.know_how else (),
            made=made,
        )
        text = self.writer.write_practice_note(context)
        with transaction(self.life.conn):
            note = self.crafts.add_note(at, craft, text) if text is not None else None
            if note is not None:
                self.life.memory.add_feed(
                    at, "did", f"made a note on how the {craft} went"
                )
        return note.text if note is not None else None

    def keep_note(self, at: datetime, craft: str, text: str) -> PracticeNote | None:
        """Keep a note on `craft` that came of something other than a go at it, as
        taking in its own work from the gallery's bench does: no go is credited,
        and nothing goes in the feed. Returns the note, if it was kept (see
        Crafts.add_note)."""
        if self.crafts is None:
            return None
        return self.crafts.add_note(at, craft, text)

    def earlier_notes(self, craft: str) -> list[PracticeNote]:
        """Its latest notes on a craft, as many as EARLIER_PRACTICE_NOTES."""
        if self.crafts is None:
            return []
        return self.crafts.notes(craft, EARLIER_PRACTICE_NOTES)

    def know_how_today(self, at: datetime) -> dict[str, list[str]]:
        """The tips it has for each craft it practiced today, in words."""
        if self.know_how is None:
            return {}
        return {
            craft: self.know_how.described(craft)
            for craft in self.practiced(day_start(at), at + timedelta(seconds=1))
        }

    def notes_today(self, at: datetime) -> list[PracticeNote]:
        """The notes on its crafts since today began (days begin at 4 am)."""
        if self.crafts is None:
            return []
        return self.crafts.notes_between(day_start(at), at + timedelta(seconds=1))
