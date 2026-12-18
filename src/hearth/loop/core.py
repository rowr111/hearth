"""The loop itself: each tick it catches the world up, hands each finished activity
to its part of the loop, asks the mind for next moves when idle, and saves the state."""

import logging
import random
import sqlite3
import time
from collections.abc import Callable, Collection, Sequence
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from hearth.backups import Backups
from hearth.loop.bench import BENCH, Bench
from hearth.loop.bookshelf import Bookshelf
from hearth.loop.cabinet import WritingCabinet
from hearth.loop.crafts import Crafting
from hearth.loop.desk import Desk
from hearth.loop.easel import Easel
from hearth.loop.finds import Finding
from hearth.loop.gifts import Gifting
from hearth.loop.keyboard import Keyboard
from hearth.loop.life import Life
from hearth.loop.mail import Mail
from hearth.loop.making import Maker
from hearth.loop.night import Reflecting
from hearth.loop.outdoors import Outdoors
from hearth.loop.terminal import Terminal
from hearth.loop.translating import Translating
from hearth.loop.workbench import Workbench
from hearth.records import Records
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.growth import Snapshot
from hearth.resident.identity import DEFAULT_KEEPER
from hearth.resident.needs import NEED_RULES, STRENGTHS, Needs
from hearth.state import (
    HAPPENINGS,
    MEASURING,
    NEEDS,
    ON_THE_BENCH,
    REFLECTION,
    TOWN_TIME,
    WORLD,
    TownTime,
)
from hearth.storage import transaction
from hearth.thinking.mind import Decision
from hearth.thinking.thinkers import Thinkers
from hearth.town.clock import Clock, day_start
from hearth.town.moves import Activity, Go, Making, Move, Reading
from hearth.town.weather import WeatherSource
from hearth.town.world import Event, Town, World

TICK_SECONDS = 1.0
# Saved at least this often, in real time, even when nothing changed.
SAVE_EVERY = timedelta(minutes=1)

# A moment the mind asks to remember makes a memory this strong, at most
# REMEMBER_A_DAY times a town day, so it stays special.
REMEMBER_STRENGTH = 0.8
REMEMBER_A_DAY = 3
# How the feed's line for such a moment begins, by which they are counted.
WANTED_TO_REMEMBER = "wanted to remember:"

# A go among the biggest LOOK_BACK_SHARE of its latest LOOK_BACK_OVER mood effects
# (once LOOK_BACK_FROM are measured) makes a memory; the earliest swing too far.
LOOK_BACK_SHARE = 0.02
LOOK_BACK_FROM = 50
LOOK_BACK_OVER = 200
LOOKED_BACK_STRENGTH = 0.6

log = logging.getLogger(__name__)


class Loop:
    def __init__(
        self,
        conn: sqlite3.Connection,
        town: Town,
        clock: Clock,
        *,
        records: Records,
        thinkers: Thinkers,
        keeper: str = DEFAULT_KEEPER,
        names: Collection[str] = (),
        weather: WeatherSource | None = None,
        paintings_folder: Path | None = None,
        watching: Callable[[], Collection[str]] = frozenset,
        backups: Backups | None = None,
        rng: random.Random | None = None,
    ) -> None:
        """`records` are its tables and `thinkers` what it thinks with: a part missing
        one is off, unless it has simple rules to fall back on. Without `watching`,
        gifts go to the owner alone; `names` never count toward fixation ceilings."""
        self.mind = thinkers.mind
        # Its world asks the parts below only as it runs, once they are made.
        self.life = Life.load(
            conn,
            town,
            clock,
            records,
            keeper=keeper,
            names=names,
            able=self,
            weather=lambda: self.outdoors.weather,
            rng=rng,
        )
        self.thoughts = Thoughts(conn)
        self.backups = backups
        self.last_decision: Decision | None = None
        self._feeling = _strong_feeling(self.needs)
        # When the state was last saved, in real time.
        self._saved_at: datetime | None = None
        # How the resident was when the activity under way started, for measuring it.
        self._measuring = MEASURING.load(conn)
        life = self.life
        self.translating = Translating(thinkers.translator, records.translations)
        self.outdoors = Outdoors(life, weather, thinkers.happener, records.chores)
        self.finding = Finding(life, records.finds, thinkers.finder)
        self.workbench = Workbench(life, self.finding, records.mending, thinkers.mender)
        self.gifting = Gifting(
            life,
            self.finding,
            records.offerings,
            thinkers.offerer,
            idea_maker=thinkers.idea_maker,
            watching=watching,
        )
        self.mail = Mail(
            life, records.letters, records.board, thinkers.writer, thinkers.screener
        )
        # A part lacking a table or thinker it needs is None: off.
        self.bookshelf = (
            Bookshelf(life, records.shelf, thinkers.reader)
            if records.shelf is not None and thinkers.reader is not None
            else None
        )
        self.terminal = (
            Terminal(life, thinkers.looker, records.lookups)
            if thinkers.looker is not None and records.lookups is not None
            else None
        )
        self.crafting = Crafting(
            life, records.crafts, records.practice, records.know_how, thinkers.writer
        )
        self.desk = Desk(
            life, self.crafting, thinkers.writer, records.diary, records.works
        )
        self.bench: Bench | None = None
        self.cabinet: WritingCabinet | None = None
        self.easel: Easel | None = None
        self.keyboard: Keyboard | None = None
        if (works := records.works) is not None:
            self.bench = Bench(
                life, self.crafting, works, thinkers.revisiter, paintings_folder
            )
            self.cabinet = WritingCabinet(life, works, thinkers.tidier)
            painter, screener = thinkers.painter, thinkers.picture_screener
            if (
                painter is not None
                and screener is not None
                and paintings_folder is not None
            ):
                self.easel = Easel(
                    life, self.crafting, works, painter, screener, paintings_folder
                )
            if thinkers.composer is not None:
                self.keyboard = Keyboard(life, self.crafting, works, thinkers.composer)
        self.reflecting = Reflecting(
            life,
            self.crafting,
            thinkers.reflector,
            records.beliefs,
            records.character,
            records.diary,
            records.letters,
            records.board,
            records.settled,
            records.views,
            records.works,
        )
        # What finishing an activity does, by what it reads, and by what it makes;
        # None where that part is off.
        bench = self.bench
        self._readers: dict[Reading, Callable[[datetime, str], None] | None] = {
            "diary": self.desk.reread_diary,
            "mail": self.mail.read_mail,
            "finds": self.finding.look_over_finds,
            "notes": self.mail.reread_notes,
            "web": self.terminal.look_up if self.terminal else None,
            "works": self.cabinet.look_over if self.cabinet else None,
            "book": self.bookshelf.read_book if self.bookshelf else None,
            "mending": self.workbench.look_over,
            "paintings": partial(bench.take_in, reads="paintings") if bench else None,
            "jukebox": partial(bench.take_in, reads="jukebox") if bench else None,
            "hollow": self.gifting.look_in_hollow,
        }
        self._makers: dict[Making, Maker | None] = {
            "work": self.desk,
            "painting": self.easel,
            "tune": self.keyboard,
        }

    @property
    def world(self) -> World:
        return self.life.world

    @property
    def needs(self) -> Needs:
        return self.life.needs

    def step(self) -> None:
        """One tick of the world."""
        clock = self.life.clock
        # Friends' notes are checked first, so nothing after finds an unchecked one.
        self.mail.screen_waiting(clock.real.now())
        # A pin answered a while ago comes down.
        self.mail.take_down_long_answered(clock.now(), clock.real.now())
        # The weather is asked for by real time, however fast the town runs.
        changed = self.outdoors.check_weather(clock.real.now())
        changed |= self._catch_up()
        changed |= self.finding.keep_what_is_still_held(clock.now())
        changed |= self.gifting.offer_today(clock.now())
        changed |= self.gifting.offer_to_a_friend(clock.now())
        changed |= self.crafting.hear_answers(clock.now())
        changed |= self.outdoors.wake_in_a_wild_night(clock.now())
        changed |= self.outdoors.happen(clock.now())
        changed |= self.outdoors.note_chores_run_out(clock.now())
        if self.world.idle:
            self._decide()
            changed = True
        self._note_feelings()
        changed |= self.reflecting.reflect_if_due(clock.now())
        if changed or self._save_due():
            self.save()
        # The backups go by real days, however fast the town runs.
        if self.backups is not None:
            self.backups.back_up_if_due(self.life.conn, clock.real.now())
        self.translating.translate_if_due(clock.real.now())

    def run(self, sleep: Callable[[float], None] = time.sleep) -> None:
        """Tick until stopped with Ctrl+C, saving the state however it stops. A tick
        that finds the database locked is undone, logged and skipped; any other
        database error stops it."""
        try:
            while True:
                try:
                    self.step()
                except sqlite3.OperationalError as error:
                    if not _locked(error):
                        raise
                    log.warning("The database was locked; carrying on: %s", error)
                sleep(TICK_SECONDS)
        except KeyboardInterrupt:
            log.info("Stopping.")
        finally:
            self.save()

    def save(self) -> None:
        conn = self.life.conn
        now = self.life.clock.now()
        real = self.life.clock.real.now()
        reflected_day = self.reflecting.reflected_day
        bench = self.bench.saved() if self.bench is not None else None
        happenings = self.outdoors.saved()
        with transaction(conn):
            WORLD.save(conn, self.world.state, now)
            NEEDS.save(conn, self.needs, now)
            MEASURING.save(conn, self._measuring, now)
            # The town carries on from here when hearth starts again.
            TOWN_TIME.save(conn, TownTime(now, real), now)
            if reflected_day is not None:
                REFLECTION.save(conn, reflected_day, now)
            if bench is not None:
                ON_THE_BENCH.save(conn, bench, now)
            if happenings is not None:
                HAPPENINGS.save(conn, happenings, now)
        self._saved_at = real

    def _catch_up(self) -> bool:
        """Catch the world up a step at a time, applying each before the next is
        checked, then bring the needs to now: whether anything happened."""
        underway = self.world.state.underway
        current = underway.move if underway else None
        place = self.life.place
        happened = False
        while events := self.world.update():
            current, place = self._apply(events, current, place)
            happened = True
        self._advance_to_now(current, place)
        return happened

    def _decide(self) -> None:
        # What the mind is about to be told, kept for translation.
        self.translating.keep_told(self.life.clock.now(), self.world, self.needs)
        decision = self.mind.decide(self.world, self.needs)
        self.last_decision = decision
        at = self.life.clock.now()
        log.info(
            "Considered: %s Chose: %s. Because: %s",
            decision.consider,
            "; ".join(decision.moves),
            decision.because,
        )
        place = self.life.place
        # The thought, and what it asked to remember, go in together.
        with transaction(self.life.conn):
            self.thoughts.record(
                Thought(
                    at=at,
                    place=place,
                    consider=decision.consider,
                    moves=decision.moves,
                    because=decision.because,
                    made_by=decision.made_by,
                )
            )
            if decision.remember is not None:
                self._remember_this(at, place, decision.remember)
        # What it would let go from its full shelf, kept until it keeps what it holds.
        self.finding.let_go = decision.let_go
        current, place = self._apply(self.world.choose(decision.moves), None, place)
        self._advance_to_now(current, place)

    def _remember_this(self, at: datetime, place: str, words: str) -> None:
        """Remember a moment the mind asked to, unless it has asked enough today."""
        memory = self.life.memory
        with transaction(self.life.conn):
            if memory.feed_count(WANTED_TO_REMEMBER, day_start(at)) >= REMEMBER_A_DAY:
                return
            memory.add_feed(at, "noticed", f'{WANTED_TO_REMEMBER} "{words}"')
            memory.remember(at, place, words, REMEMBER_STRENGTH)

    def _apply(
        self, events: Sequence[Event], current: Move | None, place: str
    ) -> tuple[Move | None, str]:
        """Move the needs along through `events`, recording each as of what was
        under way and where: what is under way, and where, after the last."""
        for event in events:
            self.life.advance_needs(
                self.needs, event.at, current, self.outdoors.rises(place)
            )
            self.life.memory.record(event, place)
            log.info("%s", event.text)
            match event.kind:
                case "started":
                    current = event.move
                    if isinstance(event.move, Activity):
                        self._measuring = Snapshot(
                            event.move.label,
                            event.at,
                            self.needs.mood,
                            dict(self.needs.levels),
                        )
                        if event.move.sleep:
                            self.finding.carry_home(event.at)
                            self.reflecting.reflect_on_falling_asleep(event.at)
                        if self.bench is not None and event.move.reads in BENCH:
                            self.bench.sit_down(event.at, event.move.reads)
                case "finished":
                    if isinstance(event.move, Activity):
                        self._finished(event.at, event.move, place)
                    current = None
                case "arrived":
                    current = None
                    if isinstance(event.move, Go):
                        place = event.move.destination
                        self.outdoors.get_wet(event.at, place)
        return current, place

    def _finished(self, at: datetime, activity: Activity, place: str) -> None:
        """What finishing an activity does, each part of the loop its share."""
        self.needs.finished(activity)
        self._measure(at, activity, place)
        made: list[str] = []
        match activity.writes:
            case "diary":
                entry = self.desk.write_diary(at, place, activity.doing)
                if entry is not None:
                    self.translating.queue_diary_entry(entry)
            case "letter":
                self.mail.write_letter(at, place)
            case "pin":
                self.mail.pin(at, place)
            case None:
                pass
            case making:
                if maker := self._makers[making]:
                    made = maker.make(at, place, activity.doing)
        if activity.removes == "pin":
            self.mail.take_down(at, place)
        if activity.may_find:
            self.finding.look_for_finds(at, place, activity)
        match activity.with_find:
            case "keep":
                self.finding.keep_held(at)
            case "leave":
                self.finding.put_back(at)
            case "mend":
                self.workbench.shelve_held(at, place)
            case "eat":
                self.gifting.eat_held(at, place)
        # Read after any find is dealt with, as looking over the mending may find one.
        if activity.reads is not None and (read := self._readers[activity.reads]):
            read(at, place)
        if activity.skill:
            self._practice(at, activity, place, made)
        if activity.tends:
            self.outdoors.tend(activity.tends, at)

    def _practice(
        self, at: datetime, activity: Activity, place: str, made: list[str]
    ) -> None:
        """A go at a craft, and its note on what it `made`, as the note is told it, or
        on the half-mended thing it works on."""
        thing = self.workbench.next_up() if activity.mends else None
        told = self.workbench.told(thing) if thing is not None else made
        note = self.crafting.practice_go(at, activity, place, told)
        if thing is not None:
            self.workbench.work(at, thing, note, place)

    def _advance_to_now(self, current: Move | None, place: str) -> None:
        """Move the needs along to now, with `current` under way at `place`."""
        self.life.advance_needs(
            self.needs, self.life.clock.now(), current, self.outdoors.rises(place)
        )

    def _measure(self, at: datetime, activity: Activity, place: str) -> None:
        """Record what a finished activity did, against doing nothing as long."""
        growth = self.life.growth
        before, self._measuring = self._measuring, None
        if growth is None or before is None or before.activity != activity.label:
            return
        idle = Needs(levels=dict(before.needs), updated_at=before.started_at)
        self.life.advance_needs(idle, at, None)
        # The measurement, and the memory of looking back on it, go in together.
        with transaction(self.life.conn):
            growth.record(
                at,
                activity,
                before,
                self.needs.mood,
                dict(self.needs.levels),
                idle.mood,
            )
            self._look_back(at, activity, self.needs.mood - idle.mood, place)

    def _look_back(
        self, at: datetime, activity: Activity, effect: float, place: str
    ) -> None:
        """A go far better or worse than most of its latest makes a memory; sleep,
        which always is, is left out."""
        growth = self.life.growth
        if growth is None or activity.sleep or not effect:
            return
        cutoff = growth.unusual_effect(
            LOOK_BACK_SHARE,
            LOOK_BACK_FROM,
            LOOK_BACK_OVER,
            self.world.town.sleep_labels(),
        )
        if cutoff is None or abs(effect) < cutoff:
            return
        how = "much better" if effect > 0 else "worse"
        text = f"felt {how} after {activity.doing}"
        self.life.memory.note(at, "noticed", place, text, LOOKED_BACK_STRENGTH)

    # --- What it has it in it to do -------------------------------------------------

    def can_look_up(self) -> bool:
        return self.terminal is not None

    def can_read(self) -> bool:
        return self.bookshelf is not None

    def can_paint(self) -> bool:
        return self.easel is not None and self.easel.can_paint()

    def can_play(self) -> bool:
        return self.keyboard is not None and self.keyboard.can_play()

    def _note_feelings(self) -> None:
        """Put a feeling in the feed only when the strongest feeling changes."""
        feeling = _strong_feeling(self.needs)
        if feeling != self._feeling:
            self._feeling = feeling
            text = f"felt {feeling}" if feeling else "felt at ease"
            self.life.memory.add_feed(self.life.clock.now(), "felt", text)

    def _save_due(self) -> bool:
        """Whether SAVE_EVERY has passed, in real time, since the state was saved."""
        if self._saved_at is None:
            return True
        return self.life.clock.real.now() - self._saved_at >= SAVE_EVERY


def _locked(error: sqlite3.OperationalError) -> bool:
    """Whether an error is SQLite's busy or locked, extended codes too."""
    primary = error.sqlite_errorcode & 0xFF
    return primary in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _strong_feeling(needs: Needs) -> str | None:
    need = needs.strongest()[0]
    for threshold, word in STRENGTHS:
        if needs.levels[need] >= threshold:
            return f"{word} {NEED_RULES[need].feels}"
    return None
