"""The loop: keeps the world, needs and memory moving, and asks the mind to choose.

Every tick it catches the world up, moves the needs along, and records what happened in
the feed and memory. When the resident has nothing under way, it asks the mind for its
next moves. The resident's state is saved as it changes, so a restart carries on where
it left off, catching up on the time the program was stopped.
"""

import logging
import random
import sqlite3
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from hearth.mail.board import Board, BoardError, Pin
from hearth.mail.letters import Letter, LetterError, Letters
from hearth.mail.people import KEEPER, People, name_of
from hearth.making.paintings import (
    PICTURE_SUFFIX,
    SUBJECTS_COMPARED,
    PaintingError,
    painted,
    read_painting,
    resting,
    revised,
    subject_words,
)
from hearth.making.works import (
    FRAMES,
    MOST_OPEN,
    PAINTING,
    WRITING,
    Work,
    WorkError,
    Works,
)
from hearth.reading.books import FINISHED, PUT_DOWN, Book, Shelf
from hearth.remembering.diary import Diary, Entry, excerpt
from hearth.remembering.knowledge import (
    Knowledge,
    Moment,
    craft_key,
    letter_key,
    pin_key,
    place_key,
)
from hearth.remembering.lookups import (
    Lookups,
    Topic,
    sites,
    what_to_look_up,
    what_was_looked_up,
)
from hearth.remembering.memory import PERSON_STRENGTH, Memory, Recollection
from hearth.remembering.nights import Night, Nights
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.character import Character
from hearth.resident.crafts import Craft, Crafts, PracticeNote
from hearth.resident.evidence import borne_out_by
from hearth.resident.growth import Growth, Snapshot
from hearth.resident.identity import DEFAULT_KEEPER
from hearth.resident.interests import (
    MAX_INTERESTS,
    TIRED_CAP,
    TIRED_DAYS,
    TIRED_REST,
    Interests,
)
from hearth.resident.interests import describe as describe_interest
from hearth.resident.knowhow import KnowHow
from hearth.resident.needs import FEELINGS, STRENGTHS, Needs
from hearth.resident.practice import RUST_AFTER, Practice, climbed
from hearth.resident.settled import Settled
from hearth.resident.threads import Threads, describe
from hearth.resident.views import (
    ON_MIND_DAYS,
    SAID_SHOWN,
    SUBJECTS_SHOWN,
    Subject,
    Views,
    interest_key,
    on_its_mind,
)
from hearth.situation import (
    conditions_now,
    had_enough,
    place_notices,
    stale_on,
    to_look_up,
)
from hearth.state import (
    load_state,
    needs_to_json,
    snapshot_from_json,
    snapshot_to_json,
    world_to_json,
)
from hearth.storage import load_state_value, save_state, transaction
from hearth.thinking.finder import FindContext, Finder, ScriptedFinder
from hearth.thinking.happener import Happener, HappeningContext
from hearth.thinking.looking import Looker, LookupContext
from hearth.thinking.mind import Decision, Mind
from hearth.thinking.painting import LookContext, Painter, PaintingContext
from hearth.thinking.pieces import OpenSerial, PieceContext, PieceText
from hearth.thinking.reading import (
    ChoiceContext,
    OnShelf,
    Reader,
    SittingContext,
)
from hearth.thinking.reflection import (
    OnMind,
    Reflection,
    ReflectionContext,
    ReflectionUnavailable,
    Reflector,
    Written,
    memorable,
)
from hearth.thinking.screening import PictureScreener, Screener
from hearth.thinking.translator import Translator
from hearth.thinking.writer import (
    DiaryContext,
    LetterContext,
    PinContext,
    PracticeContext,
    Writer,
)
from hearth.town.chores import Chores
from hearth.town.clock import (
    YEAR_DAYS,
    Clock,
    by_the_hour,
    clock_text,
    day_of,
    part_of_day,
    real_clock,
    real_time,
    reflection_day,
    reflection_span,
    to_local,
    when_text,
)
from hearth.town.finds import Finds, Found, Kind, kind_to_find
from hearth.town.happenings import REPEAT_WITHIN, next_moment
from hearth.town.moves import Activity, Go, Move
from hearth.town.weather import (
    TURNS,
    WETTED,
    WOKEN,
    Weather,
    WeatherSource,
    outdoor_rises,
    still_counts,
    weather_to_json,
)
from hearth.town.world import Event, Town, World
from hearth.translations import Translations
from hearth.words import join

TICK_SECONDS = 1.0
# How often the state is saved even when nothing has changed, in real time, however
# fast the town runs.
SAVE_EVERY = timedelta(minutes=1)
# How often, at most, a batch of what the pages show goes to the translator, in real
# time, and how much text goes in one, in characters.
TRANSLATE_EVERY = timedelta(seconds=30)
TRANSLATE_CHARS = 3000
# How long, in real time, before trying again to check the notes waiting, after one
# could not be checked (the allowance was spent, or the model could not be reached).
SCREEN_AGAIN_AFTER = timedelta(minutes=5)

# Writing a diary entry: how far back in the feed to look for today's events, and how
# many earlier entries to show so the resident keeps its own voice.
FEED_FOR_WRITING = 300
VOICE_ENTRIES = 3

# How strong the memory of rereading an old entry starts.
REREAD_MEMORY_STRENGTH = 0.5
# How strong the memory of a sitting with a book starts.
READ_MEMORY_STRENGTH = 0.5

# How strong the memory of reading a letter starts: letters matter.
LETTER_MEMORY_STRENGTH = 0.7

# How strong the memory of finding something starts, of seeing something, and of
# looking over something it kept.
FIND_MEMORY_STRENGTH = 0.7
SIGHT_MEMORY_STRENGTH = 0.6
LOOK_OVER_MEMORY_STRENGTH = 0.5

# How strong the memory of pinning something, or taking it down, starts.
PIN_MEMORY_STRENGTH = 0.5

# How strong the memory of writing something of its own starts; and how many of
# its latest works the titles of which it is shown at the desk, besides the last.
WORK_MEMORY_STRENGTH = 0.6
TITLES_SHOWN = 8

# How strong the memory of painting something of its own starts; and how many of
# its paintings before the last it is shown at the easel, by title and subject.
PAINTING_MEMORY_STRENGTH = 0.6
PAINTINGS_SHOWN = 8

# How strong the memory of what it found out at the old terminal starts.
LOOKUP_MEMORY_STRENGTH = 0.6

# How strong the memory of coming to a new belief starts.
BELIEF_MEMORY_STRENGTH = 0.6

# How strong the memory of learning something about itself starts.
CHARACTER_MEMORY_STRENGTH = 0.6

# How many earlier days, in brief, the diary and nightly reflection are shown.
EARLIER_NIGHTS = 3

# Falling asleep within this long after the day turns at 4 am still ends the night
# before (sleep is only at night, so in practice from 4 to 5 am).
STILL_LAST_NIGHT = timedelta(hours=8)

# A night's look back that could not be done (the model could not be reached) is
# tried again this long after, in town time.
TRY_REFLECTING_AGAIN_AFTER = timedelta(hours=1)

# How the feed puts opening a thread, and finishing one, by its kind; and how strong
# the memory of finishing one starts.
OPENING = {
    "project": "took on a project",
    "question": "began to wonder",
    "promise": "made a promise",
}
CLOSING = {
    "project": "finished",
    "question": "found an answer",
    "promise": "kept a promise",
}
THREAD_MEMORY_STRENGTH = 0.7

# A wild night (a storm, or a strong wind) wakes it once: this much less rested, and
# a memory this strong. Getting wet outdoors makes a memory this strong.
WOKEN_REST = 0.15
WOKEN_MEMORY_STRENGTH = 0.6
WET_MEMORY_STRENGTH = 0.5

# How strong the memory of a chore running out starts, such as the lamp going out.
CHORE_MEMORY_STRENGTH = 0.5

# The repetition guard (see situation): an activity that feels stale today, after so
# much of it yesterday, eases needs STALE_EASE as much.
STALE_EASE = 0.5

# A promise is remembered from when it is made, as strongly as a memory about
# someone, even a promise to itself: something is waiting on it.
PROMISE_MEMORY_STRENGTH = PERSON_STRENGTH

# How strong the memory of asking to learn a craft starts, and of hearing the answer;
# and how many of its latest notes on a craft it looks back on after a go at it.
ASK_MEMORY_STRENGTH = 0.6
ANSWER_MEMORY_STRENGTH = 0.7
EARLIER_PRACTICE_NOTES = 3

# How strong the memory of setting a craft aside, or taking it up again, starts.
SET_ASIDE_STRENGTH = 0.5
# How strong the memory of working something out about a craft starts.
TIP_STRENGTH = 0.5
# How strong the memory of settling something it said about itself starts, and of
# forming or changing a view.
SETTLED_STRENGTH = 0.5
VIEW_STRENGTH = 0.5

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
        painter: Painter | None = None,
        picture_screener: PictureScreener | None = None,
        paintings_folder: Path | None = None,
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
        waits for the owner. `works` keeps what it makes; without it, it is not
        offered the desk to write at. `shelf` is the den's bookshelf, and `reader`
        reads from it; without both, or with no books fetched onto the shelf, it is
        not offered a book to read. `painter` paints at the workshop's easel,
        `picture_screener` checks each painting before it is kept, and
        `paintings_folder` is where their pictures are kept; without all three, and
        `works`, it is not offered the easel."""
        self.conn = conn
        self.clock = clock
        self.mind = mind
        self.writer = writer
        self.diary = diary
        self.rng = rng if rng is not None else random.Random()
        self.letters = letters
        self.keeper = keeper
        self.board = board
        self.growth = growth
        self.reflector = reflector
        self.character = character
        self.nights = nights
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
        self._let_go: str | None = None
        self.threads = threads
        self.interests = interests
        self.crafts = crafts
        self.weather_source = weather
        # The weather heard before a restart, while it still counts, so the first
        # weather heard is compared with it to tell whether the weather has turned.
        self.weather: Weather | None = (
            still_counts(weather.known, real_clock(clock).now())
            if weather is not None
            else None
        )
        # When the sleep it was last woken from began, so a wild night wakes it once.
        self._woken_from: datetime | None = None
        self.happener = happener
        # When the next happening comes (a random moment, see next_moment), and the
        # happenings of the last few days, which none may be like, kept so a
        # restart neither brings the next one early nor repeats one.
        saved_happenings = load_state_value(conn, "happenings") or {}
        upcoming = saved_happenings.get("next")
        self._next_happening = datetime.fromisoformat(upcoming) if upcoming else None
        self._recent_happenings = [
            (datetime.fromisoformat(at), text)
            for at, text in saved_happenings.get("recent", [])
        ]
        self.practice = practice
        self.know_how = know_how
        self.settled = settled
        self.views = views
        self.looker = looker
        self.lookups = lookups
        self.translator = translator
        self.translations = translations
        # When a batch last went to the translator, in real time, and how many to
        # send one at a time after a batch that failed as a whole, in case one text
        # in it was the trouble.
        self._translated_at: datetime | None = None
        self._one_at_a_time = 0
        self.screener = screener
        # When to try again to check the notes waiting, in real time, after one
        # could not be checked.
        self._screen_after: datetime | None = None
        self.works = works
        # What it made at the desk or the easel just now, if anything, for the note
        # on the go at writing or painting that follows (see _practice_go).
        self._made: Work | None = None
        # What it made of what it painted just now, looking at it, if anything, for
        # the note on the go at painting that follows.
        self._looked: str | None = None
        self.shelf = shelf
        self.reader = reader
        self.painter = painter
        self.picture_screener = picture_screener
        self.paintings_folder = paintings_folder
        self.chores = chores
        if chores is not None:
            chores.start(clock.now())
        # The activities that feel stale, worked out once a day: (day, labels).
        self._stale_on: tuple[date, frozenset[str]] | None = None
        self.memory = Memory(
            conn,
            names=[n for n in (resident_name, keeper) if n],
            mood=lambda: self.needs.mood,
        )
        self.thoughts = Thoughts(conn)
        self.people = People(conn)
        self.knowledge = Knowledge(
            town,
            keeper,
            names=[n for n in (resident_name, keeper) if n],
            finds=finds,
            letters=letters,
            board=board,
            practice=practice,
            crafts=crafts,
            settled=settled,
            views=views,
            people=self.people,
        )
        world_state, needs = load_state(conn, town)
        self.world = World(
            town,
            clock,
            world_state,
            conditions_source=self._conditions,
            extras_source=self._own_activities,
            weather_source=lambda: self.weather,
            chores_source=self._chore_states,
            stale_source=self._stale,
            enough_source=lambda: had_enough(self.needs.recent),
            notices_source=self._place_notices,
        )
        self.needs = needs if needs is not None else Needs.start(clock.now())
        self.last_decision: Decision | None = None
        self._feeling = _strong_feeling(self.needs)
        # When the state was last saved, in real time.
        self._saved_at: datetime | None = None
        # Whether the diary has an entry from an earlier day (once true, always), and
        # the day it last looked for a find still held from an earlier one.
        self._older_diary = False
        self._held_looked_on: date | None = None
        # How the resident was when the activity under way started, for measuring it.
        self._measuring = snapshot_from_json(load_state_value(conn, "measuring"))
        reflected = load_state_value(conn, "reflection") or {}
        self._reflected_day = (
            date.fromisoformat(reflected["day"]) if reflected.get("day") else None
        )
        # A day it could not look back on (the model could not be reached), and when
        # to try again; after a restart, 4 am tries it anyway.
        self._try_again: tuple[date, datetime] | None = None

    def step(self) -> None:
        """One tick of the world."""
        # Friends' notes are checked first, so nothing that follows finds one that
        # has not passed.
        self._screen_waiting(real_clock(self.clock).now())
        # The weather is asked for by real time, however fast the town runs.
        changed = self._check_weather(real_clock(self.clock).now())
        changed |= self._catch_up()
        changed |= self._keep_what_is_still_held(self.clock.now())
        changed |= self._hear_answers(self.clock.now())
        changed |= self._wake_in_a_wild_night(self.clock.now())
        changed |= self._happen(self.clock.now())
        changed |= self._note_chores_run_out(self.clock.now())
        if self.world.idle:
            self._decide()
            changed = True
        self._note_feelings()
        changed |= self._reflect_if_due(self.clock.now())
        if changed or self._save_due():
            self.save()
        self._translate_if_due(real_clock(self.clock).now())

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
        now = self.clock.now()
        real = real_clock(self.clock).now()
        saved = [
            ("world", world_to_json(self.world.state)),
            ("needs", needs_to_json(self.needs)),
            ("measuring", snapshot_to_json(self._measuring)),
            # The town's time, and the real moment, as it was last saved: the town
            # carries on from there when hearth starts again (see carry_on).
            ("town time", {"at": now.isoformat(), "real": real.isoformat()}),
        ]
        if self._reflected_day is not None:
            saved.append(("reflection", {"day": self._reflected_day.isoformat()}))
        if self._next_happening is not None:
            recent = [[at.isoformat(), text] for at, text in self._recent_happenings]
            saved.append(
                (
                    "happenings",
                    {"next": self._next_happening.isoformat(), "recent": recent},
                )
            )
        with transaction(self.conn):
            for name, value in saved:
                save_state(self.conn, name, value, now)
        self._saved_at = real

    def _catch_up(self) -> bool:
        """Catch the world up one step at a time, applying what each step did (mail
        read, a pin written) before the world takes the next, so the next planned
        move is checked against it; then bring the needs up to now. Returns True if
        anything happened."""
        underway = self.world.state.underway
        current = underway.move if underway else None
        place = self.world.state.location
        happened = False
        while events := self.world.update():
            current, place = self._apply(events, current, place)
            happened = True
        self._advance_to_now(current, place)
        return happened

    def _decide(self) -> None:
        if self.translations is not None:
            # What it is told now, as the mind is about to be told it, for the pages
            # to show in their other languages.
            self.translations.keep_told(
                self.clock.now(), self.world.observe().render(), self.needs.describe()
            )
        decision = self.mind.decide(self.world, self.needs)
        self.last_decision = decision
        at = self.clock.now()
        log.info(
            "Considered: %s Chose: %s. Because: %s",
            decision.consider,
            "; ".join(decision.moves),
            decision.because,
        )
        place = self.world.state.location
        # The thought, and what it asked to remember, go in together.
        with transaction(self.conn):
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
        self._let_go = decision.let_go
        current, place = self._apply(self.world.choose(decision.moves), None, place)
        self._advance_to_now(current, place)

    def _screen_waiting(self, now: datetime) -> None:
        """Check the friends' notes waiting to be checked, oldest first, before the
        resident can find them (see screening). When one cannot be checked yet, the
        rest wait with it, and none is tried again until SCREEN_AGAIN_AFTER has
        passed (`now` is real time)."""
        if self.screener is None or self.letters is None:
            return
        if self._screen_after is not None and now < self._screen_after:
            return
        waiting = self.letters.waiting_to_screen()
        if not waiting:
            return
        known = self._people()
        for letter in waiting:
            verdict = self.screener.screen(letter.text)
            if verdict is None:
                self._screen_after = now + SCREEN_AGAIN_AFTER
                return
            self.letters.screened(
                letter, verdict.passes, self.clock.now(), verdict.why or None
            )
            name = name_of(letter.person, known)
            if verdict.passes:
                log.info("A note from %s passed its check.", name)
            else:
                log.info(
                    "A note from %s was held for the owner: %s.", name, verdict.why
                )
        self._screen_after = None

    def _remember_this(self, at: datetime, place: str, words: str) -> None:
        """Remember a moment the mind asked to, unless it has asked enough today; the
        feed's line and the memory go in together."""
        start, _ = reflection_span(reflection_day(at))
        with transaction(self.conn):
            if self.memory.feed_count(WANTED_TO_REMEMBER, start) >= REMEMBER_A_DAY:
                return
            self.memory.add_feed(at, "noticed", f'{WANTED_TO_REMEMBER} "{words}"')
            self.memory.remember(at, place, words, REMEMBER_STRENGTH)

    def _apply(
        self, events: Sequence[Event], current: Move | None, place: str
    ) -> tuple[Move | None, str]:
        """Move the needs along through the events in order, recording each one.

        `current` is what was under way before the first event, and `place` is where
        the resident was, so needs and memories follow what was true at each moment.
        Returns what is under way and where the resident is after the last event.
        """
        for event in events:
            self._advance_needs(
                self.needs, event.at, current, self._weather_rises(place)
            )
            self.memory.record(event, place)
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
                            self._keep_held(event.at, at_bedtime=True)
                            self._reflect_if_due(event.at, falling_asleep=True)
                case "finished":
                    if isinstance(event.move, Activity):
                        self.needs.finished(event.move)
                        self._measure(event.at, event.move, place)
                        if event.move.writes == "diary":
                            self._write_diary(event.at, place, event.move.doing)
                        if event.move.reads == "diary":
                            self._reread_diary(event.at, place)
                        if event.move.reads == "mail":
                            self._read_mail(event.at, place)
                        if event.move.reads == "notes":
                            self._reread_notes(event.at, place)
                        if event.move.reads == "web":
                            self._look_up(event.at, place)
                        if event.move.reads == "works":
                            self._reread_work(event.at, place)
                        if event.move.reads == "book":
                            self._read_book(event.at, place)
                        if event.move.writes == "letter":
                            self._write_letter(event.at, place)
                        if event.move.writes == "pin":
                            self._pin(event.at, place)
                        if event.move.writes == "work":
                            self._write_piece(event.at, place, event.move.doing)
                        if event.move.writes == "painting":
                            self._paint(event.at, place, event.move.doing)
                        if event.move.removes == "pin":
                            self._take_down(event.at, place)
                        if event.move.may_find:
                            self._look_for_finds(event.at, place, event.move)
                        if event.move.with_find == "keep":
                            self._keep_held(event.at)
                        if event.move.with_find == "leave":
                            self._put_back(event.at)
                        if event.move.reads == "finds":
                            self._look_over_finds(event.at, place)
                        if event.move.skill:
                            self._practice_go(event.at, event.move, place)
                        if event.move.tends and self.chores is not None:
                            self.chores.tend(event.move.tends, event.at)
                    current = None
                case "arrived":
                    current = None
                    if isinstance(event.move, Go):
                        place = event.move.destination
                        self._get_wet(event.at, place)
        return current, place

    def _advance_to_now(self, current: Move | None, place: str) -> None:
        """Move the needs along to now, with `current` under way at `place`."""
        self._advance_needs(
            self.needs, self.clock.now(), current, self._weather_rises(place)
        )

    def _measure(self, at: datetime, activity: Activity, place: str) -> None:
        """Record what a finished activity did to mood and needs, against what doing
        nothing for the same time would have done. `place` is where it was done."""
        before, self._measuring = self._measuring, None
        if self.growth is None or before is None or before.activity != activity.label:
            return
        idle = Needs(levels=dict(before.needs), updated_at=before.started_at)
        self._advance_needs(idle, at, None)
        # The measurement, and the memory of looking back on it, go in together.
        with transaction(self.conn):
            self.growth.record(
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
        if self.growth is None or activity.sleep or not effect:
            return
        sleeping = {
            other.label
            for somewhere in self.world.town.places.values()
            for other in self.world.town.activities_in(somewhere)
            if other.sleep
        }
        cutoff = self.growth.unusual_effect(
            LOOK_BACK_SHARE, LOOK_BACK_FROM, LOOK_BACK_OVER, sleeping
        )
        if cutoff is None or abs(effect) < cutoff:
            return
        how = "much better" if effect > 0 else "worse"
        text = f"felt {how} after {activity.doing}"
        self.memory.note(at, "noticed", text, place, LOOKED_BACK_STRENGTH)

    def _translate_if_due(self, now: datetime) -> None:
        """Send the next batch of what the pages show to the translator, at most
        every TRANSLATE_EVERY (`now` is real time) while anything is waiting; the
        translator itself keeps to translating's share of the allowance. A text
        missing from what came back failed. A batch that failed as a whole is sent
        again a text at a time, so only a text that fails alone is counted as
        failing."""
        if self.translator is None or self.translations is None:
            return
        if (
            self._translated_at is not None
            and now - self._translated_at < TRANSLATE_EVERY
        ):
            return
        self._translated_at = now
        alone = self._one_at_a_time > 0
        waiting = self.translations.waiting(0 if alone else TRANSLATE_CHARS)
        if not waiting:
            return
        if alone:
            self._one_at_a_time -= 1
        translated = self.translator.translate(waiting)
        if translated is None:
            return
        texts = [text for text, _ in waiting]
        if not translated and len(texts) > 1:
            self._one_at_a_time = len(texts)
            return
        self.translations.keep(translated, now)
        failed = [text for text in texts if text not in translated]
        if failed:
            self.translations.failed(failed, now)

    def _reflect_if_due(self, now: datetime, falling_asleep: bool = False) -> bool:
        """Reflect once a day: on falling asleep, or at 4 am at the latest.

        Returns True if it reflected.
        """
        if self.reflector is None or self.growth is None:
            return False
        today = reflection_day(now)
        due = today if falling_asleep else today - timedelta(days=1)
        # Falling asleep soon after the day turns at 4 am ends the night of the day
        # before: there is nothing yet to look back on of the day just begun.
        start, _ = reflection_span(today)
        if falling_asleep and now - start < STILL_LAST_NIGHT:
            due = today - timedelta(days=1)
        # A day that could not be looked back on is tried again, once it is time.
        if self._try_again is not None:
            failed, after = self._try_again
            if now < after:
                return False
            due = max(due, failed)
        if self._reflected_day is not None and self._reflected_day >= due:
            return False
        if day_of(due) < 1:  # the town had not begun yet: nothing to look back on
            self._reflected_day = due
            return False
        return self._reflect(due, now)

    def _reflect(self, day: date, at: datetime) -> bool:
        """Look back on a day: update what the resident believes, keep the moments
        that mattered, revise the lines it holds about itself, open, move on and close
        its threads, feed its interests, settle what it said about itself, form and
        change its views of what was on its mind, and keep its summary of the day and
        its notes for tomorrow. Returns False if it could not be done just now."""
        if self.reflector is None or self.growth is None:
            return False
        self._set_aside_idle_crafts(at)
        entries = []
        if self.diary is not None:
            for calendar_day in (day, day + timedelta(days=1)):
                entries += [
                    entry
                    for entry in self.diary.entries_on(calendar_day)
                    if reflection_day(entry.at) == day
                ]
        start, end = reflection_span(day)
        written = self._written_between(start, end)
        notes = self.crafts.notes_between(start, end) if self.crafts else []
        context = ReflectionContext(
            day=day,
            diary_entries=entries,
            stats=self.growth.stats(),
            beliefs=self.growth.beliefs(),
            practice=self.practice.described(at) if self.practice else {},
            memories=memorable(self.memory.memories_between(start, end, at)),
            own_lines=self.character.own_lines() if self.character else (),
            earlier_nights=(
                self.nights.recent(EARLIER_NIGHTS, before=day) if self.nights else ()
            ),
            threads=self.threads.open_threads() if self.threads else (),
            people=self._people(),
            crafts=self._crafts(),
            interests=self.interests.active(day) if self.interests else (),
            own_crafts=self.crafts.own() if self.crafts else (),
            asking=self.crafts.waiting() if self.crafts else None,
            places={key: place.name for key, place in self.world.town.places.items()},
            set_aside=self.crafts.set_aside() if self.crafts else (),
            know_how=(
                {
                    craft: self.know_how.tips(craft)
                    for craft in self._practiced(start, end)
                }
                if self.know_how
                else {}
            ),
            practice_notes=notes,
            faded=self.memory.faded(at),
            written=written,
            settled=self.settled.held() if self.settled else (),
            on_mind=self._on_mind(day, entries, written, notes),
            done=list(self.growth.time_spent(start, end)),
            year_ago=self._year_ago(day),
        )
        try:
            reflection = self.reflector.reflect(context)
        except ReflectionUnavailable:
            # The day is not marked as looked back on, and nothing else of the
            # night's is done, until it can be.
            self._try_again = (day, at + TRY_REFLECTING_AGAIN_AFTER)
            log.info("Will try looking back on day %d again later.", day_of(day))
            return False
        new = []
        # Everything the night changes goes in together, or none of it.
        with transaction(self.conn):
            kept = self.memory.keep_well_recalled(at)
            if reflection is None:
                self._let_lines_fade(at)
                self._let_threads_drift(at)
                self._let_interests_fade(day, at)
                self._hold_and_fade_views(day, at)
            else:
                for keep in reflection.keep:
                    kept += self.memory.keep(keep.memory_id, at, keep.words)
                if reflection.beliefs is not None:
                    new = self.growth.replace_beliefs(reflection.beliefs, at)
                place = self.world.state.location
                for belief in new:
                    text = f'came to believe: "{belief.text}"'
                    self.memory.note(at, "noticed", text, place, BELIEF_MEMORY_STRENGTH)
                self._revise_character(reflection, context, at)
                self._let_lines_fade(at)
                self._revise_threads(reflection, context, at)
                self._let_threads_drift(at)
                self._revise_interests(reflection, context, at)
                self._let_interests_fade(day, at)
                self._ask_for_craft(reflection, context, at)
                self._take_up(reflection, at)
                self._revise_know_how(reflection, context, at)
                self._settle(reflection, context, at)
                self._revise_views(reflection, context, at)
                self._hold_and_fade_views(day, at)
                for half in reflection.half_remembered:
                    self.memory.half_remember(half.memory_id, half.words)
                self._remember_night(day, reflection, at)
        # Only once it is all in is the day looked back on: if it fails partway, it
        # is tried again on a later tick.
        self._try_again = None
        self._reflected_day = day
        if reflection is None:
            log.info(
                "Reflected on day %d; beliefs left as they were; %d memories kept.",
                day_of(day),
                kept,
            )
            return True
        log.info(
            "Reflected on day %d: %d beliefs held, %d new; %d memories kept; %d lines "
            "of its own; %d threads open; %d interests.",
            day_of(day),
            len(self.growth.beliefs()),
            len(new),
            kept,
            len(self.character.own_lines()) if self.character else 0,
            len(self.threads.open_threads()) if self.threads else 0,
            len(self.interests.active(day)) if self.interests else 0,
        )
        return True

    def _revise_interests(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the interests a night's reflection said the day fed, or let go,
        each feed an activity made with how that activity left its mood."""
        if self.interests is None:
            return
        start, end = reflection_span(context.day)
        changes = self.interests.revise(
            reflection.interests,
            reflection.let_go_interests,
            context.day_texts(),
            context.day,
            at,
            cap=self._interest_cap(context.day),
            lifts=self.growth.lifts(start, end) if self.growth else {},
        )
        told = [
            f'caught a spark of interest in "{interest.name}"'
            if interest.stage == "spark"
            else f'became curious about "{interest.name}"'
            for interest in changes.new
        ]
        told += [f'became curious about "{i.name}"' for i in changes.caught]
        told += [f'"{interest.name}" became a hobby' for interest in changes.hobbies]
        told += [
            f'found that "{i.name}" no longer lifts it' for i in changes.unfulfilling
        ]
        told += [f'lost interest in "{interest.name}"' for interest in changes.let_go]
        for text in told:
            self.memory.add_feed(at, "noticed", text)

    def _let_interests_fade(self, day: date, at: datetime) -> None:
        """Let go of the interests nothing has fed for too long, put out the sparks
        nothing fed again, and after days of being tired, set the weakest fading."""
        if self.interests is None:
            return
        fadings = self.interests.fade(day, at)
        told = [f'lost interest in "{interest.name}"' for interest in fadings.dropped]
        told += [f'the spark of "{i.name}" went out' for i in fadings.went_out]
        cap = self._interest_cap(day)
        if cap < MAX_INTERESTS:
            told += [
                f'"{interest.name}" is fading: too tired to keep it up'
                for interest in self.interests.hold_to(cap, day)
            ]
        for text in told:
            self.memory.add_feed(at, "noticed", text)

    def _interest_cap(self, day: date) -> int:
        """How many interests it can keep up: TIRED_CAP after TIRED_DAYS days running
        of being quite tired (the rest need, on average), otherwise all it holds."""
        if self.growth is None:
            return MAX_INTERESTS
        for back in range(TIRED_DAYS):
            start, end = reflection_span(day - timedelta(days=back))
            rest = self.growth.mean_need("rest", start, end)
            if rest is None or rest < TIRED_REST:
                return MAX_INTERESTS
        return TIRED_CAP

    def _described_interests(self, at: datetime) -> list[str]:
        if self.interests is None:
            return []
        return [describe_interest(i) for i in self.interests.active(reflection_day(at))]

    def _revise_threads(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the threads a night's reflection opened, moved on or closed."""
        if self.threads is None:
            return
        changes = self.threads.revise(reflection.threads, context.day_texts(), at)
        for thread in changes.opened:
            text = f'{OPENING[thread.kind]}: "{thread.text}"'
            self.memory.add_feed(at, "noticed", text)
            if thread.kind == "promise":
                self.memory.remember(
                    at,
                    self.world.state.location,
                    text,
                    PROMISE_MEMORY_STRENGTH,
                    person=thread.person,
                )
        for thread in changes.done:
            text = f'{CLOSING[thread.kind]}: "{thread.text}"'
            self.memory.note(
                at,
                "noticed",
                text,
                self.world.state.location,
                THREAD_MEMORY_STRENGTH,
                person=thread.person,
                big=thread.kind == "project",  # a finished project is a big moment
            )
        for thread in changes.given_up:
            self.memory.add_feed(at, "noticed", f'gave up on: "{thread.text}"')
        # Moving a thread on brings back the memories linked to it on earlier
        # nights; then the day's memories it quoted are linked to it too.
        for thread in (*changes.moved, *changes.done):
            self.memory.bring_back(self.threads.memories_of(thread.id), at)
        for thread in (*changes.opened, *changes.moved, *changes.done):
            quoted = [
                memory.id
                for memory in context.memories
                if borne_out_by(thread.evidence, [memory.text])
            ]
            self.threads.link(thread.id, quoted)

    def _let_threads_drift(self, at: datetime) -> None:
        """Let drift closed the threads left untouched for too long."""
        if self.threads is None:
            return
        for thread in self.threads.drift(at):
            log.info(
                'A thread drifted away, last moved on %s: "%s"',
                to_local(thread.moved_at).date(),
                thread.text,
            )

    def _described_threads(self) -> list[str]:
        if self.threads is None:
            return []
        return [describe(t, self._people()) for t in self.threads.open_threads()]

    def _year_ago(self, day: date) -> Night | None:
        """Its look back on the same day of the year before, if it had one."""
        if self.nights is None:
            return None
        return self.nights.on(day - timedelta(days=YEAR_DAYS))

    def _people(self) -> dict[str, str]:
        """The people the resident knows, by internal key."""
        return self.people.known(self.keeper)

    def _crafts(self) -> list[str]:
        """The crafts it can practice somewhere in town, its own among them."""
        return sorted(
            {
                activity.skill
                for place in self.world.town.places.values()
                for activity in self.world.activities_in(place)
                if activity.skill
            }
        )

    def _revise_character(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the lines about itself that a night's reflection gave or let go."""
        if self.character is None:
            return
        revision = self.character.revise(
            reflection.character, reflection.let_go, context.day_texts(), at
        )
        place = self.world.state.location
        for line in revision.added:
            text = f'learned about itself: "{line.text}"'
            self.memory.note(at, "noticed", text, place, CHARACTER_MEMORY_STRENGTH)
        for line in revision.let_go:
            text = f'changed its mind about itself: "{line.text}"'
            self.memory.add_feed(at, "noticed", text)

    def _remember_night(self, day: date, reflection: Reflection, at: datetime) -> None:
        """Keep the day summed up and the notes for tomorrow, which replace the last
        night's notes; new notes show in the feed."""
        if self.nights is None:
            return
        earlier = self.nights.latest()
        self.nights.record(day, at, reflection.summary or "", reflection.notes)
        if reflection.summary:
            log.info("Summed up day %d: %s", day_of(day), reflection.summary)
        carried = set(earlier.notes) if earlier else set()
        for note in reflection.notes:
            if note not in carried:
                self.memory.add_feed(at, "noticed", f'left itself a note: "{note}"')

    def _let_lines_fade(self, at: datetime) -> None:
        """Let fade the lines of its own that nothing has borne out for too long."""
        if self.character is None:
            return
        for line in self.character.drop_unsupported(at):
            log.info(
                'A line of its own faded, last borne out on %s: "%s"',
                to_local(line.borne_out_at).date(),
                line.text,
            )

    def _conditions(self) -> frozenset[str]:
        """Which conditions are true right now (see conditions_now)."""
        today = reflection_day(self.clock.now())
        # Once there is an entry from an earlier day there always is, so the diary's
        # folder need not be looked through again.
        if not self._older_diary and self.diary is not None:
            self._older_diary = self.diary.has_entries_before(today)
        return conditions_now(
            self._older_diary,
            self.letters,
            self.board,
            self.finds,
            self.weather,
            something_to_look_up=self._to_look_up() is not None,
            room_to_write=(
                self.works is not None and self.works.room_today(self.clock.now())
            ),
            has_works=self.works is not None and bool(self.works.latest(1)),
            room_to_read=(
                self.shelf is not None
                and self.reader is not None
                and self.shelf.room_to_read(self.clock.now())
            ),
            room_to_paint=(
                self.works is not None
                and self.painter is not None
                and self.picture_screener is not None
                and self.paintings_folder is not None
                and self.works.room_to_paint(
                    self.clock.now(), lambda moment: real_time(self.clock, moment)
                )
                and self.painter.can_paint()
            ),
        )

    def _to_look_up(self) -> Topic | None:
        """What it could look up at the old terminal now (see to_look_up); nothing
        without a looker, so the terminal is not offered, nor noticed."""
        if self.looker is None:
            return None
        return to_look_up(self.lookups, self.threads, self.interests, self.clock.now())

    # --- The repetition guard -------------------------------------------------------

    def _stale(self) -> frozenset[str]:
        """The labels of the activities that feel stale today, after yesterday."""
        if self.growth is None:
            return frozenset()
        today = reflection_day(self.clock.now())
        if self._stale_on is None or self._stale_on[0] != today:
            self._stale_on = (today, stale_on(today, self.growth, self.world.town))
        return self._stale_on[1]

    def _feels(self, activity: Activity | None) -> Activity | None:
        """The activity as it eases needs today: half as much if it feels stale."""
        if activity is None or activity.label not in self._stale():
            return activity
        eases = {
            need: amount * STALE_EASE for need, amount in activity.satisfies.items()
        }
        return replace(activity, satisfies=eases)

    def _advance_needs(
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

    # --- Happenings and chores -----------------------------------------------------

    def _happen(self, now: datetime) -> bool:
        """Now and then, at a random moment, something small happens that it cannot
        control (see happenings). Returns True if the next moment was set, or
        something happened."""
        if self.happener is None:
            return False
        if self._next_happening is None:
            self._next_happening = next_moment(now, self.rng)
            return True
        if now < self._next_happening:
            return False
        self._next_happening = next_moment(now, self.rng)
        self._recent_happenings = [
            (at, text)
            for at, text in self._recent_happenings
            if now - at < REPEAT_WITHIN
        ]
        underway = self.world.state.underway
        move = underway.move if underway is not None else None
        asleep = isinstance(move, Activity) and move.sleep
        place = self.world.state.location
        context = self._happening_context(now, place, move, asleep)
        happening = self.happener.happen(context, self.rng)
        if happening is None:
            return True
        self._advance_needs(self.needs, now, move, self._weather_rises(place))
        self.needs.nudge(happening.changes)
        with transaction(self.conn):
            self.memory.add_feed(now, "noticed", happening.text)
            if happening.memory is not None:
                self.memory.remember(now, place, happening.text, happening.memory)
        self._recent_happenings.append((now, happening.text))
        log.info("Happened: %s.", happening.text)
        return True

    def _happening_context(
        self, now: datetime, key: str, move: Move | None, asleep: bool
    ) -> HappeningContext:
        """Where it is and how things stand, for what happens now."""
        place = self.world.town.places[key]
        local = to_local(now)
        part = part_of_day(local)
        weather = self.world.weather
        return HappeningContext(
            place=key,
            place_name=place.name,
            description=place.description,
            things=tuple(place.things),
            part=part,
            time=clock_text(local),
            weather=weather.describe(daylight=part != "night") if weather else "",
            asleep=asleep,
            doing=move.doing if move is not None and not asleep else "",
            recent=tuple(text for _, text in self._recent_happenings),
        )

    def _chore_states(self) -> dict[str, str]:
        return self.chores.states(self.clock.now()) if self.chores else {}

    def _place_notices(self, place: str) -> list[str]:
        """What it notices at a place besides its chores (see place_notices)."""
        topic = self._to_look_up()
        return place_notices(
            self.world.town,
            place,
            self.letters,
            self.board,
            self.clock.now(),
            what_to_look_up(topic) if topic is not None else None,
        )

    def _note_chores_run_out(self, now: datetime) -> bool:
        """Put each chore that has just run out in the feed, once, and remember it, all
        at once. Returns True if any had."""
        if self.chores is None:
            return False
        with transaction(self.conn):
            out = self.chores.newly_out(now)
            for chore in out:
                self.memory.note(
                    now,
                    "noticed",
                    chore.out,
                    self.world.state.location,
                    CHORE_MEMORY_STRENGTH,
                )
        return bool(out)

    # --- Weather --------------------------------------------------------------------

    def _check_weather(self, now: datetime) -> bool:
        """Hear the weather when it is due, and note in the feed when it turns.
        Returns True if anything changed."""
        if self.weather_source is None:
            return False
        before, heard = self.weather, self.weather_source.known
        self.weather = self.weather_source.current(now)
        known = self.weather_source.known
        turned = (
            before is not None
            and self.weather is not None
            and self.weather.kind != before.kind
        )
        # What was heard, and the feed's line if it turned, go in together.
        with transaction(self.conn):
            if known is not None and known is not heard:
                save_state(self.conn, "weather", weather_to_json(known), now)
            if turned:
                # The weather keeps real time, but what happens to the resident keeps
                # the town's.
                self.memory.add_feed(
                    self.clock.now(), "noticed", TURNS[self.weather.kind]
                )
        return turned or known is not heard

    def _weather_rises(self, place: str) -> dict[str, float]:
        """How much faster needs rise, per hour, at a place in this weather."""
        at = self.world.town.places.get(place)
        if at is None or not at.outdoors:
            return {}
        return dict(outdoor_rises(self.weather))

    def _get_wet(self, at: datetime, place: str) -> None:
        """Arriving outdoors in rain, snow or a storm wets it, and it remembers."""
        outside = self.world.town.places.get(place)
        if outside is None or not outside.outdoors:
            return
        if self.weather is None or not self.weather.wet:
            return
        text = f"{WETTED[self.weather.kind]} {outside.where}"
        self.memory.note(at, "noticed", text, place, WET_MEMORY_STRENGTH)

    def _wake_in_a_wild_night(self, now: datetime) -> bool:
        """A storm or a strong wind wakes it once a sleep, leaving it less rested.
        Returns True if it woke."""
        underway = self.world.state.underway
        asleep = (
            underway is not None
            and isinstance(underway.move, Activity)
            and underway.move.sleep
        )
        if not asleep or self.weather is None or not self.weather.wild:
            return False
        if self._woken_from == underway.started_at:
            return False
        self._woken_from = underway.started_at
        text = WOKEN["storm" if self.weather.kind == "storm" else "wind"]
        self._advance_needs(self.needs, now, underway.move)
        self.needs.nudge({"rest": WOKEN_REST})
        self.memory.note(
            now, "noticed", text, self.world.state.location, WOKEN_MEMORY_STRENGTH
        )
        return True

    # --- Finds ----------------------------------------------------------------------

    def _look_for_finds(self, at: datetime, place: str, activity: Activity) -> None:
        """Maybe come across something, after an activity that explores: plain code
        decides whether, and which kind; the finder what (see finder)."""
        if self.finds is None or self.finder is None:
            return
        if self.rng.random() >= activity.may_find or not self.finds.may_find(at):
            return
        kind = kind_to_find(self.finds.held() is not None, self.rng)
        context = self._find_context(at, place, activity, kind)
        found = self.finder.find(context, self.rng)
        if found is None:
            return
        find, made_up = found
        if find.kind == "object":
            text, strength = f"found {find.text}", FIND_MEMORY_STRENGTH
        else:
            text, strength = f"saw {find.text}", SIGHT_MEMORY_STRENGTH
        with transaction(self.conn):
            self.finds.record(find, at, made_up)
            self.memory.note(at, "noticed", text, place, strength)
        if made_up:
            log.info("Came across something made up: %s.", find.text)

    def _keep_held(self, at: datetime, at_bedtime: bool = False) -> None:
        """Keep what it is holding, if anything: on choosing to, or because it is
        still in its paws at bedtime. Making room for it, keeping it and remembering
        it go in together, or none of them."""
        if self.finds is None:
            return
        with transaction(self.conn):
            held = self.finds.held()
            if held is None:
                return
            if self.finds.shelf_full():
                if at_bedtime:
                    # It never chose to trade: what it carried home goes back instead.
                    self._put_back(at, shelf_full=True)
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
            self.memory.add_feed(at, "noticed", text)
            # The memory leaves out where: its place is already its cue for recall.
            self.memory.remember(
                at, kept.place, f"kept {kept.name}", FIND_MEMORY_STRENGTH, big=first
            )

    def _keep_what_is_still_held(self, now: datetime) -> bool:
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
        self._keep_held(now, at_bedtime=True)
        return True

    def _make_room(self, at: datetime, held: Found) -> None:
        """Let one thing on the full shelf go, to keep what it holds: the one it
        said, when it chose to keep it, else the one it has paid least mind to."""
        if self.finds is None:
            return
        named = [f for f in self.finds.kept() if f.name == self._let_go]
        going = named[-1] if named else self.finds.least_cared_for()
        self._let_go = None
        if going is None:
            return
        self.finds.let_go(going, at)
        text = f"let {going.name} go to make room for {held.name}"
        self.memory.note(at, "noticed", text, going.place, SIGHT_MEMORY_STRENGTH)
        log.info("Made room on the shelf: let %s go for %s.", going.name, held.name)

    def _put_back(self, at: datetime, shelf_full: bool = False) -> None:
        if self.finds is None:
            return
        with transaction(self.conn):
            left = self.finds.leave_held(at)
            if left is None:
                return
            text = f"put {left.name} back where it was found"
            if shelf_full:
                text += ": the shelf was full"
            self.memory.note(at, "noticed", text, left.place, SIGHT_MEMORY_STRENGTH)

    def _find_context(
        self, at: datetime, key: str, activity: Activity, kind: Kind
    ) -> FindContext:
        """Where it is and how things stand, for what it comes across now."""
        place = self.world.town.places[key]
        local = to_local(at)
        part = part_of_day(local)
        weather = self.world.weather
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

    def _look_over_finds(self, at: datetime, place: str) -> None:
        """Turn over the kept find it has looked at longest ago."""
        if self.finds is None:
            return
        found = self.finds.next_to_look_over()
        if found is None:
            return
        text = f"turned {found.name} over in its paws"
        with transaction(self.conn):
            self.finds.looked_over(found, at)
            self.memory.add_feed(at, "noticed", f"{text}, found {self._where(found)}")
            self.memory.remember(at, place, text, LOOK_OVER_MEMORY_STRENGTH)

    def _where(self, found: Found) -> str:
        place = self.world.town.places.get(found.place)
        return place.where if place is not None else "somewhere"

    def _write_letter(self, at: datetime, place: str) -> None:
        """Write back to one person whose letters have been read but not answered."""
        if self.writer is None or self.letters is None:
            return
        waiting = self.letters.unanswered()
        if not waiting:
            return
        person = waiting[0].person
        answering = [letter for letter in waiting if letter.person == person]
        sender = name_of(person, self._people())
        day = reflection_day(at)
        context = LetterContext(
            now=at,
            sender=sender,
            letters=answering,
            # What they wrote brings back earlier days it touches on, and so do its
            # promises to them.
            recollections=self._recall_for_letter(person, answering, at),
            feelings=self.needs.describe(),
            today=[
                entry
                for entry in self.memory.recent_feed(FEED_FOR_WRITING)
                if reflection_day(entry.at) == day
            ],
            promises=(
                [t.text for t in self.threads.promises_to(person)]
                if self.threads
                else ()
            ),
            interests=self._described_interests(at),
            # What they wrote, and who they are, bring up what it knows; the letters
            # it is answering are already in front of it.
            known=self.knowledge.known(
                Moment(
                    text="\n".join(letter.text for letter in answering),
                    person=person,
                    told=frozenset(letter_key(letter.id) for letter in answering),
                ),
                at,
            ),
        )
        text = self.writer.write_letter(context)
        # The reply, and what it makes of writing it, go in together.
        with transaction(self.conn):
            reply = None
            if text is not None:
                try:
                    reply = self.letters.reply(answering, at, text)
                except LetterError as error:
                    log.info("The reply could not be kept: %s", error)
            if reply is None:
                self.memory.add_feed(
                    at, "did", "sat down to write back but found no words"
                )
                return
            # Both come from the reply, so taking it down takes them too (see hiding).
            self.memory.add_feed(at, "did", f"wrote back to {sender}", letter=reply.id)
            self.memory.remember(
                at,
                place,
                f'wrote back to {sender}: "{excerpt(reply.text)}"',
                LETTER_MEMORY_STRENGTH,
                person=person,
                letter=reply.id,
            )
        log.info("Wrote back to %s (%d words).", sender, len(reply.text.split()))

    def _recall_for_letter(
        self, person: str, answering: Sequence[Letter], at: datetime
    ) -> list[Recollection]:
        """What it remembers when writing back to someone: memories about them,
        those their letters touch on, and those linked to its promises to them."""
        recalled = self.memory.recall_about(
            person, at, cue="\n".join(letter.text for letter in answering)
        )
        if self.threads is not None:
            linked = [
                memory_id
                for thread in self.threads.promises_to(person)
                for memory_id in self.threads.memories_of(thread.id)
            ]
            recalled += self.memory.bring_back(list(dict.fromkeys(linked)), at)
        return sorted(recalled, key=lambda recollection: recollection.at)

    def _read_mail(self, at: datetime, place: str) -> None:
        """Read every letter waiting in the mailbox, and remember each one, all at
        once: if it fails partway, none is read, and they are read on the next visit
        as if for the first time."""
        if self.letters is None:
            return
        with transaction(self.conn):
            waiting = self.letters.unread()
            # The very first note from someone is a big moment.
            heard_from: set[str] = set()
            known = self._people()
            for letter in waiting:
                first = letter.person not in heard_from and not self.letters.read_from(
                    letter.person
                )
                heard_from.add(letter.person)
                sender = name_of(letter.person, known)
                pin = self._pin_answered_by(letter.about_wish)
                if pin is not None:
                    read = f'read {sender}\'s answer to "{pin.text}": "{letter.text}"'
                    remembered = (
                        f'{sender} answered "{excerpt(pin.text)}": '
                        f'"{excerpt(letter.text)}"'
                    )
                    self.board.answered(pin.id, at)
                else:
                    read = f'read a note from {sender}: "{letter.text}"'
                    remembered = f'{sender} wrote: "{excerpt(letter.text)}"'
                # Both come from the letter, so taking it down takes them too.
                self.memory.add_feed(at, "noticed", read, letter=letter.id)
                self.memory.remember(
                    at,
                    place,
                    remembered,
                    LETTER_MEMORY_STRENGTH,
                    person=letter.person,
                    big=first,
                    letter=letter.id,
                )
            self.letters.mark_read(waiting, at)
        log.info("Read %d letters.", len(waiting))

    def _reread_notes(self, at: datetime, place: str) -> None:
        """Reread one of the notes it has had, from anyone, at random, and think of who
        wrote it."""
        if self.letters is None:
            return
        notes = self.letters.read_notes()
        if not notes:
            return
        note = self.rng.choice(notes)
        text = (
            f"reread a note from {name_of(note.person, self._people())}: "
            f'"{excerpt(note.text)}"'
        )
        with transaction(self.conn):
            self.memory.note(
                at,
                "noticed",
                text,
                place,
                REREAD_MEMORY_STRENGTH,
                person=note.person,
                letter=note.id,
            )
            # What it remembers of them comes back, which counts as being reminded.
            self.memory.recall_about(note.person, at, cue=note.text)

    def _look_up(self, at: datetime, place: str) -> None:
        """Look one thing up at the old terminal. What it found goes in the feed,
        with the sites it read it on, and becomes a memory, linked to the question
        it was about, if it was one. When it thinks better of it, as not suiting an
        all-ages town, only that goes in the feed, without the topic, and nothing is
        remembered. The sitting is kept either way, so it counts toward the day's
        (see lookups)."""
        if self.lookups is None:
            return
        topic = self.lookups.next_topic(at, self.threads, self.interests)
        if topic is None:
            return
        context = LookupContext(topic, self.lookups.found_before(topic))
        found = self.looker.look_up(context) if self.looker is not None else None
        done = what_was_looked_up(topic)
        # The sitting, and what it makes of it, go in together.
        with transaction(self.conn):
            if found is None:
                self.lookups.record(at, topic, "hummed")
                self.memory.add_feed(
                    at,
                    "did",
                    "sat at the old terminal, but it only hummed and showed nothing",
                )
                return
            if found.declined:
                self.lookups.record(
                    at, topic, "declined", searches=found.searches, pages=found.pages
                )
                self.memory.add_feed(
                    at, "did", "sat down at the old terminal, then thought better of it"
                )
                return
            self.lookups.record(
                at,
                topic,
                "found",
                found.text,
                found.sources,
                found.searches,
                found.pages,
            )
            on = sites(found.sources)
            self.memory.add_feed(
                at,
                "noticed",
                f'{done}: "{found.text}"' + (f" ({join(on)})" if on else ""),
            )
            memory_id = self.memory.remember(
                at,
                place,
                f'{done} at the old terminal: "{found.text}"',
                LOOKUP_MEMORY_STRENGTH,
            )
            if topic.thread_id is not None and self.threads is not None:
                self.threads.link(topic.thread_id, [memory_id])
        log.info("%s.", done.capitalize())

    def _pin_answered_by(self, about_wish: int | None) -> Pin | None:
        if about_wish is None or self.board is None:
            return None
        return self.board.get(about_wish)

    def _pin(self, at: datetime, place: str) -> None:
        """Pin a wish or a question on the noticeboard."""
        if self.writer is None or self.board is None:
            return
        day = reflection_day(at)
        pinned = self.board.pinned()
        today = [
            entry
            for entry in self.memory.recent_feed(FEED_FOR_WRITING)
            if reflection_day(entry.at) == day
        ]
        noticed = [entry.text for entry in today if entry.kind == "noticed"]
        context = PinContext(
            now=at,
            keeper=self.keeper,
            pinned=pinned,
            feelings=self.needs.describe(),
            today=today,
            interests=self._described_interests(at),
            # What it noticed today, what is pinned already, and where it is bring up
            # what it knows; anyone may read the board, so nothing tied to a person.
            known=self.knowledge.known(
                Moment(
                    text="\n".join(noticed + [pin.text for pin in pinned]),
                    place=place,
                    told=frozenset(pin_key(pin.id) for pin in pinned),
                    public=True,
                ),
                at,
            ),
        )
        written = self.writer.write_pin(context)
        # The pin, and what it makes of pinning it, go in together.
        with transaction(self.conn):
            pin = None
            if written is not None:
                try:
                    pin = self.board.pin(at, written.kind, written.text)
                except BoardError as error:
                    log.info("Nothing pinned: %s", error)
            if pin is None:
                self.memory.add_feed(
                    at,
                    "did",
                    "stood at the noticeboard but could not think what to pin",
                )
                return
            text = f'pinned a {pin.kind} on the noticeboard: "{pin.text}"'
            self.memory.note(at, "did", text, place, PIN_MEMORY_STRENGTH)

    def _take_down(self, at: datetime, place: str) -> None:
        """Take one thing down from the noticeboard."""
        if self.board is None:
            return
        with transaction(self.conn):
            pin = self.board.take_down(at)
            if pin is None:
                return
            answered = ", answered" if pin.answered_at else ""
            text = f'took "{excerpt(pin.text)}" down from the noticeboard{answered}'
            self.memory.note(at, "did", text, place, PIN_MEMORY_STRENGTH)

    def _reread_diary(self, at: datetime, place: str) -> None:
        """Reread an older entry: note what it said, and bring back that day."""
        if self.diary is None:
            return
        into = (
            [i.name for i in self.interests.active(reflection_day(at))]
            if self.interests
            else []
        )
        entry = self.diary.pick_to_reread(reflection_day(at), self.rng, into)
        if entry is None:
            self.memory.add_feed(at, "noticed", "found nothing older in the diary")
            return
        text = (
            f"reread the diary entry written {when_text(entry.at, at)}: "
            f'"{excerpt(entry.text)}"'
        )
        with transaction(self.conn):
            self.memory.note(at, "noticed", text, place, REREAD_MEMORY_STRENGTH)
            brought_back = self.memory.strengthen_day(reflection_day(entry.at), at)
        log.info(
            "Reread an old entry; %d memories from that day came back.", brought_back
        )

    def _reread_work(self, at: datetime, place: str) -> None:
        """Reread something of its own, at random, as the gallery's cabinet keeps
        it: note what it was and what it said, and bring back the day it was
        written."""
        if self.works is None:
            return
        work = self.works.one_older(self.rng, skip=0)
        if work is None:
            return
        serial = self.works.serial(work.serial) if work.serial is not None else None
        if serial is not None:
            what = f'part {work.part} of "{serial.title}", "{work.title}"'
        else:
            what = f'{work.form}, "{work.title}"'
        text = (
            f"reread {what}, written {when_text(work.made_at, at)}: "
            f'"{excerpt(work.body)}"'
        )
        with transaction(self.conn):
            self.memory.note(at, "noticed", text, place, REREAD_MEMORY_STRENGTH)
            brought_back = self.memory.strengthen_day(reflection_day(work.made_at), at)
        log.info(
            "Reread a piece of its own; %d memories from that day came back.",
            brought_back,
        )

    def _read_book(self, at: datetime, place: str) -> None:
        """Read a few pages at the den's bookshelf: of the book it has open, or of
        one it chooses from the shelf (see reading.books and thinking.reading).
        What struck it goes into its feed and memories, with the line it copied
        into its notebook, if one moved it; and whether it put the book down or
        finished it, so the night's look back can make something of it."""
        if self.shelf is None or self.reader is None:
            return
        shelf = self.shelf
        book: Book | None = shelf.open_book()
        if book is None:
            choice = ChoiceContext(
                now=at,
                feelings=self.needs.describe(),
                interests=self._described_interests(at),
                shelf=self._on_shelf(),
            )
            book = self.reader.choose_book(choice)
            if book is None:
                self.memory.add_feed(
                    at, "did", "looked along the bookshelf, but nothing appealed"
                )
                return
        pages = shelf.next_pages(book)
        if pages is None:
            return
        sitting = self.reader.read(
            SittingContext(
                now=at,
                feelings=self.needs.describe(),
                interests=self._described_interests(at),
                pages=pages,
                last_time=shelf.last_struck(book),
            )
        )
        if sitting is None:
            self.memory.add_feed(
                at, "did", f'sat with "{book.title}" but could not settle to it'
            )
            return
        with transaction(self.conn):
            reading = shelf.read(pages, at, sitting.struck, sitting.line, sitting.go_on)
            began = "began" if pages.first else "read on in"
            text = f'{began} "{book.title}" by {book.author}: {sitting.struck}'
            self.memory.note(at, "noticed", text, place, READ_MEMORY_STRENGTH)
            if reading.line is not None:
                self.memory.add_feed(
                    at,
                    "did",
                    f'copied a line from "{book.title}" into its notebook: '
                    f'"{reading.line}"',
                )
            if reading.standing.status == FINISHED:
                self.memory.note(
                    at,
                    "did",
                    f'finished "{book.title}" by {book.author}',
                    place,
                    READ_MEMORY_STRENGTH,
                )
            elif reading.standing.status == PUT_DOWN:
                self.memory.add_feed(at, "did", f'put "{book.title}" down')
        log.info("Read %d characters of %s.", pages.end - pages.start, book.key)

    def _on_shelf(self) -> list[OnShelf]:
        """The books on the shelf, as the resident sees them when choosing one: how
        far into each it has read, and how it stands with it."""
        if self.shelf is None:
            return []
        books = []
        for book in self.shelf.on_shelf():
            standing = self.shelf.standing(book)
            if standing is None:
                books.append(OnShelf(book))
                continue
            books.append(
                OnShelf(
                    book,
                    self.shelf.how_far(book),
                    standing.status,
                    standing.finished,
                )
            )
        return books

    def _write_diary(self, at: datetime, place: str, writing: str) -> None:
        """Write today's diary entry, from what happened today and how it feels.

        `writing` is how the writing activity itself reads ("writing in the diary").
        """
        if self.writer is None or self.diary is None:
            return
        day = reflection_day(at)
        today = [
            entry
            for entry in self.memory.recent_feed(FEED_FOR_WRITING)
            if reflection_day(entry.at) == day
        ]
        noticed = "\n".join(e.text for e in today if e.kind == "noticed")
        context = DiaryContext(
            now=at,
            today=today,
            feelings=self.needs.describe(),
            # What it noticed today brings back earlier days that shared it. What it
            # did is left out: doing the same things again would only bring back
            # the first time it did each one.
            recollections=self.memory.recall(place, at, cue=noticed),
            earlier_entries=self.diary.recent(VOICE_ENTRIES),
            writing=writing,
            earlier_nights=self.nights.recent(EARLIER_NIGHTS) if self.nights else (),
            threads=self._described_threads(),
            interests=self._described_interests(at),
            practice_notes=self._practice_notes_today(at),
            know_how=self._know_how_today(at),
            # What it noticed today, and where it is, bring up what it knows too.
            known=self.knowledge.known(Moment(text=noticed, place=place), at),
            year_ago=self._year_ago(day),
        )
        text = self.writer.write_diary(context)
        if text is None:
            self.memory.add_feed(at, "did", "sat with the diary but found no words")
            return
        self.diary.write(at, text)
        log.info("Wrote a diary entry of %d words.", len(text.split()))

    def _write_piece(self, at: datetime, place: str, writing: str) -> None:
        """Write something of its own at the desk: a piece, or a serial begun or
        gone on with (see making.works and thinking.pieces), from its day and its
        own earlier writing; what it wrote, and what it makes of having written it,
        go in together. Serials untouched too long are let go first. `writing` is
        how the sitting reads ("writing at the desk")."""
        self._made = None
        if self.writer is None or self.works is None:
            return
        for serial in self.works.let_go(at):
            self.memory.add_feed(
                at, "did", f'let "{serial.title}" go, after leaving it so long'
            )
        day = reflection_day(at)
        today = [
            entry
            for entry in self.memory.recent_feed(FEED_FOR_WRITING)
            if reflection_day(entry.at) == day
        ]
        noticed = "\n".join(entry.text for entry in today if entry.kind == "noticed")
        open_serials = self.works.open_serials()
        latest = self.works.latest(TITLES_SHOWN + 1)
        context = PieceContext(
            now=at,
            today=today,
            feelings=self.needs.describe(),
            doing=writing,
            interests=self._described_interests(at),
            threads=self._described_threads(),
            # What it noticed today, and where it is, bring up what it knows;
            # anyone may read what it writes, so nothing tied to a person.
            known=self.knowledge.known(
                Moment(text=noticed, place=place, public=True), at
            ),
            practice_notes=(
                self.crafts.notes("writing", EARLIER_PRACTICE_NOTES)
                if self.crafts
                else ()
            ),
            serials=[
                OpenSerial(serial, next(iter(self.works.parts(serial.id)[-1:]), None))
                for serial in open_serials
            ],
            may_begin=len(open_serials) < MOST_OPEN,
            last=latest[0] if latest else None,
            older=self.works.one_older(self.rng, skip=1),
            titles=[work.title for work in latest[1:]],
        )
        # The go counts toward the day's, whatever comes of it, as it costs.
        self.works.went(WRITING, at)
        written = self.writer.write_piece(context)
        with transaction(self.conn):
            made = None
            if written is not None:
                try:
                    made = self._keep_piece(written, at, place)
                except WorkError as error:
                    log.info("Nothing kept from the desk: %s", error)
            if made is None:
                self.memory.add_feed(
                    at, "did", "sat at the desk but found no words of its own"
                )
                return
            work, text = made
            self.memory.note(at, "did", text, place, WORK_MEMORY_STRENGTH)
        self._made = work
        log.info("Wrote %s of %d words.", work.form, len(work.body.split()))

    def _keep_piece(
        self, written: PieceText, at: datetime, place: str
    ) -> tuple[Work, str]:
        """Keep what it wrote at the desk, putting down first the serial it said it
        would: the work, and how having written it reads in its feed. Raises
        WorkError if it cannot be kept (see making.works)."""
        works = self.works
        assert works is not None
        if written.put_down is not None:
            put_down = works.put_down(written.put_down, at)
            if put_down is not None:
                self.memory.add_feed(
                    at, "did", f'put "{put_down.title}" down, not to go on with it'
                )
        if written.new_serial is not None:
            work = works.start_serial(
                written.new_serial,
                written.form,
                written.so_far,
                written.title,
                written.text,
                at,
                place,
            )
            return work, (
                f'began {written.form}, "{written.new_serial}", with its first '
                f'part, "{work.title}"'
            )
        if written.serial is not None:
            work = works.next_part(
                written.serial,
                written.title,
                written.text,
                written.so_far,
                at,
                place,
                finished=written.finished,
            )
            serial = works.serial(written.serial)
            assert serial is not None
            if serial.ended is not None:
                return work, (
                    f'finished "{serial.title}" with its last part, "{work.title}"'
                )
            return work, f'wrote part {work.part} of "{serial.title}", "{work.title}"'
        work = works.piece(written.form, written.title, written.text, at, place)
        return work, f'wrote {work.form}, "{work.title}"'

    def _paint(self, at: datetime, place: str, doing: str) -> None:
        """Paint something of its own at the easel (see making.paintings and
        thinking.painting), from its day and its own earlier paintings, then step
        back to look at it, and mend it if it likes. It is kept, with its picture,
        only if its subject is not resting (see making.paintings' resting) and the
        picture passes its check (see screening); what it painted goes in its
        memory as it is kept, and up on the gallery's wall if it chose so, looking
        at it (see _hang). `doing` is how the sitting reads ("painting at the
        easel")."""
        self._made = None
        self._looked = None
        works, painter = self.works, self.painter
        if (
            works is None
            or painter is None
            or self.picture_screener is None
            or self.paintings_folder is None
        ):
            return
        day = reflection_day(at)
        today = [
            entry
            for entry in self.memory.recent_feed(FEED_FOR_WRITING)
            if reflection_day(entry.at) == day
        ]
        noticed = "\n".join(entry.text for entry in today if entry.kind == "noticed")
        recent = works.paintings(max(SUBJECTS_COMPARED, PAINTINGS_SHOWN + 1))
        resting_now = resting(work.subject or "" for work in recent[:SUBJECTS_COMPARED])
        context = PaintingContext(
            now=at,
            feelings=self.needs.describe(),
            doing=doing,
            today=today,
            # What it noticed today, and where it is, bring up what it knows;
            # anyone may see what it paints, so nothing tied to a person.
            known=self.knowledge.known(
                Moment(text=noticed, place=place, public=True), at
            ),
            interests=self._described_interests(at),
            threads=self._described_threads(),
            practice_notes=(
                self.crafts.notes("painting", EARLIER_PRACTICE_NOTES)
                if self.crafts
                else ()
            ),
            last=recent[0] if recent else None,
            earlier=recent[1 : PAINTINGS_SHOWN + 1],
            resting=resting_now,
        )
        # The go counts toward the day's, whatever comes of it, as it costs.
        works.went(PAINTING, at)
        made = painter.paint(context)
        if made is None:
            self.memory.add_feed(at, "did", "stood at the easel but nothing came")
            return
        if subject_words(made.subject) & resting_now:
            log.info("Nothing kept from the easel: %s is resting.", made.subject)
            self.memory.add_feed(
                at, "did", "stood at the easel but only the same old things came"
            )
            return
        try:
            painting, unread = read_painting(made.text)
        except PaintingError as error:
            log.info("Nothing kept from the easel: %s", error)
            self.memory.add_feed(at, "did", "stood at the easel but nothing came")
            return
        if unread:
            log.info("%d lines of a painting could not be painted.", len(unread))
        picture = painted(painting)
        title = made.title
        looked = painter.look(
            LookContext(made, painting, unread, picture, works.hanging())
        )
        if looked is not None:
            self._looked = looked.impression or None
            title = looked.title or title
            if looked.changes or looked.add.strip():
                try:
                    painting, unread = revised(painting, looked.changes, looked.add)
                    picture = painted(painting)
                    if unread:
                        log.info(
                            "%d lines it changed or added could not be painted.",
                            len(unread),
                        )
                except PaintingError as error:
                    log.info("Its painting was left as it was: %s", error)
        verdict = self.picture_screener.screen_picture(picture, title)
        if verdict is None or not verdict.passes:
            log.info(
                "A painting was not kept: %s.",
                verdict.why if verdict is not None else "it could not be checked",
            )
            self._looked = None
            self.memory.add_feed(
                at, "did", "painted at the easel, but did not keep what it painted"
            )
            return
        try:
            with transaction(self.conn):
                work = works.painting(
                    made.form, title, made.subject, painting.text(), at, place
                )
                self._keep_picture(work.id, picture)
                self.memory.note(
                    at,
                    "did",
                    f'painted {work.form}, "{work.title}", of {work.subject}',
                    place,
                    PAINTING_MEMORY_STRENGTH,
                )
                if looked is not None and looked.hang:
                    self._hang(work, looked.take_down, at)
        except (WorkError, OSError) as error:
            log.info("Nothing kept from the easel: %s", error)
            self._looked = None
            self.memory.add_feed(
                at, "did", "painted at the easel, but did not keep what it painted"
            )
            return
        self._made = work
        log.info("Painted %s of %d shapes.", work.form, len(painting.shapes))

    def _hang(self, work: Work, take_down: int | None, at: datetime) -> None:
        """Hang the painting `work` in the gallery, as it chose: in the first frame
        free, left to right, or, every frame full, in place of the one it named in
        `take_down`, whose painting goes to art storage. Named no frame there is,
        with none free, it stays in art storage. The feed says what went up, and
        what came down."""
        works = self.works
        assert works is not None
        hanging = works.hanging()
        free = next((f for f in range(1, FRAMES + 1) if f not in hanging), None)
        frame = free if free is not None else take_down
        if frame not in range(1, FRAMES + 1):
            log.info('"%s" was kept in art storage: no frame was free.', work.title)
            return
        down = works.hang(work.id, frame)
        if down is None:
            self.memory.add_feed(at, "did", f'hung "{work.title}" in the gallery')
        else:
            self.memory.add_feed(
                at,
                "did",
                f'took "{down.title}" down to art storage, and hung '
                f'"{work.title}" in its place',
            )

    def _keep_picture(self, number: int, picture: bytes) -> None:
        """Keep a painting's picture as <number>.webp (see making.paintings'
        PICTURE_SUFFIX) in the paintings folder, written whole beside it first, so
        none is ever half written."""
        folder = self.paintings_folder
        assert folder is not None
        folder.mkdir(parents=True, exist_ok=True)
        beside = folder / f"{number}{PICTURE_SUFFIX}.part"
        beside.write_bytes(picture)
        beside.replace(folder / f"{number}{PICTURE_SUFFIX}")

    # --- Crafts ---------------------------------------------------------------------

    def _own_activities(self, place: str) -> tuple[Activity, ...]:
        """What its own crafts add to a place, by the place's key."""
        return self.crafts.activities_at(place) if self.crafts else ()

    def _ask_for_craft(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Ask the owner if it can learn the craft a night's reflection asked for."""
        if self.crafts is None or reflection.new_craft is None:
            return
        craft = self.crafts.ask(reflection.new_craft, context.day_texts(), at)
        if craft is None:
            log.info("An ask to learn %r was not taken.", reflection.new_craft.name)
            return
        text = f"asked {self.keeper} if it could learn {craft.name}"
        self.memory.note(
            at,
            "did",
            text,
            self.world.state.location,
            ASK_MEMORY_STRENGTH,
            person=KEEPER,
        )

    def _hear_answers(self, now: datetime) -> bool:
        """Hear the owner's answers to its asks, each once: what it makes of one and
        that it was told go in together. Returns True if it heard any."""
        if self.crafts is None:
            return False
        heard = self.crafts.untold()
        for craft in heard:
            text = self._answer_text(craft)
            with transaction(self.conn):
                self.memory.note(
                    now,
                    "noticed",
                    text,
                    self.world.state.location,
                    ANSWER_MEMORY_STRENGTH,
                    person=KEEPER,
                    # being told yes to a craft is a big moment
                    big=craft.answer == "yes",
                )
                self.crafts.told(craft, now)
        return bool(heard)

    def _answer_text(self, craft: Craft) -> str:
        if craft.answer == "yes":
            place = self.world.town.places.get(craft.place)
            where = f" {place.where}" if place is not None else ""
            return f"{self.keeper} said yes: it can learn {craft.name}{where}"
        return f"{self.keeper} said no to learning {craft.name}, for now"

    def _practice_go(self, at: datetime, activity: Activity, place: str) -> None:
        """Credit a go at a craft, and write itself a note on how it went if the go
        left no written work of its own, or, if it made a work of its own at the
        desk or the easel, on what it made. `place` is where the go was."""
        if activity.skill is None:
            return
        # The go, a new level, and its tips coming and going go in together; the note
        # after it, which waits on the model, on its own.
        with transaction(self.conn):
            before = self.practice.standing(activity.skill) if self.practice else None
            after = self.practice.go(activity.skill, at) if self.practice else None
            away = before.away(at) if before is not None else None
            # Reaching a new level at a craft is a big moment.
            new_level = climbed(before, after) if after is not None else None
            if new_level is not None:
                self.memory.note(
                    at, "noticed", new_level, place, TIP_STRENGTH, big=True
                )
            if self.know_how is not None:
                # A rusty return makes a few tips hazy; each go after it brings one
                # back.
                if away is not None and away >= RUST_AFTER:
                    self.know_how.go_hazy(activity.skill)
                else:
                    self.know_how.clear_one(activity.skill)
        if activity.writes is not None and activity.writes not in ("work", "painting"):
            return
        self._note_practice(
            at,
            activity,
            standing=after.describe(at) if after is not None else "",
            away_days=away.days if away is not None and away >= RUST_AFTER else None,
            made=self._made_lines(),
        )

    def _made_lines(self) -> list[str]:
        """What it made at the desk or the easel just now, if anything, as the note
        on the go is told it: a painting by its title and subject, and what it made
        of it, looking at it, as the note's model cannot see it."""
        work = self._made
        if work is None:
            return []
        if work.kind == PAINTING:
            called = f'{work.form} of {work.subject} called "{work.title}"'
            lines = [f"What you just painted, {called}."]
            if self._looked:
                lines.append(f"What you made of it, looking at it: {self._looked}")
            return lines
        return [f'What you just wrote, {work.form} called "{work.title}":', work.body]

    def _practiced(self, start: datetime, end: datetime) -> list[str]:
        """The crafts it had a go at from `start` up to `end`, the most practiced
        first."""
        if self.practice is None:
            return []
        return [
            craft
            for craft, standing in self.practice.standings().items()
            if start <= standing.last_go < end
        ]

    def _revise_know_how(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the tips a night's reflection added, reworded or dropped."""
        if self.know_how is None:
            return
        changes = self.know_how.revise(reflection.know_how, context.day_texts(), at)
        for tip in changes.added:
            text = f'worked out something about {tip.craft}: "{tip.text}"'
            self.memory.note(
                at, "noticed", text, self.world.state.location, TIP_STRENGTH
            )
        for tip in changes.dropped:
            text = f'let go of a tip about {tip.craft}: "{tip.text}"'
            self.memory.add_feed(at, "noticed", text)

    def _settle(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in what a night's reflection settled about itself."""
        if self.settled is None:
            return
        changes = self.settled.revise(reflection.settled, context.own_words(), at)
        said = [f'settled something about itself: "{s.text}"' for s in changes.added]
        said += [
            f'changed what it says about {new.about}: "{new.text}"'
            for _, new in changes.replaced
        ]
        for text in said:
            self.memory.note(
                at, "noticed", text, self.world.state.location, SETTLED_STRENGTH
            )

    def _written_between(self, start: datetime, end: datetime) -> list[Written]:
        """What it wrote from `start` until `end` besides its diary: its replies and
        its pins, oldest first."""
        written = []
        if self.letters is not None:
            known = self._people()
            written += [
                Written(
                    letter.at,
                    f"your reply to {name_of(letter.person, known)}",
                    letter.text,
                )
                for letter in self.letters.written_between(start, end)
            ]
        if self.board is not None:
            written += [
                Written(pin.at, f"the {pin.kind} you pinned", pin.text)
                for pin in self.board.pinned_between(start, end)
            ]
        return sorted(written, key=lambda piece: piece.at)

    # --- Views ----------------------------------------------------------------------

    def _subjects(self, day: date) -> list[Subject]:
        """What a view can be about: the town's places, the crafts it has practiced
        or holds as its own, and what it is into."""
        subjects = [
            Subject(
                place_key(key),
                "place",
                place.name,
                tuple(activity.label for activity in self.world.activities_in(place)),
            )
            for key, place in self.world.town.places.items()
        ]
        crafts = set(self.practice.standings()) if self.practice else set()
        if self.crafts is not None:
            crafts |= {craft.name for craft in self.crafts.own()}
        subjects += [
            Subject(craft_key(craft), "craft", craft) for craft in sorted(crafts)
        ]
        if self.interests is not None:
            subjects += [
                Subject(interest_key(interest.id), "interest", interest.name)
                for interest in self.interests.active(day)
            ]
        return subjects

    def _on_mind(
        self,
        day: date,
        entries: Sequence[Entry],
        written: Sequence[Written],
        notes: Sequence[PracticeNote],
    ) -> list[OnMind]:
        """Note what was on its mind today, from its own words, and gather what
        reflection may form a view of or change its mind about: what was on its mind
        today and on enough days lately, or that it already thinks something of."""
        if self.views is None:
            return []
        subjects = self._subjects(day)
        texts = [entry.text for entry in entries] + [piece.text for piece in written]
        noted = [(note.craft, note.text) for note in notes]
        self.views.note_on_mind(day, on_its_mind(subjects, texts, noted))
        lately = self.views.lately(day)
        held = {view.subject: view for view in self.views.current()}
        found = []
        for subject in subjects:
            said, view = lately.get(subject.key), held.get(subject.key)
            if not said or (view is None and len(said) < ON_MIND_DAYS):
                continue
            found.append(
                OnMind(
                    subject.key,
                    subject.kind,
                    subject.name,
                    said[:SAID_SHOWN],
                    f'{view.firmly(day)}: "{view.text}"' if view else None,
                    subject.activities,
                )
            )
        return found[:SUBJECTS_SHOWN]

    def _revise_views(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the views a night's reflection formed or changed."""
        if self.views is None:
            return
        said = {
            item.subject: [text for _, text in item.said] for item in context.on_mind
        }
        names = {item.subject: item.name for item in context.on_mind}
        changes = self.views.revise(reflection.views, said, names, context.day, at)
        told = [
            f'came to think of {view.name}: "{view.text}"' for view in changes.formed
        ]
        told += [
            f'changed its mind about {new.name}: "{new.text}"'
            for _, new in changes.changed
        ]
        for text in told:
            self.memory.note(
                at, "noticed", text, self.world.state.location, VIEW_STRENGTH
            )

    def _hold_and_fade_views(self, day: date, at: datetime) -> None:
        """Its views of what was on its mind today hold up, and those left unthought
        too long lapse."""
        if self.views is None:
            return
        self.views.hold(day)
        for view in self.views.fade(day, at):
            text = f"let go of what it thought of {view.name}"
            self.memory.add_feed(at, "noticed", text)

    def _set_aside_idle_crafts(self, at: datetime) -> None:
        """Set aside the crafts of its own it has not practiced for a while."""
        if self.crafts is None:
            return

        def last_go(name: str) -> datetime | None:
            standing = self.practice.standing(name) if self.practice else None
            return standing.last_go if standing is not None else None

        with transaction(self.conn):
            for craft in self.crafts.set_aside_idle(at, last_go):
                text = f"set {craft.name} aside for now"
                self.memory.note(
                    at, "noticed", text, self.world.state.location, SET_ASIDE_STRENGTH
                )

    def _take_up(self, reflection: Reflection, at: datetime) -> None:
        """Take up again the set-aside craft a night's reflection named, if any."""
        if self.crafts is None or reflection.take_up is None:
            return
        craft = self.crafts.take_up(reflection.take_up, at)
        if craft is None:
            log.info("Could not take up %r again: no room.", reflection.take_up)
            return
        text = f"took up {craft.name} again"
        self.memory.note(at, "did", text, self.world.state.location, SET_ASIDE_STRENGTH)

    def _note_practice(
        self,
        at: datetime,
        activity: Activity,
        standing: str = "",
        away_days: int | None = None,
        made: Sequence[str] = (),
    ) -> None:
        """Write itself a note on how a go at a craft went, and on what it made, if
        it made anything (`made`, as it is told it)."""
        if self.writer is None or self.crafts is None or activity.skill is None:
            return
        craft = activity.skill
        context = PracticeContext(
            now=at,
            craft=craft,
            doing=activity.doing,
            feelings=self.needs.describe(),
            earlier_notes=self.crafts.notes(craft, EARLIER_PRACTICE_NOTES),
            projects=(
                [
                    thread.text
                    for thread in self.threads.open_threads()
                    if thread.kind == "project" and thread.craft == craft
                ]
                if self.threads
                else ()
            ),
            standing=standing,
            away_days=away_days,
            know_how=self.know_how.described(craft) if self.know_how else (),
            made=made,
        )
        text = self.writer.write_practice_note(context)
        with transaction(self.conn):
            note = self.crafts.add_note(at, craft, text) if text is not None else None
            if note is not None:
                self.memory.add_feed(at, "did", f"made a note on how the {craft} went")

    def _know_how_today(self, at: datetime) -> dict[str, list[str]]:
        """The tips it has for each craft it practiced today, in words."""
        if self.know_how is None:
            return {}
        start, _ = reflection_span(reflection_day(at))
        return {
            craft: self.know_how.described(craft)
            for craft in self._practiced(start, at + timedelta(seconds=1))
        }

    def _practice_notes_today(self, at: datetime) -> list[PracticeNote]:
        """The notes on its crafts since today began (days begin at 4 am)."""
        if self.crafts is None:
            return []
        start, _ = reflection_span(reflection_day(at))
        return self.crafts.notes_between(start, at + timedelta(seconds=1))

    def _note_feelings(self) -> None:
        """Put a feeling in the feed only when the strongest feeling changes."""
        feeling = _strong_feeling(self.needs)
        if feeling != self._feeling:
            self._feeling = feeling
            text = f"felt {feeling}" if feeling else "felt at ease"
            self.memory.add_feed(self.clock.now(), "felt", text)

    def _save_due(self) -> bool:
        """Whether SAVE_EVERY has passed, in real time, since the state was saved."""
        if self._saved_at is None:
            return True
        return real_clock(self.clock).now() - self._saved_at >= SAVE_EVERY


def _locked(error: sqlite3.OperationalError) -> bool:
    """Whether a database error is the database being locked by another connection,
    or a read gone stale (both are SQLite's "busy", in its extended codes too)."""
    primary = error.sqlite_errorcode & 0xFF
    return primary in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _easing(move: Move | None) -> Activity | None:
    """The activity easing needs right now, if any. Walking eases nothing."""
    return move if isinstance(move, Activity) else None


def _strong_feeling(needs: Needs) -> str | None:
    need = needs.strongest()[0]
    for threshold, word in STRENGTHS:
        if needs.levels[need] >= threshold:
            return f"{word} {FEELINGS[need]}"
    return None
