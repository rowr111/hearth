"""The loop itself: each tick it hears the weather, catches the world up and sends
each finished activity to the part of the loop that does what it does, asks the mind
for its next moves when nothing is under way, measures what each activity did, looks
back on its days, and saves the resident's state."""

import logging
import random
import sqlite3
import time
from collections.abc import Callable, Collection, Sequence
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
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.making.works import Works
from hearth.reading.books import Shelf
from hearth.remembering.diary import Diary
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.lookups import Lookups
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.character import Character
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth, Snapshot
from hearth.resident.identity import DEFAULT_KEEPER
from hearth.resident.interests import Interests
from hearth.resident.knowhow import KnowHow
from hearth.resident.needs import FEELINGS, STRENGTHS, Needs
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.resident.threads import Threads
from hearth.resident.views import Views
from hearth.situation import Situation, Tables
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
from hearth.thinking.composing import Composer
from hearth.thinking.finder import Finder
from hearth.thinking.gift_ideas import IdeaMaker
from hearth.thinking.happener import Happener
from hearth.thinking.looking import Looker
from hearth.thinking.mending import Mender
from hearth.thinking.mind import Decision, Mind
from hearth.thinking.offering import Offerer
from hearth.thinking.painting import Painter
from hearth.thinking.reading import Reader
from hearth.thinking.reflection import Reflector
from hearth.thinking.revisiting import Revisiter
from hearth.thinking.screening import PictureScreener, Screener
from hearth.thinking.tidying import Tidier
from hearth.thinking.translator import Translator
from hearth.thinking.writer import Writer
from hearth.town.chores import Chores
from hearth.town.clock import Clock, day_start, real_clock
from hearth.town.finds import Finds
from hearth.town.gifts import Offerings
from hearth.town.mending import Mending
from hearth.town.moves import Activity, Go, Making, Move, Reading
from hearth.town.weather import WeatherSource
from hearth.town.world import Event, Town, World
from hearth.translations import Translations

TICK_SECONDS = 1.0
# How often the state is saved even when nothing has changed, in real time, however
# fast the town runs.
SAVE_EVERY = timedelta(minutes=1)

# A moment the mind asks to remember makes a memory this strong, at most
# REMEMBER_A_DAY times a town day, so it stays special.
REMEMBER_STRENGTH = 0.8
REMEMBER_A_DAY = 3
# How the feed's line for such a moment begins, by which they are counted.
WANTED_TO_REMEMBER = "wanted to remember:"

# Looking back on a choice: a go whose effect on mood, either way, was among the
# biggest LOOK_BACK_SHARE of its latest LOOK_BACK_OVER goes (once LOOK_BACK_FROM have
# been measured) makes a memory this strong. Only the latest goes count, so the bar
# follows how its days go now; the first days, while its needs settle, swing far
# more.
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
        mind: Mind,
        writer: Writer | None = None,
        diary: Diary | None = None,
        rng: random.Random | None = None,
        letters: Letters | None = None,
        keeper: str = DEFAULT_KEEPER,
        board: Board | None = None,
        growth: Growth | None = None,
        reflector: Reflector | None = None,
        character: Character | None = None,
        nights: Nights | None = None,
        resident_name: str = "",
        finds: Finds | None = None,
        finder: Finder | None = None,
        threads: Threads | None = None,
        interests: Interests | None = None,
        crafts: Crafts | None = None,
        weather: WeatherSource | None = None,
        happener: Happener | None = None,
        chores: Chores | None = None,
        practice: Practice | None = None,
        know_how: KnowHow | None = None,
        settled: Settled | None = None,
        views: Views | None = None,
        looker: Looker | None = None,
        lookups: Lookups | None = None,
        translator: Translator | None = None,
        translations: Translations | None = None,
        screener: Screener | None = None,
        works: Works | None = None,
        shelf: Shelf | None = None,
        reader: Reader | None = None,
        tidier: Tidier | None = None,
        painter: Painter | None = None,
        picture_screener: PictureScreener | None = None,
        paintings_folder: Path | None = None,
        composer: Composer | None = None,
        mender: Mender | None = None,
        revisiter: Revisiter | None = None,
        offerings: Offerings | None = None,
        offerer: Offerer | None = None,
        idea_maker: IdeaMaker | None = None,
        watching: Callable[[], Collection[str]] | None = None,
        backups: Backups | None = None,
    ) -> None:
        """`resident_name` and `keeper` are names, which never count toward the
        fixation ceiling on what it keeps. `weather` is where the real weather comes
        from, if anywhere. `happener` makes up or picks the small things that happen
        to it now and then, if anything does, and `finder` what it comes across,
        the listed finds if not given,
        `chores` how the town's chores stand, `practice` how it stands at its
        crafts, `know_how` what it has worked out about them, `settled` what it has
        settled about itself, and `views` what it thinks of the places, crafts and
        interests in its life. `looker` looks things up on the web at the old
        terminal, and `lookups` keeps what it looked up there: without `lookups`
        there is nothing to look up, and without a looker it is not offered.
        `translator` translates what the pages show, between ticks, into
        `translations`, where what the mind is told each turn is kept too; without
        both, the pages stay in the language things were written in. `screener`
        checks friends' notes before the resident can find them; without one, each
        waits unchecked. `works` keeps what it makes; without it, it is not
        offered the desk to write at. `shelf` is the den's bookshelf, and `reader`
        reads from it; without both, or with no books fetched onto the shelf, it is
        not offered a book to read. `tidier` tidies the gallery's cabinet as it
        looks over its work; without one, its writing stays loose, and the oldest
        go to the archive past the cabinet's room. `painter` paints at the
        workshop's easel,
        `picture_screener` checks each painting before it is kept, and
        `paintings_folder` is where their pictures are kept; without all three, and
        `works`, it is not offered the easel. `composer` makes up tunes at the
        workshop's keyboard; without it, and `works`, it is not offered the
        keyboard. `mender` makes its choices at the workshop's shelf of half-mended
        things, by simple rules if not given; without `finds`, there is no shelf.
        `revisiter` chooses which of its works shown at the gallery to take in from
        its bench, and takes it in, by simple rules if not given. `offerings`
        keeps the gifts offered each real day, to leave in the willow's hollow,
        and `offerer` makes them up or picks them; without both, nothing is
        offered, and without `finds`, there is no hollow. `idea_maker` thinks up the
        ideas each day's gifts are made with, once a real day (see Gifting); without
        it, the latest kept are used, if any. `watching` says who is watching at the
        front door now, so each friend there is offered gifts of their own (see
        Gifting); without it, only the owner is. `backups` copies the data once a
        real day, after the state is saved; without it, none is made."""
        self.mind = mind
        names = [n for n in (resident_name, keeper) if n]
        memory = Memory(conn, names=names, mood=lambda: self.needs.mood)
        people = People(conn)
        knowledge = Knowledge(
            town,
            keeper,
            names=names,
            finds=finds,
            letters=letters,
            board=board,
            practice=practice,
            crafts=crafts,
            settled=settled,
            views=views,
            people=people,
        )
        world_state, needs = load_state(conn, town)
        needs = needs if needs is not None else Needs.start(clock.now())
        # The world asks the parts below only as it runs, once they are made.
        situation = Situation(
            town,
            clock,
            Tables(
                letters=letters,
                board=board,
                finds=finds,
                works=works,
                mending=Mending(conn) if finds is not None else None,
                crafts=crafts,
                chores=chores,
                shelf=shelf,
                lookups=lookups,
                threads=threads,
                interests=interests,
                growth=growth,
            ),
            able=self,
            diary=diary,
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
            growth,
            interests,
            threads,
            nights,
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
        self.translating = Translating(translator, translations)
        self.outdoors = Outdoors(life, weather, happener, chores)
        self.finding = Finding(life, finds, finder)
        self.workbench = Workbench(life, self.finding, mender)
        self.gifting = Gifting(
            life,
            self.finding,
            offerings,
            offerer,
            idea_maker=idea_maker,
            watching=watching,
        )
        self.mail = Mail(life, letters, board, writer, screener)
        self.bookshelf = Bookshelf(life, shelf, reader)
        self.terminal = Terminal(life, looker, lookups)
        self.crafting = Crafting(life, crafts, practice, know_how, writer)
        self.gallery = Gallery(
            life, self.crafting, works, tidier, revisiter, paintings_folder
        )
        self.desk = Desk(life, self.crafting, writer, diary, works)
        self.easel = Easel(
            life, self.crafting, works, painter, picture_screener, paintings_folder
        )
        self.keyboard = Keyboard(life, self.crafting, works, composer)
        self.reflecting = Reflecting(
            life,
            self.crafting,
            reflector,
            character,
            diary,
            letters,
            board,
            settled,
            views,
            works,
        )
        # What finishing an activity does, by what it reads, and by what it makes
        # (see _finished).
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
        # Friends' notes are checked first, so nothing that follows finds one that
        # has not passed.
        self.mail.screen_waiting(real_clock(clock).now())
        # A pin it has had an answer to for a while comes down, if it is still up.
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
        """Tick until stopped with Ctrl+C. The state is saved however it stops.

        A tick that finds the database locked (by another connection, past the busy
        timeout) has the action it was in undone whole (see transaction) and is
        logged, and the next tick carries on. Any other database error stops it."""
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
            # The town's time, and the real moment, as it was last saved: the town
            # carries on from there when hearth starts again (see carry_on).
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
        """Catch the world up one step at a time, applying what each step did (mail
        read, a pin written) before the world takes the next, so the next planned
        move is checked against it; then bring the needs up to now. Returns True if
        anything happened."""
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
        # What it is told now, as the mind is about to be told it, for the pages
        # to show in their other languages.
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
        """Remember a moment the mind asked to, unless it has asked enough today; the
        feed's line and the memory go in together."""
        memory = self.life.memory
        with transaction(self.life.conn):
            if memory.feed_count(WANTED_TO_REMEMBER, day_start(at)) >= REMEMBER_A_DAY:
                return
            memory.add_feed(at, "noticed", f'{WANTED_TO_REMEMBER} "{words}"')
            memory.remember(at, place, words, REMEMBER_STRENGTH)

    def _apply(
        self, events: Sequence[Event], current: Move | None, place: str
    ) -> tuple[Move | None, str]:
        """Move the needs along through the events in order, recording each one.

        `current` is what was under way before the first event, and `place` is where
        the resident was, so needs and memories follow what was true at each moment.
        Returns what is under way and where the resident is after the last event.
        """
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
        """What finishing an activity at `place` does, by what it does: each part of
        the loop does its share."""
        self.needs.finished(activity)
        self._measure(at, activity, place)
        match activity.writes:
            case "diary":
                self.desk.write_diary(at, place, activity.doing)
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
        # Read once what it may have just found is dealt with, as looking over the
        # half-mended things may come across something too.
        if activity.reads is not None:
            self._readers[activity.reads](at, place)
        if activity.skill:
            self._practice(at, activity, place)
        if activity.tends:
            self.outdoors.tend(activity.tends, at)

    def _practice(self, at: datetime, activity: Activity, place: str) -> None:
        """A go at a craft, and its note on what the go made, if anything; or, for
        a go at the workbench with something on the shelf of half-mended things,
        on the thing it works on, which the go then works on with the note."""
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
        """What it made at the desk, the easel or the keyboard with `activity`, if
        anything, as the note on the go is told it."""
        maker = self._makers.get(activity.writes) if activity.writes else None
        return maker.made_lines() if maker is not None else []

    def _advance_to_now(self, current: Move | None, place: str) -> None:
        """Move the needs along to now, with `current` under way at `place`."""
        self.life.advance_needs(
            self.needs, self.life.clock.now(), current, self.outdoors.rises(place)
        )

    def _measure(self, at: datetime, activity: Activity, place: str) -> None:
        """Record what a finished activity did to mood and needs, against what doing
        nothing for the same time would have done. `place` is where it was done."""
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
        """Looking back on a choice: a go that left it far better or worse off than
        most of its latest goes did makes a memory, of `place`, where it was done.
        Sleep, which always does, is left out."""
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

    # --- What it has it in it to do (see situation's Able) --------------------------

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
    """Whether a database error is the database being locked by another connection,
    or a read gone stale (both are SQLite's "busy", in its extended codes too)."""
    primary = error.sqlite_errorcode & 0xFF
    return primary in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _strong_feeling(needs: Needs) -> str | None:
    need = needs.strongest()[0]
    for threshold, word in STRENGTHS:
        if needs.levels[need] >= threshold:
            return f"{word} {FEELINGS[need]}"
    return None
