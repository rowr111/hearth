"""The loop itself: each tick it catches the world up, hands each finished activity
to its part of the loop, asks the mind for next moves when idle, and saves the state."""

import logging
import random
import sqlite3
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from hearth.backups import Backups
from hearth.loop.bookshelf import Bookshelf
from hearth.loop.crafts import Crafting
from hearth.loop.desk import Desk
from hearth.loop.easel import Easel
from hearth.loop.finds import Finding
from hearth.loop.gallery import BENCH, Gallery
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
from hearth.mail.people import People
from hearth.records import Records
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.memory import Memory
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.growth import Snapshot
from hearth.resident.identity import DEFAULT_KEEPER
from hearth.resident.needs import FEELINGS, STRENGTHS, Needs
from hearth.situation import Situation
from hearth.state import (
    ON_THE_BENCH,
    bench_to_json,
    load_state,
    needs_to_json,
    snapshot_from_json,
    snapshot_to_json,
    world_to_json,
)
from hearth.storage import load_state_value, save_state, transaction
from hearth.thinking.mind import Decision
from hearth.thinking.thinkers import Thinkers
from hearth.town.clock import Clock, day_start, real_clock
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

# A go whose effect on mood is among the biggest LOOK_BACK_SHARE of its latest
# LOOK_BACK_OVER (once LOOK_BACK_FROM are measured) makes a memory; only the latest
# count, as its first days swing far more.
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
        watching: Callable[[], Collection[str]] | None = None,
        backups: Backups | None = None,
        rng: random.Random | None = None,
    ) -> None:
        """`records` are the tables it keeps and `thinkers` what it thinks with: a
        part of the loop missing a table or thinker it needs is off, but the finder,
        mender, revisiter, tidier and idea maker fall back to simple rules. Without
        `watching`, gifts are offered to the owner alone. `names` are its own and the
        Keeper's, in every language, never counted toward the fixation ceilings."""
        self.mind = thinkers.mind
        memory = Memory(conn, names=names, mood=lambda: self.needs.mood)
        people = People(conn)
        # What it knows, with the people its life knows.
        knowledge = Knowledge(town, replace(records, people=people), keeper, names)
        world_state, needs = load_state(conn, town)
        needs = needs if needs is not None else Needs.start(clock.now())
        # The world asks the parts below only as it runs, once they are made.
        situation = Situation(
            town,
            clock,
            records,
            able=self,
            weather=lambda: self.outdoors.weather,
            needs=needs,
        )
        world = World(town, clock, world_state, situation)
        self.life = Life(
            conn,
            clock,
            rng if rng is not None else random.Random(),
            keeper,
            world,
            needs,
            memory,
            people,
            knowledge,
            records.growth,
            records.interests,
            records.threads,
            records.nights,
        )
        self.thoughts = Thoughts(conn)
        self.backups = backups
        self.last_decision: Decision | None = None
        self._feeling = _strong_feeling(self.needs)
        # When the state was last saved, in real time.
        self._saved_at: datetime | None = None
        # How the resident was when the activity under way started, for measuring it.
        self._measuring = snapshot_from_json(load_state_value(conn, "measuring"))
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
        self.bookshelf = Bookshelf(life, records.shelf, thinkers.reader)
        self.terminal = Terminal(life, thinkers.looker, records.lookups)
        self.crafting = Crafting(
            life, records.crafts, records.practice, records.know_how, thinkers.writer
        )
        self.gallery = Gallery(
            life,
            self.crafting,
            records.works,
            thinkers.tidier,
            thinkers.revisiter,
            paintings_folder,
        )
        self.desk = Desk(
            life, self.crafting, thinkers.writer, records.diary, records.works
        )
        self.easel = Easel(
            life,
            self.crafting,
            records.works,
            thinkers.painter,
            thinkers.picture_screener,
            paintings_folder,
        )
        self.keyboard = Keyboard(life, self.crafting, records.works, thinkers.composer)
        self.reflecting = Reflecting(
            life,
            self.crafting,
            thinkers.reflector,
            records.character,
            records.diary,
            records.letters,
            records.board,
            records.settled,
            records.views,
            records.works,
        )
        # What finishing an activity does, by what it reads, and by what it makes.
        self._readers: dict[Reading, Callable[[datetime, str], None]] = {
            "diary": self.desk.reread_diary,
            "mail": self.mail.read_mail,
            "finds": self.finding.look_over_finds,
            "notes": self.mail.reread_notes,
            "web": self.terminal.look_up,
            "works": self.gallery.look_over_work,
            "book": self.bookshelf.read_book,
            "mending": self.workbench.look_over,
            "paintings": partial(self.gallery.take_in, reads="paintings"),
            "jukebox": partial(self.gallery.take_in, reads="jukebox"),
            "hollow": self.gifting.look_in_hollow,
        }
        self._makers: dict[Making, Maker] = {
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
        self.mail.screen_waiting(real_clock(clock).now())
        # A pin answered a while ago comes down.
        self.mail.take_down_long_answered(clock.now(), real_clock(clock).now())
        # The weather is asked for by real time, however fast the town runs.
        changed = self.outdoors.check_weather(real_clock(clock).now())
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
            self.backups.back_up_if_due(self.life.conn, real_clock(clock).now())
        self.translating.translate_if_due(real_clock(clock).now())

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
        real = real_clock(self.life.clock).now()
        saved = [
            ("world", world_to_json(self.world.state)),
            ("needs", needs_to_json(self.needs)),
            ("measuring", snapshot_to_json(self._measuring)),
            # The town carries on from here when hearth starts again.
            ("town time", {"at": now.isoformat(), "real": real.isoformat()}),
        ]
        reflected_day = self.reflecting.reflected_day
        if reflected_day is not None:
            saved.append(("reflection", {"day": reflected_day.isoformat()}))
        bench = self.gallery.saved()
        if bench is not None:
            saved.append((ON_THE_BENCH, bench_to_json(bench)))
        happenings = self.outdoors.saved()
        if happenings is not None:
            saved.append(("happenings", happenings))
        with transaction(conn):
            for name, value in saved:
                save_state(conn, name, value, now)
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
                            self.finding.keep_held(event.at, at_bedtime=True)
                            self.reflecting.reflect_if_due(
                                event.at, falling_asleep=True
                            )
                        if event.move.reads in BENCH:
                            self.gallery.sit_down(event.at, event.move.reads)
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
                self._makers[making].make(at, place, activity.doing)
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
        if activity.reads is not None:
            self._readers[activity.reads](at, place)
        if activity.skill:
            self._practice(at, activity, place)
        if activity.tends:
            self.outdoors.tend(activity.tends, at)

    def _practice(self, at: datetime, activity: Activity, place: str) -> None:
        """A go at a craft, and its note on what it made, or on the half-mended
        thing it works on."""
        thing = self.workbench.next_up() if activity.mends else None
        made = (
            self.workbench.told(thing)
            if thing is not None
            else self._made_lines(activity)
        )
        note = self.crafting.practice_go(at, activity, place, made)
        if thing is not None:
            self.workbench.work(at, thing, note, place)

    def _made_lines(self, activity: Activity) -> list[str]:
        """What `activity` made, if anything, as the note on the go is told it."""
        maker = self._makers.get(activity.writes) if activity.writes else None
        return maker.made_lines() if maker is not None else []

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
        self.life.memory.note(at, "noticed", text, place, LOOKED_BACK_STRENGTH)

    # --- What it has it in it to do -------------------------------------------------

    def can_look_up(self) -> bool:
        return self.terminal.can_look_up()

    def can_read(self) -> bool:
        return self.bookshelf.can_read()

    def can_paint(self) -> bool:
        return self.easel.can_paint()

    def can_play(self) -> bool:
        return self.keyboard.can_play()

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
        return real_clock(self.life.clock).now() - self._saved_at >= SAVE_EVERY


def _locked(error: sqlite3.OperationalError) -> bool:
    """Whether an error is SQLite's busy or locked, extended codes too."""
    primary = error.sqlite_errorcode & 0xFF
    return primary in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _strong_feeling(needs: Needs) -> str | None:
    need = needs.strongest()[0]
    for threshold, word in STRENGTHS:
        if needs.levels[need] >= threshold:
            return f"{word} {FEELINGS[need]}"
    return None
