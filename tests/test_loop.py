import logging
import random
import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import pytest
from fakes import FakeScreener

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.loop import (
    REMEMBER_A_DAY,
    REMEMBER_STRENGTH,
    SAVE_EVERY,
    SCREEN_AGAIN_AFTER,
    STALE_EASE,
    TRANSLATE_CHARS,
    TRANSLATE_EVERY,
    TRY_REFLECTING_AGAIN_AFTER,
    WOKEN_REST,
    Loop,
)
from hearth.mail.board import BOARD_SIZE, Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.making.paintings import MOST_A_DAY as MOST_PAINTED_A_DAY
from hearth.making.paintings import painted, read_painting
from hearth.making.works import (
    FRAMES,
    LET_GO_AFTER,
    MOST_A_DAY,
    PAINTING,
    WRITING,
    Works,
)
from hearth.reading.books import MOST_A_DAY as MOST_READINGS_A_DAY
from hearth.reading.books import Book, Shelf
from hearth.remembering.diary import Diary
from hearth.remembering.lookups import BREATHER, Lookups, Source
from hearth.remembering.memory import KEEP_AFTER_DAYS, PERSON_STRENGTH, Memory
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.character import Character, ProposedLine
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.growth import Growth, ProposedBelief, Snapshot
from hearth.resident.identity import Identity
from hearth.resident.interests import TIRED_CAP, Interests, ProposedInterest
from hearth.resident.knowhow import KnowHow, ProposedTip
from hearth.resident.needs import NIGHT_RISES, Needs
from hearth.resident.practice import RUST_AFTER, Practice
from hearth.resident.settled import ProposedStatement, Settled
from hearth.resident.threads import ProposedThread, Threads
from hearth.resident.views import ProposedView, Views
from hearth.situation import ENOUGH_IN_A_ROW
from hearth.state import load_state
from hearth.storage import load_state_value, parse_db_time
from hearth.thinking.happener import ScriptedHappener
from hearth.thinking.looking import LookedUp
from hearth.thinking.mind import FELT, Decision, ScriptedMind
from hearth.thinking.painting import Looked, Painted
from hearth.thinking.pieces import PieceText
from hearth.thinking.reading import Sitting
from hearth.thinking.reflection import Keep, Reflection, ReflectionUnavailable
from hearth.thinking.screening import Verdict
from hearth.thinking.translator import ScriptedTranslator
from hearth.thinking.writer import PinText
from hearth.town.chores import Chores
from hearth.town.clock import (
    YEAR_DAYS,
    ManualClock,
    Pace,
    TownClock,
    day_of,
    reflection_day,
)
from hearth.town.finds import SHELF_SIZE, Find, Finds
from hearth.town.happenings import MIN_GAP, Happening
from hearth.town.moves import NEEDS, Activity
from hearth.town.weather import KEEP_FOR, WET_RISES, Weather
from hearth.town.world import World, load_town
from hearth.translations import Translations

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


MORNING = local(2026, 11, 27, 9)
AFTERNOON = local(2026, 11, 27, 14)


def make_loop(conn, clock, seed=1):
    return Loop(conn, TOWN, clock, ScriptedMind(random.Random(seed)))


def live(loop, clock, hours, tick=timedelta(minutes=1)):
    end = clock.now() + timedelta(hours=hours)
    while clock.now() < end:
        clock.advance(tick)
        loop.step()


def feed(conn, kind=None):
    query = "SELECT kind, text FROM feed ORDER BY id"
    rows = conn.execute(query).fetchall()
    return [row["text"] for row in rows if kind is None or row["kind"] == kind]


def needs_with(at, base=0.1, **levels):
    return Needs(levels={need: levels.get(need, base) for need in NEEDS}, updated_at=at)


# --- A day in the life ------------------------------------------------------------


def test_juniper_lives_a_full_day(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=24)

    did = feed(conn, "did")
    assert sum(text.startswith("finished ") for text in did) > 10
    assert any(text.startswith("arrived ") for text in did)
    assert "finished sleeping" in did
    assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] > 10


def test_juniper_only_ever_picks_moves_on_offer(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock, seed=7)
    live(loop, clock, hours=48)
    assert not [text for text in feed(conn, "did") if text.startswith("could not ")]


def test_feelings_go_in_the_feed_only_when_they_change(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=24)
    felt = feed(conn, "felt")
    assert felt
    assert len(felt) < 24 * 60 / 4  # far fewer than one per tick
    assert all(first != second for first, second in pairwise(felt))


# --- Saving, stopping and restarting ----------------------------------------------


def test_the_state_is_saved_as_it_changes(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    loop.step()
    world, needs = load_state(conn, TOWN)
    assert world == loop.world.state
    assert needs == loop.needs


def test_the_town_s_time_is_saved_for_carrying_on_from_after_a_stop(conn):
    real = ManualClock(MORNING)
    town = TownClock.carry_on(real, 8)
    loop = Loop(conn, TOWN, town, ScriptedMind(random.Random(1)))
    real.advance(timedelta(minutes=30))
    loop.save()
    saved = load_state_value(conn, "town time")
    assert datetime.fromisoformat(saved["at"]) == town.now()
    assert datetime.fromisoformat(saved["real"]) == real.now()


def test_a_restart_carries_on_where_it_left_off(conn):
    clock = ManualClock(MORNING)
    first = make_loop(conn, clock)
    live(first, clock, hours=3)
    first.save()

    second = make_loop(conn, clock)
    assert second.world.state == first.world.state
    assert second.needs == first.needs


def test_a_restart_catches_up_on_the_time_it_was_stopped(conn):
    clock = ManualClock(MORNING)
    first = make_loop(conn, clock)
    live(first, clock, hours=1)
    first.save()
    entries_before = len(feed(conn))

    clock.advance(timedelta(hours=5))
    second = make_loop(conn, clock)
    second.step()
    assert second.needs.updated_at == clock.now()
    assert len(feed(conn)) > entries_before
    assert second.world.state.underway is not None  # finished up and chose again


def test_saving_now_and_then_keeps_to_real_time_however_fast_the_town(conn):
    real = ManualClock(datetime(2026, 11, 28, 5, tzinfo=UTC))
    clock = TownClock(real, [Pace(real.now(), AFTERNOON, 10.0)])  # ten times as fast
    loop = Loop(conn, TOWN, clock, Prefer("take a nap"))
    loop.step()  # chooses a nap, and saves
    saves = []
    loop.save = lambda: saves.append(1)
    for _ in range(10):  # twenty real seconds, over three town minutes of napping
        real.advance(timedelta(seconds=2))
        loop.step()
    assert saves == []
    real.advance(SAVE_EVERY)
    loop.step()
    assert saves == [1]


def test_ctrl_c_saves_and_stops(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    ticks = []

    def sleep(seconds):
        ticks.append(seconds)
        clock.advance(timedelta(seconds=seconds))
        if len(ticks) == 3:
            raise KeyboardInterrupt

    loop.run(sleep=sleep)
    world, needs = load_state(conn, TOWN)
    assert world == loop.world.state
    assert needs.updated_at <= clock.now()


def test_nothing_saved_yet_means_a_fresh_start(conn):
    assert load_state(conn, TOWN) == (None, None)
    loop = make_loop(conn, ManualClock(MORNING))
    assert loop.world.place.key == TOWN.start


# --- The scripted mind ------------------------------------------------------------


def test_the_scripted_mind_eases_the_strongest_need_here():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, rest=0.9)
    )
    assert decision.moves == ("take a nap",)
    assert decision.because == "I feel very tired, so I'll take a nap."
    assert decision.made_by == "scripted"


def test_the_scripted_mind_does_not_overstate_weak_needs():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(world, needs_with(AFTERNOON))
    assert decision.consider == "Nothing in particular calls to me."
    assert decision.because.endswith(" and see what turns up.")


def test_needs_it_barely_feels_do_not_pull_the_scripted_mind():
    world = World(TOWN, ManualClock(AFTERNOON))
    barely_tired = needs_with(AFTERNOON, rest=FELT - 0.05)
    picks = {
        ScriptedMind(random.Random(seed)).decide(world, barely_tired).moves[0]
        for seed in range(30)
    }
    assert len(picks) > 3  # nothing calls, so it picks all sorts, not just naps
    tired = needs_with(AFTERNOON, rest=0.7)
    decision = ScriptedMind(random.Random(1)).decide(world, tired)
    assert decision.moves == ("take a nap",)
    assert decision.because == "I feel quite tired, so I'll take a nap."


def test_the_scripted_mind_walks_next_door_for_what_it_needs():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, expression=0.9)
    )
    assert decision.moves == ("go to the workshop", "tinker at the workbench")


WHITTLE = Activity(
    "practice whittling", "whittling", 30, frozenset(), {"expression": 0.9}
)


def test_the_scripted_mind_walks_off_to_practice_a_craft_of_its_own():
    world = World(
        TOWN,
        ManualClock(AFTERNOON),
        extras_source=lambda key: (WHITTLE,) if key == "workshop" else (),
    )
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, expression=0.9)
    )
    assert decision.moves == ("go to the workshop", "practice whittling")


def test_the_scripted_mind_does_not_walk_off_to_what_it_has_had_enough_of():
    world = World(
        TOWN,
        ManualClock(AFTERNOON),
        enough_source=lambda: frozenset({"tinker at the workbench"}),
    )
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, expression=0.9)
    )
    assert "tinker at the workbench" not in decision.moves


def test_the_scripted_mind_avoids_what_it_just_did():
    world = World(TOWN, ManualClock(AFTERNOON))
    needs = needs_with(AFTERNOON, rest=0.6, quiet=0.6)
    needs.recent = ["take a nap", "take a nap"]
    decision = ScriptedMind(random.Random(1)).decide(world, needs)
    assert decision.moves != ("take a nap",)


@pytest.mark.parametrize("moves", [(), ("a", "b", "c", "d")])
def test_a_decision_has_one_to_three_moves(moves):
    with pytest.raises(ValueError):
        Decision(consider="", moves=moves, because="")


# --- Its thoughts -----------------------------------------------------------------


class Thinks:
    """A mind that reads the database while it thinks, as the Claude mind does while
    it waits for Claude, then chooses `label`, as Claude. `meanwhile` happens while
    it thinks."""

    def __init__(self, conn, label, meanwhile=lambda: None):
        self.conn = conn
        self.label = label
        self.meanwhile = meanwhile

    def decide(self, world, needs):
        self.conn.execute("SELECT name FROM state").fetchall()  # a read, left open
        self.meanwhile()
        return Decision(
            consider="A nap sounds lovely.",
            moves=(self.label,),
            because="I'm sleepy.",
            made_by="claude",
        )


def test_every_choice_keeps_the_thought_behind_it_and_which_mind_made_it(conn):
    loop = Loop(conn, TOWN, ManualClock(AFTERNOON), Thinks(conn, "take a nap"))
    loop.step()
    assert Thoughts(conn).latest(5) == [
        Thought(
            at=AFTERNOON,
            place="home",
            consider="A nap sounds lovely.",
            moves=("take a nap",),
            because="I'm sleepy.",
            made_by="claude",
        )
    ]


def test_the_scripted_mind_s_thoughts_are_kept_as_its_own(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=3)
    thoughts = Thoughts(conn).latest(100)
    assert len(thoughts) > 1
    assert {thought.made_by for thought in thoughts} == {"scripted"}
    assert thoughts[0].because == loop.last_decision.because


def test_a_note_left_while_the_mind_thinks_does_not_stop_the_loop(conn, tmp_path):
    def leave_a_note():
        page = storage.connect(tmp_path / "hearth.sqlite3")  # the note page's
        try:
            Letters(page).leave(KEEPER, AFTERNOON, "Hello from the page!")
        finally:
            page.close()

    mind = Thinks(conn, "take a nap", meanwhile=leave_a_note)
    loop = Loop(conn, TOWN, ManualClock(AFTERNOON), mind)
    loop.step()
    assert len(Thoughts(conn).latest(5)) == 1
    assert Letters(conn).unread()


# --- Writing the diary ------------------------------------------------------------


class ChooseFirst:
    """A mind that always picks one particular move when it is on offer."""

    def __init__(self, label):
        self.label = label

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        label = self.label if self.label in offered else offered[0]
        return Decision(consider="", moves=(label,), because="")


class FakeWriter:
    def __init__(self, text="Today was a good day."):
        self.text = text
        self.contexts = []

    def write_diary(self, context):
        self.contexts.append(context)
        return self.text


def diary_loop(conn, tmp_path, writer):
    clock = ManualClock(AFTERNOON)
    diary = Diary(tmp_path / "diary")
    loop = Loop(
        conn, TOWN, clock, ChooseFirst("write in the diary"), writer=writer, diary=diary
    )
    return loop, clock, diary


def test_finishing_the_diary_writes_an_entry(conn, tmp_path):
    writer = FakeWriter()
    loop, clock, diary = diary_loop(conn, tmp_path, writer)
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()

    [entry] = diary.entries_on(AFTERNOON.date())
    assert entry.text == "Today was a good day."
    [context] = writer.contexts
    assert "finished writing in the diary" in [e.text for e in context.today]
    assert context.feelings == loop.needs.describe()
    assert any(line.startswith(f"{loop.world.place.name}:") for line in context.known)


def test_when_no_words_come_the_feed_says_so(conn, tmp_path):
    loop, clock, diary = diary_loop(conn, tmp_path, FakeWriter(text=None))
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert diary.entries_on(AFTERNOON.date()) == []
    assert "sat with the diary but found no words" in feed(conn, "did")


# --- Writing of its own at the desk -------------------------------------------------


class DeskWriter:
    """A writer at the desk answering with `pieces`, in turn (nothing once they run
    out), keeping what it was given; and noting each go at writing."""

    def __init__(self, *pieces):
        self.pieces = list(pieces)
        self.contexts = []
        self.practice = []

    def write_piece(self, context):
        self.contexts.append(context)
        return self.pieces.pop(0) if self.pieces else None

    def write_practice_note(self, context):
        self.practice.append(context)
        return "Shorter lines next time."


def desk_loop(conn, writer):
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("write something of your own"),
        writer=writer,
        works=Works(conn),
        crafts=Crafts(conn, TOWN),
        practice=Practice(conn),
    )
    return loop, clock


def sit_at_the_desk(loop, clock):
    """Start writing at the desk, and finish."""
    loop.step()
    clock.advance(timedelta(minutes=40))
    loop.step()


def test_at_the_desk_it_writes_a_piece_and_notes_what_it_thinks_of_it(conn):
    writer = DeskWriter(PieceText("a poem", "Heron", "Grey and still."))
    loop, clock = desk_loop(conn, writer)
    sit_at_the_desk(loop, clock)
    [work] = Works(conn).latest(5)
    assert (work.form, work.title, work.body, work.place) == (
        "a poem",
        "Heron",
        "Grey and still.",
        "home",
    )
    assert 'wrote a poem, "Heron"' in feed(conn, "did")
    assert conn.execute(
        "SELECT 1 FROM memories WHERE text = 'wrote a poem, \"Heron\"'"
    ).fetchone()
    [context] = writer.contexts
    assert context.doing == "writing at the desk"
    assert (context.last, context.older, context.serials) == (None, None, [])
    # The note on the go at writing is told what it wrote.
    [note] = writer.practice
    assert note.craft == "writing"
    assert note.made == [
        'What you just wrote, a poem called "Heron":',
        "Grey and still.",
    ]


def test_it_is_shown_its_own_writing_and_open_serials_at_the_desk(conn):
    works = Works(conn)
    works.piece("a poem", "Moss", "Moss on the stones.", MORNING, "home")
    works.start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "Lit.",
        MORNING + timedelta(minutes=1),
        "home",
    )
    writer = DeskWriter(
        PieceText(
            "a little fiction",
            "The Bridge",
            "Then a bridge.",
            serial=1,
            so_far="A lamp, a bridge.",
        )
    )
    loop, clock = desk_loop(conn, writer)
    sit_at_the_desk(loop, clock)
    [context] = writer.contexts
    assert context.last is not None and context.last.title == "The Lamp"
    assert context.older is not None and context.older.title == "Moss"
    [open_serial] = context.serials
    assert (open_serial.serial.title, open_serial.last.title) == (
        "The Lantern Keeper",
        "The Lamp",
    )
    assert 'wrote part 2 of "The Lantern Keeper", "The Bridge"' in feed(conn, "did")
    assert works.serial(1).summary == "A lamp, a bridge."


def test_a_serial_begun_put_down_and_finished_at_the_desk(conn):
    works = Works(conn)
    works.start_serial(
        "Old Thing", "an essay", "It was.", "One", "Once.", MORNING, "home"
    )
    writer = DeskWriter(
        PieceText(
            "a little fiction",
            "The Lamp",
            "Lit.",
            new_serial="The Lantern Keeper",
            so_far="A lamp.",
            put_down=1,
        ),
        PieceText(
            "a little fiction",
            "The End",
            "Out.",
            serial=2,
            so_far="A lamp, out.",
            finished=True,
        ),
    )
    loop, clock = desk_loop(conn, writer)
    sit_at_the_desk(loop, clock)
    did = feed(conn, "did")
    assert 'put "Old Thing" down, not to go on with it' in did
    assert (
        'began a little fiction, "The Lantern Keeper", with its first part, '
        '"The Lamp"' in did
    )
    clock.advance(timedelta(hours=3))
    sit_at_the_desk(loop, clock)
    assert 'finished "The Lantern Keeper" with its last part, "The End"' in feed(
        conn, "did"
    )
    assert works.open_serials() == []


def test_when_nothing_it_writes_can_be_kept_the_feed_says_so(conn):
    works = Works(conn)
    works.piece("a poem", "Heron", "Earlier.", MORNING, "home")
    loop, clock = desk_loop(
        conn, DeskWriter(PieceText("a poem", "heron!", "Grey again."))
    )
    sit_at_the_desk(loop, clock)
    assert "sat at the desk but found no words of its own" in feed(conn, "did")
    assert [work.title for work in works.latest(5)] == ["Heron"]
    # The go still counts toward the day's, as it cost.
    [(at,)] = conn.execute("SELECT at FROM making_goes WHERE kind = 'writing'")
    assert at is not None


def test_the_desk_is_not_offered_once_it_has_had_its_goes_today(conn):
    works = Works(conn)
    for number in range(MOST_A_DAY):
        works.went(WRITING, MORNING + timedelta(minutes=number))
    loop, _ = desk_loop(conn, DeskWriter())
    offered = [move.label for move in loop.world.offered_moves()]
    assert "write something of your own" not in offered
    assert "write in the diary" in offered


def test_a_serial_left_too_long_is_let_go_at_the_desk(conn):
    works = Works(conn)
    works.start_serial(
        "Old Thing",
        "an essay",
        "It was.",
        "One",
        "Once.",
        AFTERNOON - LET_GO_AFTER,
        "home",
    )
    loop, clock = desk_loop(conn, DeskWriter())
    sit_at_the_desk(loop, clock)
    assert 'let "Old Thing" go, after leaving it so long' in feed(conn, "did")
    assert works.open_serials() == []


# --- Looking over its work at the gallery -----------------------------------------


def gallery_loop(conn, clock):
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("look over your work"),
        works=Works(conn),
        rng=random.Random(1),
    )
    loop.world.state.location = "gallery"
    return loop


def look_over_work(conn):
    """Look over its work at the gallery, and finish."""
    clock = ManualClock(AFTERNOON)
    loop = gallery_loop(conn, clock)
    loop.step()
    assert loop.world.state.underway.move.label == "look over your work"
    clock.advance(timedelta(minutes=15))
    loop.step()


def test_at_the_gallery_it_rereads_something_of_its_own(conn):
    when = AFTERNOON - timedelta(days=3)
    Works(conn).piece("a poem", "Heron", "Grey and still. It waited.", when, "home")
    look_over_work(conn)
    reread = 'reread a poem, "Heron", written 3 days ago: "Grey and still."'
    assert feed(conn, "noticed") == [reread]
    assert conn.execute("SELECT 1 FROM memories WHERE text = ?", (reread,)).fetchone()


def test_a_part_of_a_serial_reread_says_which_part_it_is(conn):
    Works(conn).start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "It began.",
        AFTERNOON - timedelta(days=2),
        "home",
    )
    look_over_work(conn)
    assert feed(conn, "noticed") == [
        (
            'reread part 1 of "The Lantern Keeper", "The Lamp", written 2 days ago: '
            '"It began."'
        )
    ]


def test_with_nothing_written_there_is_nothing_to_look_over(conn):
    loop = gallery_loop(conn, ManualClock(AFTERNOON))
    offered = [move.label for move in loop.world.offered_moves()]
    assert "look over your work" not in offered
    Works(conn).piece("a poem", "Heron", "Grey.", MORNING, "home")
    offered = [move.label for move in loop.world.offered_moves()]
    assert "look over your work" in offered


# --- Reading at the den's bookshelf -------------------------------------------------

WALDEN = Book(
    key="henry-david-thoreau-walden",
    title="Walden",
    author="Henry David Thoreau",
    about="A cabin by a pond.",
    kind="nature",
    language="en",
    source="https://standardebooks.org/ebooks/henry-david-thoreau/walden",
)
# A book long enough for a few sittings: ten paragraphs of 700 words.
LONG_BOOK = "\n\n".join(
    "I went to the woods. " + " ".join(["word"] * 695) for _ in range(10)
)


class ShelfReader:
    """A reader that chooses the first book on the shelf, or `chooses` none, and
    makes of each sitting what it is given, in order; it keeps what it was shown."""

    def __init__(self, *sittings, chooses=True):
        self.sittings = list(sittings)
        self.chooses = chooses
        self.choices = []
        self.sat = []

    def choose_book(self, context):
        self.choices.append(context)
        return context.shelf[0].book if self.chooses and context.shelf else None

    def read(self, context):
        self.sat.append(context)
        return self.sittings.pop(0) if self.sittings else None


def reading_loop(conn, tmp_path, reader, text=LONG_BOOK):
    folder = tmp_path / "books"
    folder.mkdir(exist_ok=True)
    if text is not None:
        (folder / f"{WALDEN.key}.txt").write_text(text, encoding="utf-8")
    shelf = Shelf(conn, [WALDEN], folder)
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn, TOWN, clock, ChooseFirst("read a book"), shelf=shelf, reader=reader
    )
    return loop, clock, shelf


def read_a_while(loop, clock):
    """Sit down with a book, and finish."""
    loop.step()
    assert loop.world.state.underway.move.label == "read a book"
    clock.advance(timedelta(minutes=40))
    loop.step()


def test_with_no_books_fetched_reading_is_not_offered(conn, tmp_path):
    loop, _, _ = reading_loop(conn, tmp_path, ShelfReader(), text=None)
    assert "read a book" not in offered(loop)


def test_it_chooses_a_book_and_reads_its_first_pages(conn, tmp_path):
    reader = ShelfReader(Sitting("A cabin of its own.", "I went to the woods.", True))
    loop, clock, shelf = reading_loop(conn, tmp_path, reader)
    read_a_while(loop, clock)
    [choice] = reader.choices
    assert [(on.book, on.status) for on in choice.shelf] == [(WALDEN, None)]
    [sat] = reader.sat
    assert sat.pages.first
    began = 'began "Walden" by Henry David Thoreau: A cabin of its own.'
    assert began in feed(conn, "noticed")
    assert conn.execute("SELECT 1 FROM memories WHERE text = ?", (began,)).fetchone()
    assert (
        'copied a line from "Walden" into its notebook: "I went to the woods."'
        in feed(conn, "did")
    )
    assert shelf.open_book() == WALDEN


def test_it_reads_on_in_the_book_it_has_open(conn, tmp_path):
    reader = ShelfReader(
        Sitting("A cabin.", None, True), Sitting("Beans, now.", None, True)
    )
    loop, clock, _ = reading_loop(conn, tmp_path, reader)
    read_a_while(loop, clock)
    read_a_while(loop, clock)
    assert len(reader.choices) == 1
    second = reader.sat[1]
    assert (second.pages.first, second.last_time) == (False, "A cabin.")
    assert 'read on in "Walden" by Henry David Thoreau: Beans, now.' in feed(
        conn, "noticed"
    )


def test_a_book_put_down_is_no_longer_the_one_open(conn, tmp_path):
    reader = ShelfReader(Sitting("Not for today.", None, False))
    loop, clock, shelf = reading_loop(conn, tmp_path, reader)
    read_a_while(loop, clock)
    assert 'put "Walden" down' in feed(conn, "did")
    assert shelf.open_book() is None


def test_a_book_read_to_its_end_is_finished(conn, tmp_path):
    reader = ShelfReader(Sitting("Short and sweet.", None, True))
    loop, clock, shelf = reading_loop(conn, tmp_path, reader, text="A short book.")
    read_a_while(loop, clock)
    finished = 'finished "Walden" by Henry David Thoreau'
    assert finished in feed(conn, "did")
    assert conn.execute("SELECT 1 FROM memories WHERE text = ?", (finished,)).fetchone()
    assert shelf.open_book() is None


def test_when_nothing_on_the_shelf_appeals_nothing_is_read(conn, tmp_path):
    reader = ShelfReader(chooses=False)
    loop, clock, _ = reading_loop(conn, tmp_path, reader)
    read_a_while(loop, clock)
    assert "looked along the bookshelf, but nothing appealed" in feed(conn, "did")
    assert reader.sat == []


def test_reading_is_not_offered_once_it_has_read_its_fill_today(conn, tmp_path):
    loop, _, shelf = reading_loop(conn, tmp_path, ShelfReader())
    assert "read a book" in offered(loop)
    for number in range(MOST_READINGS_A_DAY):
        pages = shelf.next_pages(WALDEN)
        shelf.read(pages, MORNING + timedelta(minutes=number), "More.", None, True)
    assert "read a book" not in offered(loop)


class WaitsThenFails:
    """A writer and reflector that read the database, as the real ones do while they
    build their prompts, then wait on a model call that fails (None), or is stopped
    with Ctrl+C (`then`), while the note page leaves a note."""

    def __init__(self, conn, path, then=None):
        self.conn = conn
        self.path = path
        self.then = then

    def _wait(self):
        self.conn.execute("SELECT name FROM state").fetchall()  # a read, left open
        page = storage.connect(self.path)  # the note page's connection
        try:
            Letters(page).leave(KEEPER, AFTERNOON, "Hello while you were busy!")
        finally:
            page.close()
        if self.then is not None:
            raise self.then

    def write_diary(self, context):
        return self._wait()

    def reflect(self, context):
        return self._wait()


def test_a_failed_writing_call_while_a_note_arrives_does_not_stop_it(conn, tmp_path):
    writer = WaitsThenFails(conn, tmp_path / "hearth.sqlite3")
    loop, clock, _ = diary_loop(conn, tmp_path, writer)
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert "sat with the diary but found no words" in feed(conn, "did")
    assert Letters(conn).unread()


def test_stopping_in_the_middle_of_a_writing_call_still_saves(conn, tmp_path):
    writer = WaitsThenFails(conn, tmp_path / "hearth.sqlite3", then=KeyboardInterrupt)
    loop, clock, _ = diary_loop(conn, tmp_path, writer)
    loop.step()

    def sleep(seconds):
        clock.advance(timedelta(minutes=10))  # the diary is finished next tick

    loop.run(sleep=sleep)
    world, _ = load_state(conn, TOWN)
    assert world == loop.world.state


def busy_error(tmp_path):
    """A real "database is locked", as when another connection holds the database
    past the busy timeout."""
    path = tmp_path / "busy.sqlite3"
    holder = sqlite3.connect(path)
    other = sqlite3.connect(path, timeout=0)
    try:
        holder.execute("CREATE TABLE t (x)")
        holder.commit()
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError) as caught:
            other.execute("INSERT INTO t VALUES (1)")
        return caught.value
    finally:
        holder.rollback()
        holder.close()
        other.close()


def test_a_tick_that_finds_the_database_locked_is_logged_and_it_carries_on(
    conn, tmp_path, caplog
):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    error, ticks, step = busy_error(tmp_path), [], loop.step

    def flaky_step():
        ticks.append(clock.now())
        if len(ticks) == 1:
            raise error
        step()

    def sleep(seconds):
        clock.advance(timedelta(seconds=seconds))
        if len(ticks) == 2:
            raise KeyboardInterrupt

    loop.step = flaky_step
    with caplog.at_level(logging.WARNING, logger="hearth.loop"):
        loop.run(sleep=sleep)
    assert len(ticks) == 2
    assert "The database was locked; carrying on" in caplog.text
    assert loop.world.state.underway is not None  # the second tick chose


def test_any_other_database_error_still_stops_it(conn):
    loop = make_loop(conn, ManualClock(MORNING))

    def broken_step():
        conn.execute("SELECT * FROM no_such_table")

    loop.step = broken_step
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        loop.run(sleep=lambda seconds: None)


def test_a_diary_entry_under_way_survives_a_restart(conn, tmp_path):
    loop, clock, _ = diary_loop(conn, tmp_path, FakeWriter())
    loop.step()
    loop.save()
    again = make_loop(conn, clock)
    assert again.world.state.underway.move.writes == "diary"


# --- Rereading the diary ----------------------------------------------------------


def test_an_older_diary_lets_juniper_reread_it(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(AFTERNOON - timedelta(days=3), "I found a blue feather. It was lovely.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("read the old diary"),
        diary=diary,
        rng=random.Random(1),
    )
    loop.step()
    assert loop.world.state.underway.move.label == "read the old diary"
    clock.advance(timedelta(minutes=20))
    loop.step()

    assert feed(conn, "noticed") == [
        'reread the diary entry written 3 days ago: "I found a blue feather."'
    ]


def test_without_older_entries_rereading_is_not_on_offer(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(AFTERNOON, "Written today.")
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        ChooseFirst("read the old diary"),
        diary=diary,
    )
    loop.step()
    assert loop.world.state.underway.move.label != "read the old diary"


# --- Mail -------------------------------------------------------------------------


def test_juniper_reads_the_keeper_s_note(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "I planted some thyme for you.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("check the mailbox"),
        letters=letters,
        keeper="the Keeper",
    )
    loop.needs.levels["company"] = 0.6
    loop.step()
    assert loop.world.state.underway.move.label == "check the mailbox"
    clock.advance(timedelta(minutes=5))
    loop.step()

    assert feed(conn, "noticed") == [
        'read a note from the Keeper: "I planted some thyme for you."'
    ]
    assert letters.unread() == []
    assert loop.needs.levels["company"] < 0.6
    [about] = conn.execute(
        "SELECT text FROM memories WHERE person = 'keeper'"
    ).fetchall()
    assert about["text"] == 'the Keeper wrote: "I planted some thyme for you."'


def test_with_no_mail_the_mailbox_is_not_on_offer(conn):
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        ChooseFirst("check the mailbox"),
        letters=Letters(conn),
    )
    loop.step()
    assert loop.world.state.underway.move.label != "check the mailbox"


class Prefer:
    """A mind that picks the first of its favorite moves that is on offer."""

    def __init__(self, *labels):
        self.labels = labels

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        label = next((label for label in self.labels if label in offered), offered[0])
        return Decision(consider="", moves=(label,), because="")


class LetterWriter(FakeWriter):
    def __init__(self, text="Thank you, Keeper."):
        super().__init__()
        self.letter_text = text
        self.letter_contexts = []

    def write_letter(self, context):
        self.letter_contexts.append(context)
        return self.letter_text


def test_juniper_reads_the_note_and_writes_back(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "How is the workshop?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    assert loop.world.state.underway.move.label == "write a reply"
    clock.advance(timedelta(minutes=10))
    loop.step()

    [context] = writer.letter_contexts
    assert context.sender == "the Keeper"
    assert [letter.text for letter in context.letters] == ["How is the workshop?"]
    assert letters.unanswered() == []
    assert letters.recent(KEEPER)[-1].text == "Thank you, Keeper."
    assert "wrote back to the Keeper" in feed(conn, "did")
    texts = [
        row["text"]
        for row in conn.execute(
            "SELECT text FROM memories WHERE person = 'keeper' ORDER BY id"
        )
    ]
    assert texts[-1] == 'wrote back to the Keeper: "Thank you, Keeper."'


def test_a_friend_s_note_is_read_and_answered_by_their_username(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    letters = Letters(conn)
    letters.leave(mossy.id, AFTERNOON, "Hello from the hill.")
    writer = LetterWriter(text="Hello, Mossy.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
        screener=FakeScreener(),
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    assert feed(conn, "noticed") == ['read a note from Mossy: "Hello from the hill."']
    clock.advance(timedelta(minutes=10))
    loop.step()

    [context] = writer.letter_contexts
    assert context.sender == "Mossy"
    assert letters.recent(mossy.id)[-1].text == "Hello, Mossy."
    texts = [
        row["text"]
        for row in conn.execute(
            "SELECT text FROM memories WHERE person = ? ORDER BY id", (mossy.id,)
        )
    ]
    assert texts == [
        'Mossy wrote: "Hello from the hill."',
        'wrote back to Mossy: "Hello, Mossy."',
    ]


def screening_loop(conn, clock, screener):
    return Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("check the mailbox"),
        letters=Letters(conn),
        keeper="the Keeper",
        screener=screener,
    )


def test_a_friend_s_note_held_when_checked_never_reaches_juniper(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    note = Letters(conn).leave(mossy.id, AFTERNOON, "Call me on 555-0100!")
    clock = ManualClock(AFTERNOON)
    screener = FakeScreener(Verdict(False, "shares a phone number"))
    loop = screening_loop(conn, clock, screener)
    loop.step()
    assert screener.checked == ["Call me on 555-0100!"]
    [held] = loop.letters.held()
    assert (held.id, held.screening) == (note.id, "held")
    assert held.screened_why == "shares a phone number"
    assert loop.letters.unread() == []
    assert "mail waiting" not in loop._conditions()
    live(loop, clock, hours=1)
    [still] = loop.letters.held()
    assert still.read_at is None
    assert not [text for text in feed(conn) if "555-0100" in text]


def test_the_owner_s_notes_are_never_checked(conn):
    Letters(conn).leave(KEEPER, AFTERNOON, "Hello, Juniper!")
    screener = FakeScreener()
    loop = screening_loop(conn, ManualClock(AFTERNOON), screener)
    loop.step()
    assert screener.checked == []
    assert [letter.text for letter in loop.letters.unread()] == ["Hello, Juniper!"]


def test_a_note_that_cannot_be_checked_yet_waits_and_is_tried_again_later(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    letters = Letters(conn)
    letters.leave(mossy.id, AFTERNOON, "One.")
    letters.leave(mossy.id, AFTERNOON, "Two.")
    clock = ManualClock(AFTERNOON)
    screener = FakeScreener(None)
    loop = screening_loop(conn, clock, screener)
    loop.step()
    # The rest wait with the one that could not be checked.
    assert screener.checked == ["One."]
    assert [note.screening for note in letters.held()] == ["waiting", "waiting"]
    clock.advance(SCREEN_AGAIN_AFTER - timedelta(seconds=1))
    loop.step()
    assert screener.checked == ["One."]
    screener.verdict = Verdict(True)
    clock.advance(timedelta(seconds=1))
    loop.step()
    assert screener.checked == ["One.", "One.", "Two."]
    assert letters.held() == []


def test_without_a_screener_a_friend_s_note_waits_for_the_owner(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    note = Letters(conn).leave(mossy.id, AFTERNOON, "Hello!")
    clock = ManualClock(AFTERNOON)
    loop = screening_loop(conn, clock, None)
    live(loop, clock, hours=1)
    assert [held.id for held in loop.letters.held()] == [note.id]
    loop.letters.let_through(note.id, clock.now())
    assert [letter.id for letter in loop.letters.unread()] == [note.id]


def test_what_it_reads_and_writes_back_is_tied_to_the_letter(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON, "How is the workshop?")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=LetterWriter(),
        letters=letters,
        keeper="the Keeper",
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    clock.advance(timedelta(minutes=10))
    loop.step()
    [reply] = [
        letter for letter in letters.latest() if letter.direction == "from resident"
    ]
    tied = [
        (row["text"], row["letter"])
        for row in conn.execute(
            "SELECT text, letter FROM feed WHERE letter IS NOT NULL ORDER BY id"
        )
    ]
    assert tied == [
        ('read a note from the Keeper: "How is the workshop?"', note.id),
        ("wrote back to the Keeper", reply.id),
    ]
    tied = [
        (row["text"], row["letter"])
        for row in conn.execute(
            "SELECT text, letter FROM memories WHERE letter IS NOT NULL ORDER BY id"
        )
    ]
    assert tied == [
        ('the Keeper wrote: "How is the workshop?"', note.id),
        ('wrote back to the Keeper: "Thank you, Keeper."', reply.id),
    ]


def test_when_no_reply_comes_the_letter_still_waits_for_one(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON, "Hello?")
    letters.mark_read([note], AFTERNOON)
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply"),
        writer=LetterWriter(text=None),
        letters=letters,
    )
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert "sat down to write back but found no words" in feed(conn, "did")
    assert [letter.text for letter in letters.unanswered()] == ["Hello?"]


# --- The noticeboard --------------------------------------------------------------


def test_writing_back_brings_up_what_they_ask_about_but_nobody_else(conn):
    finds = Finds(conn, [Find("a rusty key", "stream", "object", "a rusty key")])
    finds.come_across("stream", AFTERNOON - timedelta(days=2), random.Random(0))
    finds.keep_held(AFTERNOON - timedelta(days=2))
    letters = Letters(conn)
    other = letters.leave("friend", AFTERNOON - timedelta(days=1), "A key, too?")
    letters.mark_read([other], AFTERNOON - timedelta(days=1))
    letters.reply([other], AFTERNOON - timedelta(days=1), "Yes, a rusty one.")
    letters.leave(KEEPER, AFTERNOON, "Do you still have that key?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
        finds=finds,
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    clock.advance(timedelta(minutes=10))
    loop.step()

    [context] = writer.letter_contexts
    assert context.known[0].startswith("a rusty key, which you found 2 days ago")
    for words in ("A key, too?", "a rusty one", "someone", "Do you still have"):
        assert not any(words in line for line in context.known)


POND = PinText("wish", "I wish the garden had a pond.")


class PinWriter(LetterWriter):
    def __init__(self, pin=POND):
        super().__init__()
        self.pin = pin
        self.pin_contexts = []

    def write_pin(self, context):
        self.pin_contexts.append(context)
        return self.pin


def board_loop(conn, writer, *favorites):
    clock = ManualClock(AFTERNOON)
    board = Board(conn)
    letters = Letters(conn)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer(*favorites),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
        board=board,
    )
    return loop, clock, board, letters


def test_at_the_noticeboard_it_sees_what_is_pinned_and_whether_it_was_answered(conn):
    loop, _, board, _ = board_loop(conn, PinWriter(), "tidy the den")
    question = board.pin(
        AFTERNOON - timedelta(days=1), "question", "Why is moss green?"
    )
    board.pin(AFTERNOON - timedelta(hours=1), "wish", "I wish for a pond.")
    board.answered(question.id, AFTERNOON - timedelta(hours=2))
    loop.world.state.location = "garden"
    [notice] = loop.world.observe().notices
    assert notice == (
        'On the noticeboard: your question "Why is moss green?" (pinned yesterday, '
        'answered); your wish "I wish for a pond." (pinned earlier today, no answer '
        "read yet)."
    )
    loop.world.state.location = "home"
    assert not [n for n in loop.world.observe().notices if "noticeboard" in n]


def test_at_home_it_sees_the_mailbox_flag_up_while_mail_is_waiting(conn):
    loop, _, _, letters = board_loop(conn, PinWriter(), "tidy the den")
    flag = "The mailbox flag is up: there is mail waiting."
    from_afar = (
        "From here you can see the mailbox flag is up at home: there is mail waiting."
    )
    loop.world.state.location = "home"
    assert flag not in loop.world.observe().notices
    note = letters.leave(KEEPER, AFTERNOON - timedelta(hours=1), "Hello, Juniper!")
    assert flag in loop.world.observe().notices
    assert from_afar not in loop.world.observe().notices
    # The garden has the den in sight, so it sees the flag from there too; the
    # workshop does not.
    loop.world.state.location = "garden"
    assert from_afar in loop.world.observe().notices
    assert flag not in loop.world.observe().notices
    loop.world.state.location = "workshop"
    assert not [n for n in loop.world.observe().notices if "mailbox" in n]
    letters.mark_read([note], AFTERNOON)
    for place in ("home", "garden"):
        loop.world.state.location = place
        assert not [n for n in loop.world.observe().notices if "mailbox" in n]


def test_an_empty_noticeboard_says_so(conn):
    loop, _, _, _ = board_loop(conn, PinWriter(), "tidy the den")
    loop.world.state.location = "garden"
    assert "The noticeboard is empty." in loop.world.observe().notices


def test_a_pin_brings_up_where_it_is_but_nothing_tied_to_a_person(conn):
    writer = PinWriter()
    loop, clock, _, letters = board_loop(
        conn, writer, "pin something on the noticeboard", "go to the garden"
    )
    note = letters.leave(KEEPER, AFTERNOON - timedelta(days=1), "I love the garden.")
    letters.mark_read([note], AFTERNOON - timedelta(days=1))
    letters.reply([note], AFTERNOON - timedelta(days=1), "So do I.")
    loop.step()  # walks to the garden
    clock.advance(timedelta(minutes=2))
    loop.step()  # arrives, starts pinning
    clock.advance(timedelta(minutes=5))
    loop.step()

    [context] = writer.pin_contexts
    assert any(line.startswith("the garden:") for line in context.known)
    assert not any("Keeper" in line or "So do I" in line for line in context.known)


def test_juniper_pins_a_wish_in_the_garden(conn):
    writer = PinWriter()
    loop, clock, board, _ = board_loop(
        conn, writer, "pin something on the noticeboard", "go to the garden"
    )
    loop.step()  # walks to the garden
    clock.advance(timedelta(minutes=2))
    loop.step()  # arrives, starts pinning
    assert loop.world.state.underway.move.label == "pin something on the noticeboard"
    clock.advance(timedelta(minutes=5))
    loop.step()

    [pin] = board.pinned()
    assert (pin.kind, pin.text) == ("wish", "I wish the garden had a pond.")
    assert writer.pin_contexts[0].keeper == "the Keeper"
    assert 'pinned a wish on the noticeboard: "I wish the garden had a pond."' in feed(
        conn, "did"
    )


class Plans:
    """A mind that always plans the same moves."""

    def __init__(self, *labels):
        self.labels = labels

    def decide(self, world, needs):
        return Decision(consider="", moves=self.labels, because="")


def test_a_second_pin_on_a_board_the_first_filled_is_refused_before_writing(conn):
    board = Board(conn)
    for n in range(BOARD_SIZE - 1):
        board.pin(AFTERNOON, "question", f"Question number {n}?")
    writer = PinWriter()
    pin = "pin something on the noticeboard"
    loop = Loop(
        conn,
        TOWN,
        clock := ManualClock(AFTERNOON),
        Plans("go to the garden", pin, pin),
        writer=writer,
        board=board,
    )
    loop.step()  # walks to the garden
    clock.advance(timedelta(minutes=2))
    loop.step()  # arrives, starts pinning
    clock.advance(timedelta(minutes=5))
    loop.step()  # the first pin fills the board, so the second is not started
    assert len(writer.pin_contexts) == 1
    assert len(board.pinned()) == BOARD_SIZE
    assert any(text.startswith(f"could not {pin}:") for text in feed(conn))


def test_a_planned_fourth_go_in_a_row_is_refused_as_had_enough(conn):
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Plans("tidy the den", "tidy the den"))
    loop.needs.recent = ["tidy the den", "tidy the den"]
    loop.step()  # the third go in a row
    clock.advance(timedelta(minutes=20))
    loop.step()
    refused = "could not tidy the den: you have had enough of tidying the den for now"
    assert refused in feed(conn)


def test_an_answer_to_a_wish_is_read_as_its_answer(conn):
    loop, clock, board, letters = board_loop(conn, PinWriter(), "check the mailbox")
    pin = board.pin(AFTERNOON, "wish", "I wish the garden had a pond.")
    letters.leave(KEEPER, AFTERNOON, "I will dig one this weekend!", about_wish=pin.id)
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()

    answer = (
        'read the Keeper\'s answer to "I wish the garden had a pond.": '
        '"I will dig one this weekend!"'
    )
    assert feed(conn, "noticed") == [answer]
    assert board.get(pin.id).answered_at is not None


def test_taking_something_down_from_the_noticeboard(conn):
    loop, clock, board, _ = board_loop(
        conn,
        PinWriter(),
        "take something down from the noticeboard",
        "go to the garden",
    )
    board.pin(AFTERNOON, "question", "Where do moths go by day?")
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    assert board.pinned() == []
    assert 'took "Where do moths go by day?" down from the noticeboard' in feed(
        conn, "did"
    )


def test_when_nothing_comes_to_mind_nothing_is_pinned(conn):
    loop, clock, board, _ = board_loop(
        conn,
        PinWriter(pin=None),
        "pin something on the noticeboard",
        "go to the garden",
    )
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    assert board.pinned() == []
    assert "stood at the noticeboard but could not think what to pin" in feed(
        conn, "did"
    )


def test_a_note_left_through_another_connection_is_seen_on_the_next_tick(
    conn, tmp_path
):
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("check the mailbox"),
        letters=Letters(conn),
    )
    loop.step()
    loop.letters.unread()  # a read left open after the tick's last write
    page = storage.connect(tmp_path / "hearth.sqlite3")  # the note page's connection
    try:
        Letters(page).leave(KEEPER, AFTERNOON, "Hello from the page!")
    finally:
        page.close()
    loop.world.state.underway = None  # free to choose again right away
    loop.step()
    assert loop.world.state.underway.move.label == "check the mailbox"


# --- Measurements and reflection --------------------------------------------------


class FakeReflector:
    def __init__(self, proposed=(), keep_first=False, lines=()):
        self.proposed = list(proposed)
        self.keep_first = keep_first
        self.lines = list(lines)
        self.let_go_all = False
        self.take_up = None
        self.know_how = []
        self.half_remembered = []
        self.summary = None
        self.notes = ()
        self.threads = []
        self.interests = []
        self.let_go_interests = False
        self.new_craft = None
        self.settled = []
        self.views = []
        self.contexts = []

    def reflect(self, context):
        self.contexts.append(context)
        keep = ()
        if self.keep_first and context.memories:
            keep = (Keep(context.memories[0].id, "I'll remember this one."),)
        let_go = tuple(line.id for line in context.own_lines) if self.let_go_all else ()
        return Reflection(
            beliefs=list(self.proposed),
            keep=keep,
            character=tuple(self.lines),
            let_go=let_go,
            summary=self.summary,
            notes=tuple(self.notes),
            threads=tuple(self.threads),
            interests=tuple(self.interests),
            let_go_interests=(
                tuple(i.id for i in context.interests) if self.let_go_interests else ()
            ),
            new_craft=self.new_craft,
            take_up=self.take_up,
            know_how=tuple(self.know_how),
            half_remembered=tuple(self.half_remembered),
            settled=tuple(self.settled),
            views=tuple(self.views),
        )


def growth_loop(conn, clock, mind, reflector=None):
    return Loop(conn, TOWN, clock, mind, growth=Growth(conn), reflector=reflector)


def test_finishing_an_activity_measures_it(conn):
    clock = ManualClock(AFTERNOON)
    loop = growth_loop(
        conn, clock, Prefer("tinker at the workbench", "go to the workshop")
    )
    loop.step()  # walks to the workshop
    clock.advance(timedelta(minutes=3))
    loop.step()  # starts tinkering
    clock.advance(timedelta(minutes=45))
    loop.step()

    [stats] = [
        s for s in loop.growth.stats() if s.activity == "tinker at the workbench"
    ]
    assert stats.goes == 1
    assert loop.growth.practice() == {"tinkering": 1}


def test_a_measurement_under_way_survives_a_restart(conn):
    clock = ManualClock(AFTERNOON)
    first = growth_loop(conn, clock, Prefer("take a nap"))
    first.step()
    first.save()
    clock.advance(timedelta(minutes=45))
    second = growth_loop(conn, clock, Prefer("tidy the den"))
    second.step()
    assert [s.activity for s in second.growth.stats()] == ["take a nap"]


def test_falling_asleep_starts_the_night_s_reflection_once(conn):
    night = datetime(2026, 11, 27, 23).astimezone()
    clock = ManualClock(night)
    reflector = FakeReflector()
    loop = growth_loop(conn, clock, Prefer("sleep"), reflector)
    loop.step()
    assert loop.world.state.underway.move.label == "sleep"
    assert [c.day for c in reflector.contexts] == [night.date()]
    clock.advance(timedelta(hours=1))
    loop.step()
    assert len(reflector.contexts) == 1


class UnreachableAtFirst(FakeReflector):
    """A reflector whose model cannot be reached the first time it is asked."""

    def __init__(self):
        super().__init__()
        self.unreachable = True

    def reflect(self, context):
        if self.unreachable:
            self.unreachable = False
            self.contexts.append(context)
            raise ReflectionUnavailable
        return super().reflect(context)


def test_a_night_the_model_cannot_be_reached_is_looked_back_on_later(conn):
    night = local(2026, 11, 27, 23)
    clock = ManualClock(night)
    reflector = UnreachableAtFirst()
    loop = growth_loop(conn, clock, Prefer("sleep"), reflector)
    loop.step()  # falls asleep, and the model cannot be reached
    assert load_state_value(conn, "reflection") is None  # not marked as done
    clock.advance(TRY_REFLECTING_AGAIN_AFTER - timedelta(minutes=1))
    loop.step()
    assert len(reflector.contexts) == 1  # not tried again every tick
    clock.advance(timedelta(minutes=1))
    loop.step()
    assert [c.day for c in reflector.contexts] == [night.date(), night.date()]
    assert load_state_value(conn, "reflection") == {"day": "2026-11-27"}


def test_falling_asleep_just_after_4_am_looks_back_on_the_day_before_once(conn):
    late = local(2026, 11, 28, 4, 30)  # the day turned half an hour ago
    reflector = FakeReflector()
    loop = growth_loop(conn, ManualClock(late), Prefer("sleep"), reflector)
    loop.step()
    assert loop.world.state.underway.move.label == "sleep"
    assert [c.day for c in reflector.contexts] == [date(2026, 11, 27)]


def test_a_new_level_is_remembered_where_the_go_was_not_where_it_walked_after(
    conn,
):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    for _ in range(2):  # one go short of learning
        practice.go("tinkering", AFTERNOON - timedelta(hours=1))
    mind = Plans("tinker at the workbench", "go home")
    loop = Loop(conn, TOWN, clock, mind, practice=practice)
    loop.world.state.location = "workshop"
    loop.step()  # starts tinkering
    clock.advance(timedelta(minutes=45 + 3))
    loop.step()  # finishes the go, and walks home, all in one catching up
    [place] = conn.execute(
        "SELECT place FROM memories WHERE text = 'began to learn tinkering'"
    ).fetchone()
    assert (place, loop.world.state.location) == ("workshop", "home")


def test_a_failed_reflection_call_while_a_note_arrives_does_not_stop_it(conn, tmp_path):
    night = datetime(2026, 11, 27, 23).astimezone()
    Memory(conn).remember(night - timedelta(hours=2), "home", "the lamp flickered", 0.6)
    with conn:  # recalled on enough days to be kept tonight, after the reflection
        conn.execute("UPDATE memories SET recall_days = ?", (KEEP_AFTER_DAYS,))
    reflector = WaitsThenFails(conn, tmp_path / "hearth.sqlite3")
    loop = growth_loop(conn, ManualClock(night), Prefer("sleep"), reflector)
    loop.step()  # falls asleep and reflects, and the call fails
    assert conn.execute("SELECT kept_at FROM memories").fetchone()[0] is not None
    assert Letters(conn).unread()


def test_without_sleep_reflection_comes_at_4_am(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    reflector = FakeReflector()
    loop = growth_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()  # catches up on the day before
    assert [str(c.day) for c in reflector.contexts] == ["2026-11-26"]

    clock.advance(timedelta(hours=13, minutes=59))  # 03:59 the next morning
    loop.step()
    assert len(reflector.contexts) == 1
    clock.advance(timedelta(minutes=1))  # 04:00
    loop.step()
    assert [str(c.day) for c in reflector.contexts] == ["2026-11-26", "2026-11-27"]


def test_the_last_reflected_day_survives_a_restart(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    reflector = FakeReflector()
    growth_loop(conn, clock, Prefer("tidy the den"), reflector).step()
    again = growth_loop(conn, clock, Prefer("tidy the den"), reflector)
    again.step()
    assert len(reflector.contexts) == 1


def test_a_new_belief_shows_in_the_feed(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    growth = Growth(conn)
    nap = next(a for a in TOWN.places["home"].activities if a.label == "take a nap")
    for number in range(3):
        started = AFTERNOON - timedelta(days=1, minutes=number)
        growth.record(started, nap, Snapshot(nap.label, started, 0.4, {}), 0.6, {}, 0.4)
    reflector = FakeReflector([ProposedBelief("Naps restore me.", nap.label, "lifts")])
    loop = Loop(
        conn, TOWN, clock, Prefer("tidy the den"), growth=growth, reflector=reflector
    )
    loop.step()
    assert 'came to believe: "Naps restore me."' in feed(conn, "noticed")


def test_reflection_is_offered_the_day_s_moments_and_keeps_what_it_chooses(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    memory = Memory(conn)
    yesterday = datetime(2026, 11, 26, 15).astimezone()
    memory.remember(yesterday, "garden", "found a blue feather", 0.6)
    memory.remember(yesterday - timedelta(days=1), "garden", "an older day", 0.6)
    reflector = FakeReflector(keep_first=True)
    growth_loop(conn, clock, Prefer("tidy the den"), reflector).step()

    [context] = reflector.contexts
    assert [m.text for m in context.memories] == ["found a blue feather"]
    row = conn.execute(
        "SELECT text, kept_at FROM memories WHERE at = ?",
        (storage.db_time(yesterday),),
    ).fetchone()
    assert row["text"] == "I'll remember this one."
    assert row["kept_at"] is not None


def test_a_line_its_day_bears_out_is_learned_and_can_be_let_go_of(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    yesterday = datetime(2026, 11, 26, 15).astimezone()
    Memory(conn).remember(
        yesterday, "garden", "found a blue feather by the stream", 0.6
    )
    reflector = FakeReflector(
        lines=[
            ProposedLine("I notice small bright things.", "found a blue feather"),
            ProposedLine("I am secretly a dragon.", "breathed fire all day"),
        ]
    )
    character = Character(conn, Identity("Juniper", "raccoon", ()))
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        character=character,
    )
    loop.step()
    assert 'learned about itself: "I notice small bright things."' in feed(
        conn, "noticed"
    )
    assert character.own_texts() == ["I notice small bright things."]

    reflector.lines, reflector.let_go_all = [], True
    clock.advance(timedelta(days=1))
    loop.step()
    assert [line.text for line in reflector.contexts[-1].own_lines] == [
        "I notice small bright things."
    ]
    assert 'changed its mind about itself: "I notice small bright things."' in feed(
        conn, "noticed"
    )
    assert character.own_texts() == []


def test_each_night_s_summary_and_notes_are_kept_and_carried_forward(conn, tmp_path):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    reflector = FakeReflector()
    reflector.summary = "I found the old clock."
    reflector.notes = ["Try the clock spring.", "Write to the Keeper."]
    nights = Nights(conn)
    writer = FakeWriter()
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("write in the diary"),
        writer=writer,
        diary=Diary(tmp_path / "diary"),
        growth=Growth(conn),
        reflector=reflector,
        nights=nights,
    )
    loop.step()  # looks back on the 26th, then sits down to write
    night = nights.latest()
    assert (str(night.day), night.summary) == ("2026-11-26", "I found the old clock.")
    noticed = feed(conn, "noticed")
    assert 'left itself a note: "Try the clock spring."' in noticed
    clock.advance(timedelta(minutes=10))
    loop.step()
    [diary_context] = writer.contexts
    assert diary_context.earlier_nights == [night]

    reflector.summary, reflector.notes = "Quiet.", ["Write to the Keeper."]
    clock.advance(timedelta(days=1))
    loop.step()
    assert reflector.contexts[-1].earlier_nights == [night]
    assert nights.latest().notes == ("Write to the Keeper.",)
    carried = 'left itself a note: "Write to the Keeper."'
    assert feed(conn, "noticed").count(carried) == 1  # carried over, not new


def test_the_night_and_the_diary_are_given_the_same_day_a_year_before(conn, tmp_path):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    nights = Nights(conn)
    year = timedelta(days=YEAR_DAYS)
    then = clock.now() - year
    # A year before the 27th, and none a year before the 26th.
    kept = nights.record(date(2026, 11, 27) - year, then, "I met the heron.", ())
    reflector, writer = FakeReflector(), FakeWriter()
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("write in the diary"),
        writer=writer,
        diary=Diary(tmp_path / "diary"),
        growth=Growth(conn),
        reflector=reflector,
        nights=nights,
    )
    loop.step()  # looks back on the 26th, then sits down to write
    assert reflector.contexts[-1].year_ago is None
    clock.advance(timedelta(minutes=10))
    loop.step()
    [diary_context] = writer.contexts
    assert diary_context.year_ago == kept
    clock.advance(timedelta(days=1))
    loop.step()  # looks back on the 27th
    assert reflector.contexts[-1].year_ago == kept


def test_a_memory_recalled_on_different_days_is_kept_at_night(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    memory = Memory(conn)
    memory.remember(AFTERNOON - timedelta(days=3), "home", "a warm evening", 0.6)
    conn.execute("UPDATE memories SET recall_days = ?", (KEEP_AFTER_DAYS,))
    conn.commit()
    growth_loop(conn, clock, Prefer("tidy the den"), FakeReflector()).step()
    [kept_at] = conn.execute("SELECT kept_at FROM memories").fetchone()
    assert kept_at is not None


def test_a_night_s_sleep_measures_as_better_than_staying_up(conn):
    night = datetime(2026, 11, 27, 22).astimezone()
    clock = ManualClock(night)
    loop = growth_loop(conn, clock, Prefer("sleep"))
    loop.needs.levels.update({"rest": 0.8, "curiosity": 0.5})
    loop.step()
    clock.advance(timedelta(hours=8))
    loop.step()
    [sleep] = [s for s in loop.growth.stats() if s.activity == "sleep"]
    assert sleep.lifted == 1
    assert sleep.mean_mood_change > 0


def test_a_long_activity_is_not_blamed_for_needs_that_rise_anyway(conn):
    clock = ManualClock(AFTERNOON)
    loop = growth_loop(
        conn, clock, Prefer("tinker at the workbench", "go to the workshop")
    )
    loop.needs.levels.update({"expression": 0.7, "curiosity": 0.6})
    loop.step()
    clock.advance(timedelta(minutes=3))
    loop.step()
    clock.advance(timedelta(minutes=45))
    loop.step()
    [tinker] = [
        s for s in loop.growth.stats() if s.activity == "tinker at the workbench"
    ]
    assert tinker.lifted == 1


# --- Finds ------------------------------------------------------------------------


class Lucky(random.Random):
    """Always comes across something when there is a chance to."""

    def random(self):
        return 0.0


BUTTON = Find("a brass button", "home", "object", "a brass button in the floorboards")


def finds_loop(conn, clock, mind):
    finds = Finds(conn, [BUTTON])
    return Loop(conn, TOWN, clock, mind, rng=Lucky(1), finds=finds), finds


def test_exploring_can_come_across_something_which_it_then_holds(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("tidy the den"))
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    assert "found a brass button in the floorboards" in feed(conn, "noticed")
    assert finds.held().name == "a brass button"
    assert "holding a find" in loop.world.conditions


def test_choosing_to_keep_what_it_found(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("keep what you found", "tidy the den"))
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()  # finds the button, then chooses to keep it
    assert loop.world.state.underway.move.label == "keep what you found"
    clock.advance(timedelta(minutes=2))
    loop.step()
    assert [found.name for found in finds.kept()] == ["a brass button"]
    assert "kept a brass button, found at home" in feed(conn, "noticed")
    assert "has finds" in loop.world.conditions


def test_choosing_to_put_back_what_it_found(conn):
    clock = ManualClock(AFTERNOON)
    mind = Prefer("put back what you found", "tidy the den")
    loop, finds = finds_loop(conn, clock, mind)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    assert finds.held() is None
    assert finds.kept() == []
    assert "put a brass button back where it was found" in feed(conn, "noticed")


def test_what_is_still_held_at_bedtime_is_kept(conn):
    night = local(2026, 11, 27, 23)
    clock = ManualClock(night)
    loop, finds = finds_loop(conn, clock, Prefer("sleep"))
    finds.come_across("home", night - timedelta(hours=1), random.Random(1))
    loop.step()
    assert [found.name for found in finds.kept()] == ["a brass button"]
    assert "carried a brass button home and kept it" in feed(conn, "noticed")


def fill_shelf(finds, before):
    """Twelve made-up pebbles on the shelf, kept a minute apart, before `before`."""
    for n in range(SHELF_SIZE):
        at = before - timedelta(days=2) + timedelta(minutes=n)
        pebble = Find(f"a pebble {n}", "stream", "object", f"a pebble {n} by the water")
        finds.record(pebble, at, made_up=True)
        finds.keep_held(at + timedelta(seconds=30))


class LetGo(Prefer):
    """A mind that prefers its moves, and says what it would let go."""

    def __init__(self, let_go, *labels):
        super().__init__(*labels)
        self.let_go = let_go

    def decide(self, world, needs):
        return replace(super().decide(world, needs), let_go=self.let_go)


def test_keeping_with_a_full_shelf_lets_go_what_it_said(conn):
    clock = ManualClock(AFTERNOON)
    mind = LetGo("a pebble 5", "keep what you found", "tidy the den")
    loop, finds = finds_loop(conn, clock, mind)
    fill_shelf(finds, AFTERNOON)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()  # finds the button, then chooses to keep it
    clock.advance(timedelta(minutes=2))
    loop.step()
    kept = [found.name for found in finds.kept()]
    assert len(kept) == SHELF_SIZE
    assert "a brass button" in kept and "a pebble 5" not in kept
    assert "let a pebble 5 go to make room for a brass button" in feed(conn, "noticed")


def test_without_a_say_it_lets_go_what_it_paid_least_mind_to(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("keep what you found", "tidy the den"))
    fill_shelf(finds, AFTERNOON)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    kept = [found.name for found in finds.kept()]
    assert "a pebble 0" not in kept and "a brass button" in kept


def test_at_bedtime_with_a_full_shelf_what_it_holds_goes_back_instead(conn):
    night = local(2026, 11, 27, 23)
    clock = ManualClock(night)
    loop, finds = finds_loop(conn, clock, Prefer("sleep"))
    fill_shelf(finds, night)
    finds.come_across("home", night - timedelta(hours=1), random.Random(1))
    loop.step()
    assert "a brass button" not in [found.name for found in finds.kept()]
    assert len(finds.kept()) == SHELF_SIZE
    assert "put a brass button back where it was found: the shelf was full" in feed(
        conn, "noticed"
    )


class Making:
    """A finder that makes up `find`, and keeps what it was told."""

    def __init__(self, find):
        self.made = find
        self.contexts = []

    def find(self, context, rng):
        self.contexts.append(context)
        return self.made, True


def test_what_the_finder_makes_up_is_kept_as_made_up_with_where_it_was(conn):
    clock = ManualClock(AFTERNOON)
    feather = Find("a blue feather", "home", "object", "a blue feather under the door")
    finder = Making(feather)
    finds = Finds(conn, [BUTTON])
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        rng=Lucky(1),
        finds=finds,
        finder=finder,
    )
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    assert "found a blue feather under the door" in feed(conn, "noticed")
    held = finds.held()
    assert (held.name, held.made_up) == ("a blue feather", True)
    [context] = finder.contexts
    assert (context.place, context.kind, context.doing) == (
        "home",
        "object",
        "tidying the den",
    )
    assert "a brass button" in context.avoid  # the listed ones too


def test_what_is_still_held_from_an_earlier_day_is_kept_at_4_am(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("curl up by the lamp"))
    finds.come_across("home", AFTERNOON - timedelta(days=1), random.Random(1))
    loop.step()
    assert [found.name for found in finds.kept()] == ["a brass button"]


def test_looking_over_its_finds_turns_one_over(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("look over your finds"))
    finds.come_across("home", AFTERNOON - timedelta(hours=2), random.Random(1))
    finds.keep_held(AFTERNOON - timedelta(hours=2))
    loop.step()
    assert loop.world.state.underway.move.label == "look over your finds"
    clock.advance(timedelta(minutes=15))
    loop.step()
    noticed = feed(conn, "noticed")
    assert "turned a brass button over in its paws, found at home" in noticed
    [kept] = finds.kept()
    assert kept.looked_at is not None


def test_an_activity_that_may_find_things_survives_a_restart(conn):
    clock = ManualClock(AFTERNOON)
    loop, _ = finds_loop(conn, clock, Prefer("tidy the den"))
    loop.step()
    loop.save()
    world, _ = load_state(conn, TOWN)
    assert world.underway.move.may_find == 0.25


# --- Threads ----------------------------------------------------------------------


def threads_loop(conn, clock, mind, reflector, **more):
    threads = Threads(conn, names=["Juniper", "the Keeper"])
    loop = Loop(
        conn,
        TOWN,
        clock,
        mind,
        growth=Growth(conn),
        reflector=reflector,
        threads=threads,
        keeper="the Keeper",
        **more,
    )
    return loop, threads


def test_reflection_knows_friends_by_their_usernames(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=2))
    clock = ManualClock(AFTERNOON)
    reflector = FakeReflector()
    loop, _ = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()

    [context] = reflector.contexts
    assert context.people == {"keeper": "the Keeper", mossy.id: "Mossy"}


def test_reflection_opens_threads_and_the_feed_says_so(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(yesterday, "workshop", "took the pocket watch apart", 0.6)
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread("mending the pocket watch", "the pocket watch apart"),
        ProposedThread(
            "tell the Keeper about the watch",
            "took the pocket watch",
            kind="promise",
            person="keeper",
        ),
    ]
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()

    [context] = reflector.contexts
    assert context.people == {"keeper": "the Keeper"}
    assert context.crafts == ["painting", "tinkering", "writing"]
    noticed = feed(conn, "noticed")
    assert 'took on a project: "mending the pocket watch"' in noticed
    assert 'made a promise: "tell the Keeper about the watch"' in noticed
    assert len(threads.open_threads()) == 2


def test_a_kept_promise_is_remembered_about_whom_it_was_to(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    memory = Memory(conn)
    memory.remember(
        yesterday - timedelta(days=1), "home", "read a note about stars", 0.6
    )
    memory.remember(yesterday, "home", "wrote back about the stars", 0.6)
    reflector = FakeReflector()
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    threads.revise(
        [
            ProposedThread(
                "write back about the stars",
                "a note about stars",
                kind="promise",
                person="keeper",
            )
        ],
        ["read a note about stars"],
        yesterday - timedelta(days=1),
    )
    [promise] = threads.open_threads()
    reflector.threads = [
        ProposedThread(promise.text, "wrote back about the stars", "done", promise.id)
    ]
    loop.step()
    assert 'kept a promise: "write back about the stars"' in feed(conn, "noticed")
    [person] = conn.execute(
        "SELECT person FROM memories WHERE text LIKE 'kept a promise%'"
    ).fetchone()
    assert person == "keeper"
    assert threads.open_threads() == []


def test_a_letter_is_written_with_the_promises_to_that_person(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "How is the workshop?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop, threads = threads_loop(
        conn,
        clock,
        Prefer("write a reply", "check the mailbox"),
        None,
        writer=writer,
        letters=letters,
    )
    threads.revise(
        [
            ProposedThread(
                "tell the Keeper about the watch",
                "How is the workshop",
                kind="promise",
                person="keeper",
            ),
            ProposedThread("oil the hinges", "How is the workshop", kind="promise"),
        ],
        ["How is the workshop?"],
        AFTERNOON - timedelta(hours=1),
    )
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.letter_contexts
    assert context.promises == ["tell the Keeper about the watch"]


# --- Interests --------------------------------------------------------------------


def interests_loop(conn, clock, mind, reflector, **more):
    interests = Interests(conn, names=["Juniper", "the Keeper"])
    loop = Loop(
        conn,
        TOWN,
        clock,
        mind,
        growth=Growth(conn),
        reflector=reflector,
        interests=interests,
        **more,
    )
    return loop, interests


def test_reflection_feeds_interests_and_the_feed_says_what_changed(conn):
    clock = ManualClock(AFTERNOON)
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1), "home", "watched a moth circle the lamp", 0.6
    )
    reflector = FakeReflector()
    reflector.interests = [ProposedInterest("moths", "a moth circle the lamp")]
    loop, interests = interests_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    assert 'caught a spark of interest in "moths"' in feed(conn, "noticed")
    [moths] = interests.active(local(2026, 11, 27, 14).date())
    assert (moths.name, moths.stage) == ("moths", "spark")

    reflector.interests, reflector.let_go_interests = [], True
    clock.advance(timedelta(days=1))
    loop.step()
    assert [i.name for i in reflector.contexts[-1].interests] == ["moths"]
    assert 'lost interest in "moths"' in feed(conn, "noticed")
    assert interests.active(local(2026, 11, 28, 14).date()) == []


def measure(growth, label, at, lift, rest=0.2):
    """Record a go at `label` finishing at `at`, `lift` above doing nothing, with the
    rest need at `rest` after it."""
    activity = Activity(label, label, 30, frozenset(), {})
    before = Snapshot(label, at - timedelta(minutes=30), 0.5, {"rest": rest})
    growth.record(at, activity, before, 0.5 + lift, {"rest": rest}, 0.5)


def test_a_feed_an_activity_made_carries_how_that_activity_left_its_mood(conn):
    clock = ManualClock(AFTERNOON)
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1), "home", "watched a moth circle the lamp", 0.6
    )
    reflector = FakeReflector()
    reflector.interests = [
        ProposedInterest("moths", "a moth circle the lamp", None, "curl up by the lamp")
    ]
    loop, _ = interests_loop(conn, clock, Prefer("tidy the den"), reflector)
    yesterday = AFTERNOON - timedelta(days=1)
    measure(loop.growth, "curl up by the lamp", yesterday, 0.04)
    measure(loop.growth, "curl up by the lamp", yesterday + timedelta(hours=1), 0.02)
    loop.step()
    [context] = reflector.contexts
    assert context.done == ["curl up by the lamp"]
    [row] = conn.execute("SELECT activity, lift FROM interest_feeds").fetchall()
    assert row["activity"] == "curl up by the lamp"
    assert row["lift"] == pytest.approx(0.03)


def test_after_days_of_being_tired_the_weakest_interests_fade(conn):
    clock = ManualClock(AFTERNOON)
    loop, interests = interests_loop(
        conn, clock, Prefer("tidy the den"), FakeReflector()
    )
    names = ["the moon", "moths", "kites", "rain", "old clocks"]
    interests.seed(names, AFTERNOON - timedelta(days=2))
    for back in (1, 2, 3):
        measure(loop.growth, "tidy the den", AFTERNOON - timedelta(days=back), 0, 0.8)
    loop.step()
    fading = [t for t in feed(conn, "noticed") if t.endswith("too tired to keep it up")]
    assert len(fading) == len(names) - TIRED_CAP


def test_one_tired_day_is_not_enough_to_let_interests_fade(conn):
    clock = ManualClock(AFTERNOON)
    loop, interests = interests_loop(
        conn, clock, Prefer("tidy the den"), FakeReflector()
    )
    interests.seed(
        ["the moon", "moths", "kites", "rain"], AFTERNOON - timedelta(days=2)
    )
    measure(loop.growth, "tidy the den", AFTERNOON - timedelta(days=1), 0, 0.8)
    loop.step()
    assert not [t for t in feed(conn, "noticed") if t.endswith("keep it up")]


def test_a_spark_nothing_fed_again_goes_out_at_night(conn):
    clock = ManualClock(AFTERNOON)
    loop, interests = interests_loop(
        conn, clock, Prefer("tidy the den"), FakeReflector()
    )
    long_ago = reflection_day(AFTERNOON) - timedelta(days=5)
    interests.revise(
        [ProposedInterest("kites", "a red kite")],
        [],
        ["I saw a red kite over the garden."],
        long_ago,
        AFTERNOON - timedelta(days=5),
    )
    loop.step()
    assert 'the spark of "kites" went out' in feed(conn, "noticed")


def test_interests_nothing_feeds_fade_away_at_night(conn):
    clock = ManualClock(AFTERNOON)
    reflector = FakeReflector()
    loop, interests = interests_loop(conn, clock, Prefer("tidy the den"), reflector)
    interests.seed(["the moon"], AFTERNOON - timedelta(days=40))
    loop.step()
    assert 'lost interest in "the moon"' in feed(conn, "noticed")


def test_rereading_prefers_an_entry_about_what_it_is_into(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(local(2026, 11, 20, 20), "Rain all day.")
    diary.write(local(2026, 11, 21, 20), "I oiled the old clocks in the workshop.")
    clock = ManualClock(AFTERNOON)
    loop, interests = interests_loop(
        conn, clock, Prefer("read the old diary"), None, diary=diary
    )
    interests.seed(["old clocks"], AFTERNOON - timedelta(days=1))
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    assert any("I oiled the old clocks" in text for text in feed(conn, "noticed"))


# --- Crafts -------------------------------------------------------------------------


class PracticeWriter(FakeWriter):
    def __init__(self, note="The spring held this time."):
        super().__init__()
        self.note = note
        self.practice = []

    def write_practice_note(self, context):
        self.practice.append(context)
        return self.note


WHITTLING = ProposedCraft(
    "whittling", "workshop", "I want to shape the driftwood I find.", "a smooth piece"
)


def crafts_loop(conn, clock, mind, reflector=None, writer=None, **more):
    crafts = Crafts(conn, TOWN)
    loop = Loop(
        conn,
        TOWN,
        clock,
        mind,
        growth=Growth(conn),
        reflector=reflector if reflector is not None else FakeReflector(),
        writer=writer,
        crafts=crafts,
        keeper="the Keeper",
        **more,
    )
    return loop, crafts


def asked(conn, clock, mind=None, writer=None):
    """A loop whose first night's reflection asks to learn whittling."""
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1),
        "stream",
        "found a smooth piece of driftwood",
        0.6,
    )
    reflector = FakeReflector()
    reflector.new_craft = WHITTLING
    loop, crafts = crafts_loop(
        conn, clock, mind or Prefer("tidy the den"), reflector, writer
    )
    loop.step()
    return loop, crafts, reflector


def test_reflection_can_ask_the_keeper_to_learn_a_craft(conn):
    clock = ManualClock(AFTERNOON)
    _, crafts, reflector = asked(conn, clock)
    [context] = reflector.contexts
    assert context.places["workshop"] == "the workshop"
    assert (context.own_crafts, context.asking) == ([], None)
    waiting = crafts.waiting()
    assert waiting.name == "whittling"
    assert "asked the Keeper if it could learn whittling" in feed(conn, "did")
    [person] = conn.execute(
        "SELECT person FROM memories WHERE text LIKE 'asked the Keeper%'"
    ).fetchone()
    assert person == KEEPER


def test_an_ask_its_day_does_not_bear_out_is_not_made(conn):
    clock = ManualClock(AFTERNOON)
    reflector = FakeReflector()
    reflector.new_craft = WHITTLING
    loop, crafts = crafts_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    assert crafts.waiting() is None
    assert not [text for text in feed(conn, "did") if text.startswith("asked ")]


def test_a_yes_is_heard_and_the_craft_is_practiced_with_a_note_after(conn):
    clock = ManualClock(AFTERNOON)
    writer = PracticeWriter()
    mind = Prefer("practice whittling", "go to the workshop")
    loop, crafts, _ = asked(conn, clock, mind, writer)
    crafts.answer(crafts.waiting().id, True, clock.now())
    live(loop, clock, hours=1)

    noticed = feed(conn, "noticed")
    assert (
        noticed.count("the Keeper said yes: it can learn whittling in the workshop")
        == 1
    )
    assert crafts.untold() == []
    assert "finished practicing whittling" in feed(conn, "did")
    assert "made a note on how the whittling went" in feed(conn, "did")
    [first, *_] = writer.practice
    assert (first.craft, first.doing, first.earlier_notes) == (
        "whittling",
        "practicing whittling",
        [],
    )
    assert crafts.notes("whittling", 1)[0].text == "The spring held this time."
    assert Growth(conn).practice()["whittling"] >= 1


def test_a_no_is_heard_and_nothing_is_added(conn):
    clock = ManualClock(AFTERNOON)
    mind = Prefer("go to the workshop", "sort the jars of parts")
    loop, crafts, _ = asked(conn, clock, mind)
    crafts.answer(crafts.waiting().id, False, clock.now())
    live(loop, clock, hours=1)
    assert "the Keeper said no to learning whittling, for now" in feed(conn, "noticed")
    assert loop.world.state.location == "workshop"
    assert "practice whittling" not in [m.label for m in loop.world.offered_moves()]


def test_its_own_crafts_are_among_the_crafts_a_project_can_be_in(conn):
    clock = ManualClock(AFTERNOON)
    loop, crafts, reflector = asked(conn, clock)
    crafts.answer(crafts.waiting().id, True, clock.now())
    clock.advance(timedelta(days=1))
    loop.step()
    context = reflector.contexts[-1]
    assert context.crafts == ["painting", "tinkering", "whittling", "writing"]
    assert [craft.name for craft in context.own_crafts] == ["whittling"]


def test_tinkering_leaves_a_note_too(conn):
    clock = ManualClock(AFTERNOON)
    writer = PracticeWriter()
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop, crafts = crafts_loop(conn, clock, mind, writer=writer)
    live(loop, clock, hours=1)
    assert [context.craft for context in writer.practice] == ["tinkering"]
    assert crafts.notes("tinkering", 5)[0].text == "The spring held this time."


def test_the_diary_is_written_with_today_s_practice_notes(conn, tmp_path):
    """Writing in the diary is practice at writing, but its entry is its written
    work, so it leaves no note of its own."""
    clock = ManualClock(AFTERNOON)
    crafts = Crafts(conn, TOWN)
    crafts.add_note(AFTERNOON - timedelta(days=1), "tinkering", "yesterday's go")
    crafts.add_note(AFTERNOON - timedelta(hours=1), "tinkering", "today's go")
    writer = PracticeWriter()
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("write in the diary"),
        writer=writer,
        diary=Diary(tmp_path / "diary"),
        crafts=crafts,
    )
    live(loop, clock, hours=1)
    [context, *_] = writer.contexts
    assert [note.text for note in context.practice_notes] == ["today's go"]
    assert writer.practice == []


# --- What it remembers, and what brings it back -----------------------------------


def test_its_memories_keep_how_it_felt(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=2)
    moods = [row["mood"] for row in conn.execute("SELECT mood FROM memories")]
    assert moods
    assert all(mood is not None and 0 <= mood <= 1 for mood in moods)


def test_a_promise_is_remembered_from_when_it_is_made(conn):
    clock = ManualClock(AFTERNOON)
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1), "workshop", "took the pocket watch apart", 0.6
    )
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread("mending the pocket watch", "the pocket watch apart"),
        ProposedThread(
            "tell the Keeper about the watch",
            "took the pocket watch",
            kind="promise",
            person="keeper",
        ),
    ]
    loop, _ = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    [(person, strength)] = conn.execute(
        "SELECT person, strength FROM memories WHERE text LIKE 'made a promise%'"
    ).fetchall()
    assert person == KEEPER
    assert strength >= PERSON_STRENGTH
    assert not conn.execute(
        "SELECT 1 FROM memories WHERE text LIKE 'took on a project%'"
    ).fetchall()


def test_today_s_own_words_bring_back_an_earlier_day_for_the_diary(conn, tmp_path):
    memory = Memory(conn)
    memory.remember(
        AFTERNOON - timedelta(days=4),
        "stream",
        "found a blue feather by the stream",
        0.4,
    )
    memory.add_feed(AFTERNOON - timedelta(hours=1), "noticed", "saw a blue feather")
    writer = FakeWriter()
    loop, clock, _ = diary_loop(conn, tmp_path, writer)
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.contexts
    assert [r.text for r in context.recollections] == [
        "found a blue feather by the stream"
    ]


def test_what_a_letter_says_brings_back_an_earlier_day(conn):
    Memory(conn).remember(
        AFTERNOON - timedelta(days=4),
        "stream",
        "found a blue feather by the stream",
        0.4,
    )
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "Did you ever find another blue feather?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.letter_contexts
    assert "found a blue feather by the stream" in [
        r.text for r in context.recollections
    ]


def test_what_it_did_today_does_not_bring_back_the_first_time_it_did_it(conn, tmp_path):
    memory = Memory(conn)
    memory.remember(
        AFTERNOON - timedelta(days=4),
        "garden",
        "finished sitting on the bench, watching, for the first time",
        0.4,
    )
    memory.add_feed(
        AFTERNOON - timedelta(hours=1), "did", "finished sitting on the bench, watching"
    )
    writer = FakeWriter()
    loop, clock, _ = diary_loop(conn, tmp_path, writer)
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.contexts
    assert context.recollections == []


# --- The weather ------------------------------------------------------------------


class Skies:
    """A stand-in for the weather source, with the weather set by hand: what it is
    made with counts as heard before, at `at`, and what is set is heard on the next
    look."""

    def __init__(self, kind=None, wind=10.0, at=AFTERNOON):
        self.at = at
        self.set(kind, wind)
        self.known = self._next

    def set(self, kind, wind=10.0):
        self._next = None if kind is None else Weather(self.at, kind, 8.0, wind, wind)

    def current(self, now):
        self.known = self._next
        return self.known


def weather_loop(conn, clock, mind, skies, **more):
    return Loop(conn, TOWN, clock, mind, weather=skies, keeper="the Keeper", **more)


def offered_in_the_garden(tmp_path, kind, hour):
    connection = storage.connect(tmp_path / f"{kind}-{hour}.sqlite3")
    clock = ManualClock(local(2026, 11, 27, hour))
    skies = Skies(kind, at=clock.now())  # heard just now, so it counts
    loop = weather_loop(connection, clock, Prefer("tidy the den"), skies)
    loop.world.state.location = "garden"
    labels = [move.label for move in loop.world.offered_moves()]
    connection.close()
    return labels


def test_stargazing_needs_a_clear_sky_and_watering_needs_dry_weather(tmp_path):
    assert "watch the stars" not in offered_in_the_garden(tmp_path, "overcast", 22)
    assert "watch the stars" in offered_in_the_garden(tmp_path, "partly cloudy", 22)
    assert "water the herbs" in offered_in_the_garden(tmp_path, "overcast", 14)
    assert "water the herbs" not in offered_in_the_garden(tmp_path, "drizzle", 14)


def test_with_no_weather_the_sky_counts_as_clear_and_dry(conn):
    loop = weather_loop(conn, ManualClock(AFTERNOON), Prefer("tidy the den"), Skies())
    assert {"clear sky", "dry"} <= loop._conditions()


def test_rain_wears_on_it_outdoors_but_not_indoors(tmp_path):
    def rest_after_an_hour(kind, place):
        connection = storage.connect(tmp_path / f"{kind}-{place}.sqlite3")
        clock = ManualClock(AFTERNOON)
        mind = Prefer("look around the garden", "tidy the den")
        loop = weather_loop(connection, clock, mind, Skies(kind))
        loop.world.state.location = place
        live(loop, clock, hours=1)
        level = loop.needs.levels["rest"]
        connection.close()
        return level

    dry = rest_after_an_hour("overcast", "garden")
    wet = rest_after_an_hour("rain", "garden")
    assert wet == pytest.approx(dry + WET_RISES["rest"], abs=0.01)
    assert rest_after_an_hour("rain", "home") == pytest.approx(
        rest_after_an_hour("overcast", "home")
    )


def test_staying_up_at_night_tires_it_faster_than_the_afternoon(tmp_path):
    def rest_after_an_hour(start):
        connection = storage.connect(tmp_path / f"{start.hour}.sqlite3")
        clock = ManualClock(start)
        loop = Loop(connection, TOWN, clock, Prefer("tidy the den"))
        loop.world.state.location = "home"
        live(loop, clock, hours=1)
        level = loop.needs.levels["rest"]
        connection.close()
        return level

    afternoon = rest_after_an_hour(AFTERNOON)
    night = rest_after_an_hour(local(2026, 11, 27, 22))
    assert night == pytest.approx(afternoon + NIGHT_RISES["rest"], abs=0.01)


def test_arriving_outdoors_in_the_rain_gets_it_wet_and_it_remembers(conn):
    clock = ManualClock(AFTERNOON)
    loop = weather_loop(conn, clock, Prefer("go to the garden"), Skies("rain"))
    live(loop, clock, hours=0.1)
    assert "got wet in the rain in the garden" in feed(conn, "noticed")
    [text] = conn.execute(
        "SELECT text FROM memories WHERE text LIKE 'got wet%'"
    ).fetchone()
    assert text == "got wet in the rain in the garden"


def test_the_feed_says_when_the_weather_turns_and_what_was_heard_is_saved(conn):
    clock = ManualClock(AFTERNOON)
    skies = Skies()
    loop = weather_loop(conn, clock, Prefer("tidy the den"), skies)
    skies.set("overcast")
    loop.step()
    assert load_state_value(conn, "weather")["kind"] == "overcast"
    skies.set("rain")
    live(loop, clock, hours=0.1)
    assert feed(conn, "noticed").count("it began to rain") == 1
    assert load_state_value(conn, "weather")["kind"] == "rain"


def test_a_turn_in_the_weather_goes_in_the_feed_at_the_town_s_time(conn):
    real = ManualClock(datetime(2026, 11, 28, 5, tzinfo=UTC))
    clock = TownClock(real, [Pace(real.now(), AFTERNOON, 4.0)])
    skies = Skies("overcast", at=real.now())  # the weather keeps real time
    loop = weather_loop(conn, clock, Prefer("tidy the den"), skies)
    skies.set("rain")
    loop.step()
    [at] = conn.execute(
        "SELECT at FROM feed WHERE text = 'it began to rain'"
    ).fetchone()
    assert parse_db_time(at) == clock.now() == AFTERNOON


def test_weather_heard_long_before_a_restart_is_not_taken_for_a_turn(conn):
    clock = ManualClock(AFTERNOON + KEEP_FOR + timedelta(hours=1))
    skies = Skies("overcast", at=AFTERNOON)  # heard before the restart, long ago
    loop = weather_loop(conn, clock, Prefer("tidy the den"), skies)
    skies.set("rain")
    loop.step()
    assert "it began to rain" not in feed(conn, "noticed")


def test_a_wild_night_wakes_it_once(conn, tmp_path):
    def rest_after_a_night(kind, path):
        # Late to bed and tired, so a short night cannot make up for being woken.
        connection = storage.connect(path)
        clock = ManualClock(local(2026, 11, 28, 1))
        mind = Prefer("sleep", "tidy the den")  # and stay in after dawn
        loop = weather_loop(connection, clock, mind, Skies(kind, wind=20.0))
        # Not so tired that being woken would be lost at the top of the scale.
        loop.needs.levels["rest"] = 0.84
        live(loop, clock, hours=7, tick=timedelta(minutes=5))
        woken = [t for t in feed(connection, "noticed") if t.startswith("woke")]
        rest = loop.needs.levels["rest"]
        connection.close()
        return woken, rest

    calm_woken, calm_rest = rest_after_a_night("clear", tmp_path / "calm.sqlite3")
    stormy_woken, stormy_rest = rest_after_a_night("storm", tmp_path / "storm.sqlite3")
    assert calm_woken == []
    assert stormy_woken == ["woke in the night to thunder"]
    assert stormy_rest == pytest.approx(calm_rest + WOKEN_REST)


# --- Happenings and chores ----------------------------------------------------------


def test_something_small_happens_at_a_random_moment_and_not_again_soon(conn):
    clock = ManualClock(AFTERNOON)
    robin = Happening("a robin sang", {"company": 0.3}, memory=0.4)
    wren = Happening("a wren hopped by", {"company": 0.2})
    happener = ScriptedHappener([robin, wren])
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        happener=happener,
        rng=random.Random(4),
    )
    loop.step()  # the first moment is set, a while off
    first = loop._next_happening
    assert first is not None and first - clock.now() >= MIN_GAP
    assert "a robin sang" not in feed(conn, "noticed")
    clock.advance(first - clock.now())
    company = loop.needs.levels["company"]
    loop.step()
    [happened] = [t for t in feed(conn, "noticed") if t in (robin.text, wren.text)]
    assert loop.needs.levels["company"] > company
    assert loop._next_happening - clock.now() >= MIN_GAP
    # The next is the other: the first is too recent to come again.
    clock.advance(loop._next_happening - clock.now())
    loop.step()
    noticed = feed(conn, "noticed")
    assert {robin.text, wren.text} <= set(noticed)
    assert noticed.count(happened) == 1


def test_the_next_moment_and_the_recent_happenings_outlast_a_restart(conn):
    clock = ManualClock(AFTERNOON)
    robin = Happening("a robin sang", {"company": 0.3})
    loop = Loop(
        conn, TOWN, clock, Prefer("tidy the den"), happener=ScriptedHappener([robin])
    )
    loop.step()
    clock.advance(loop._next_happening - clock.now())
    loop.step()
    loop.save()
    again = Loop(
        conn, TOWN, clock, Prefer("tidy the den"), happener=ScriptedHappener([robin])
    )
    assert again._next_happening == loop._next_happening
    assert [text for _, text in again._recent_happenings] == ["a robin sang"]
    # Its only happening is too recent, so nothing happens at the next moment.
    clock.advance(again._next_happening - clock.now())
    again.step()
    assert feed(conn, "noticed").count("a robin sang") == 1


def test_what_only_happens_in_its_sleep_does_not_happen_awake(conn):
    clock = ManualClock(AFTERNOON)
    owl = Happening("an owl hooted", {"rest": 0.1}, asleep=True)
    loop = Loop(
        conn, TOWN, clock, Prefer("tidy the den"), happener=ScriptedHappener([owl])
    )
    live(loop, clock, hours=30)
    assert "an owl hooted" not in feed(conn, "noticed")


def test_with_no_happener_nothing_happens_and_no_moment_is_set(conn):
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("tidy the den"))
    live(loop, clock, hours=2)
    assert loop._next_happening is None


def test_filling_the_lamp_keeps_it_going(conn):
    clock = ManualClock(AFTERNOON)
    chores = Chores(conn, TOWN)
    chores.tend("lamp", AFTERNOON - timedelta(hours=40))  # low already
    loop = Loop(
        conn, TOWN, clock, Prefer("fill the lamp", "tidy the den"), chores=chores
    )
    assert chores.states(clock.now())["lamp"] == "low"
    live(loop, clock, hours=0.2)
    assert "finished filling the lamp" in feed(conn, "did")
    assert chores.states(clock.now())["lamp"] == "going"


def test_when_the_lamp_goes_out_it_hears_once_and_cannot_curl_up_by_it(conn):
    clock = ManualClock(AFTERNOON)
    chores = Chores(conn, TOWN)
    chores.tend("lamp", AFTERNOON - timedelta(hours=49))
    loop = Loop(conn, TOWN, clock, Prefer("tidy the den"), chores=chores)
    live(loop, clock, hours=1)
    assert feed(conn, "noticed").count("the lamp sputtered and went out") == 1
    assert conn.execute(
        "SELECT 1 FROM memories WHERE text = 'the lamp sputtered and went out'"
    ).fetchone()
    assert "lamp lit" not in loop.world.conditions
    assert "The lamp has gone out, and the den is dark." in loop.world.observe().notices


def test_it_can_reread_your_old_notes_and_think_of_you(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON - timedelta(days=3), "The moths are back.")
    letters.mark_read([note], AFTERNOON - timedelta(days=3))
    Memory(conn).remember(
        AFTERNOON - timedelta(days=2),
        "home",
        "the Keeper wrote about moths",
        0.6,
        person=KEEPER,
    )
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("reread your old notes", "tidy the den"),
        letters=letters,
        keeper="the Keeper",
    )
    loop.needs.levels["company"] = 0.5
    live(loop, clock, hours=0.2)
    assert 'reread a note from the Keeper: "The moths are back."' in feed(
        conn, "noticed"
    )
    assert loop.needs.levels["company"] < 0.5
    [recall_days] = conn.execute(
        "SELECT recall_days FROM memories WHERE text = 'the Keeper wrote about moths'"
    ).fetchone()
    assert recall_days == 1


def test_a_friend_s_old_note_can_be_reread_too(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=5))
    letters = Letters(conn)
    note = letters.leave(
        mossy.id, AFTERNOON - timedelta(days=3), "Hello from the hill."
    )
    letters.mark_read([note], AFTERNOON - timedelta(days=3))
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("reread your old notes", "tidy the den"),
        letters=letters,
        keeper="the Keeper",
    )
    assert "has notes" in loop._conditions()
    live(loop, clock, hours=0.2)
    assert 'reread a note from Mossy: "Hello from the hill."' in feed(conn, "noticed")
    [person, letter] = conn.execute(
        "SELECT person, letter FROM memories WHERE text LIKE 'reread a note from Mossy%'"
    ).fetchone()
    assert (person, letter) == (mossy.id, note.id)


def test_with_no_notes_yet_there_is_nothing_to_reread(conn):
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("tidy the den"),
        letters=Letters(conn),
    )
    assert "has notes" not in loop._conditions()
    assert "reread your old notes" not in [m.label for m in loop.world.offered_moves()]


def test_a_new_town_does_not_look_back_on_a_day_before_it_began(conn):
    real = ManualClock(datetime(2026, 11, 28, 3).astimezone())
    town = TownClock.carry_on(real, 4)
    reflector = FakeReflector()
    loop = growth_loop(conn, town, Prefer("tidy the den"), reflector)
    loop.step()
    assert reflector.contexts == []
    real.advance(timedelta(hours=6))  # into day 2
    live(loop, real, hours=0.1)
    assert [day_of(context.day) for context in reflector.contexts] == [1]


# --- The repetition guard -----------------------------------------------------------


def test_after_three_goes_in_a_row_it_has_had_enough_until_it_does_something_else(conn):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(conn, clock)
    loop.needs.recent = ["sort the jars of parts"] * 3
    assert loop.world.enough == {"sort the jars of parts"}
    loop.needs.recent.append("tidy the den")
    assert loop.world.enough == frozenset()


def test_the_backstop_refuses_a_fourth_go_in_a_row(conn):
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("tidy the den", "curl up by the lamp"))
    live(loop, clock, hours=2)
    did = [t for t in feed(conn, "did") if t.startswith("finished ")]
    runs = [did[i : i + ENOUGH_IN_A_ROW + 1] for i in range(len(did))]
    assert not any(
        len(run) == ENOUGH_IN_A_ROW + 1 and len(set(run)) == 1 for run in runs
    )
    assert (
        "finished tidying the den" in did and "finished curling up by the lamp" in did
    )


def tinkered_yesterday(conn, hours):
    growth = Growth(conn)
    tinker = next(
        a
        for a in TOWN.places["workshop"].activities
        if a.label == "tinker at the workbench"
    )
    start = AFTERNOON - timedelta(days=1)
    goes = int(hours * 60 // tinker.minutes)
    for go in range(goes):
        began = start + timedelta(minutes=go * tinker.minutes)
        before = Snapshot(tinker.label, began, 0.5, {})
        growth.record(
            began + timedelta(minutes=tinker.minutes), tinker, before, 0.5, {}, 0.5
        )
    return growth


def test_too_much_of_one_thing_yesterday_feels_stale_today(conn):
    growth = tinkered_yesterday(conn, hours=4)
    loop = Loop(
        conn, TOWN, ManualClock(AFTERNOON), Prefer("tidy the den"), growth=growth
    )
    assert (
        "After so much tinkering at the workbench yesterday, it feels stale today."
        in (loop.world.observe().notices)
    )


def test_a_little_of_it_yesterday_is_fine(conn):
    growth = tinkered_yesterday(conn, hours=2)
    loop = Loop(
        conn, TOWN, ManualClock(AFTERNOON), Prefer("tidy the den"), growth=growth
    )
    assert loop.world.stale == frozenset()


def test_a_stale_activity_eases_needs_half_as_much(tmp_path):
    def expression_after_tinkering(path, stale):
        connection = storage.connect(path)
        growth = tinkered_yesterday(connection, hours=4 if stale else 0)
        clock = ManualClock(AFTERNOON)
        loop = Loop(
            connection, TOWN, clock, Prefer("tinker at the workbench"), growth=growth
        )
        loop.world.state.location = "workshop"
        loop.needs.levels["expression"] = 0.9
        live(loop, clock, hours=0.75)
        level = loop.needs.levels["expression"]
        connection.close()
        return level

    fresh = expression_after_tinkering(tmp_path / "fresh.sqlite3", stale=False)
    stale = expression_after_tinkering(tmp_path / "stale.sqlite3", stale=True)
    assert 0.9 - stale == pytest.approx((0.9 - fresh) * STALE_EASE, abs=0.02)


# --- Levels, rust, and setting crafts aside -------------------------------------------


def test_each_go_at_a_craft_counts_toward_its_level(conn):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    mind = Prefer(
        "tinker at the workbench", "go to the workshop", "sort the jars of parts"
    )
    loop = Loop(conn, TOWN, clock, mind, practice=practice)
    live(loop, clock, hours=2)
    standing = practice.standing("tinkering")
    assert standing is not None and standing.goes >= 1
    assert practice.standing("writing") is None


def test_coming_back_after_a_while_the_note_knows_it_was_rusty(conn):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    for go in range(12):
        practice.go("tinkering", AFTERNOON - RUST_AFTER - timedelta(days=2, hours=go))
    writer = PracticeWriter()
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop, _ = crafts_loop(conn, clock, mind, writer=writer, practice=practice)
    live(loop, clock, hours=1)
    [first, *_] = writer.practice
    assert first.away_days == (RUST_AFTER + timedelta(days=2)).days
    assert first.standing.endswith(", but rusty")


def test_a_craft_left_unpracticed_is_set_aside_at_night(conn):
    clock = ManualClock(AFTERNOON)
    crafts = Crafts(conn, TOWN)
    asked_at = AFTERNOON - timedelta(days=20)
    craft = crafts.ask(WHITTLING, ["found a smooth piece of driftwood"], asked_at)
    crafts.answer(craft.id, True, asked_at)
    reflector = FakeReflector()
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        crafts=crafts,
        practice=Practice(conn),
    )
    loop.step()
    assert "set whittling aside for now" in feed(conn, "noticed")
    [context] = reflector.contexts
    assert [c.name for c in context.set_aside] == ["whittling"]
    assert crafts.own() == []


def test_reflection_can_take_a_set_aside_craft_up_again(conn):
    clock = ManualClock(AFTERNOON)
    crafts = Crafts(conn, TOWN)
    asked_at = AFTERNOON - timedelta(days=20)
    craft = crafts.ask(WHITTLING, ["found a smooth piece of driftwood"], asked_at)
    crafts.answer(craft.id, True, asked_at)
    crafts.set_aside_idle(AFTERNOON - timedelta(days=3), lambda name: None)
    reflector = FakeReflector()
    reflector.take_up = "whittling"
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        crafts=crafts,
        practice=Practice(conn),
    )
    loop.step()
    assert "took up whittling again" in feed(conn, "did")
    assert [c.name for c in crafts.own()] == ["whittling"]


# --- Know-how ---------------------------------------------------------------------


def test_reflection_is_shown_the_tips_of_crafts_practiced_today_and_adds_one(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    practice, know_how = Practice(conn), KnowHow(conn)
    practice.go("tinkering", yesterday)
    crafts = Crafts(conn, TOWN)
    crafts.add_note(yesterday, "tinkering", "The spring slipped until I oiled it.")
    reflector = FakeReflector()
    reflector.know_how = [
        ProposedTip("tinkering", "Oil a spring before fitting it.", "until I oiled it")
    ]
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        crafts=crafts,
        practice=practice,
        know_how=know_how,
    )
    loop.step()
    [context] = reflector.contexts
    assert list(context.know_how) == ["tinkering"]
    assert [n.text for n in context.practice_notes] == [
        "The spring slipped until I oiled it."
    ]
    assert (
        'worked out something about tinkering: "Oil a spring before fitting it."'
        in (feed(conn, "noticed"))
    )
    assert know_how.described("tinkering") == ["Oil a spring before fitting it."]


# --- What it settles about itself ---------------------------------------------------


def settling_loop(conn, reflector, settled):
    """A loop whose reflection, on its first step, looks back on yesterday, when it
    wrote back to the Keeper and pinned a wish."""
    yesterday = AFTERNOON - timedelta(days=1)
    letters, board = Letters(conn), Board(conn)
    note = letters.leave(KEEPER, yesterday, "What is your favorite color?")
    letters.mark_read([note], yesterday)
    letters.reply(
        [note], yesterday + timedelta(hours=1), "My favorite color is blue, like a jay."
    )
    board.pin(yesterday + timedelta(hours=2), "wish", "I wish for a blue lantern.")
    return Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        letters=letters,
        board=board,
        keeper="the Keeper",
        settled=settled,
    )


def test_reflection_settles_what_it_said_about_itself_in_its_own_words(conn):
    settled = Settled(conn)
    reflector = FakeReflector()
    reflector.settled = [
        ProposedStatement(
            "favorite color", "My favorite color is blue.", "My favorite color is blue"
        ),
        ProposedStatement("colors", "I like every color.", "What is your favorite"),
    ]
    settling_loop(conn, reflector, settled).step()
    [context] = reflector.contexts
    assert [piece.what for piece in context.written] == [
        "your reply to the Keeper",
        "the wish you pinned",
    ]
    assert [s.text for s in settled.held()] == ["My favorite color is blue."]
    assert 'settled something about itself: "My favorite color is blue."' in feed(
        conn, "noticed"
    )


def test_saying_something_new_about_the_same_thing_is_noticed(conn):
    settled = Settled(conn)
    settled.revise(
        [ProposedStatement("favorite color", "Mine is green.", "my favorite is green")],
        ["Oh, my favorite is green."],
        AFTERNOON - timedelta(days=5),
    )
    reflector = FakeReflector()
    reflector.settled = [
        ProposedStatement(
            "favorite color", "My favorite color is blue.", "My favorite color is blue"
        )
    ]
    settling_loop(conn, reflector, settled).step()
    [context] = reflector.contexts
    assert [s.text for s in context.settled] == ["Mine is green."]
    assert (
        'changed what it says about favorite color: "My favorite color is blue."'
        in feed(conn, "noticed")
    )


# --- Views --------------------------------------------------------------------------


def viewing_loop(conn, tmp_path, reflector, views):
    """A loop whose reflection, on its first step, looks back on yesterday, when its
    diary was about the stream."""
    yesterday = AFTERNOON - timedelta(days=1)
    diary = Diary(tmp_path / "diary")
    diary.write(yesterday, "The stream was loud and cold today. I liked it.")
    return Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("tidy the den"),
        diary=diary,
        growth=Growth(conn),
        reflector=reflector,
        views=views,
    )


def test_a_place_on_its_mind_two_days_in_a_week_is_shown_and_can_get_a_view(
    conn, tmp_path
):
    views = Views(conn)
    yesterday = reflection_day(AFTERNOON - timedelta(days=1))
    views.note_on_mind(yesterday - timedelta(days=3), {"place:stream": "I sat by it."})
    reflector = FakeReflector()
    reflector.views = [
        ProposedView("place:stream", "The stream wakes me up.", "loud and cold")
    ]
    viewing_loop(conn, tmp_path, reflector, views).step()
    [context] = reflector.contexts
    [item] = context.on_mind
    assert (item.name, item.view) == ("the path by the stream", None)
    assert [said for _, said in item.said] == [
        "The stream was loud and cold today.",
        "I sat by it.",
    ]
    [view] = views.current()
    assert view.text == "The stream wakes me up."
    assert 'came to think of the path by the stream: "The stream wakes me up."' in feed(
        conn, "noticed"
    )


def test_one_day_on_its_mind_is_not_enough_for_a_view(conn, tmp_path):
    reflector = FakeReflector()
    viewing_loop(conn, tmp_path, reflector, Views(conn)).step()
    [context] = reflector.contexts
    assert not context.on_mind


def test_a_view_left_unthought_for_weeks_is_let_go(conn, tmp_path):
    views = Views(conn)
    long_ago = reflection_day(AFTERNOON) - timedelta(days=40)
    views.revise(
        [ProposedView("place:garden", "The garden is mine.", "the garden is mine")],
        {"place:garden": ["I think the garden is mine."]},
        {"place:garden": "the garden"},
        long_ago,
        AFTERNOON - timedelta(days=40),
    )
    viewing_loop(conn, tmp_path, FakeReflector(), views).step()
    assert views.current() == []
    assert "let go of what it thought of the garden" in feed(conn, "noticed")


def test_a_rusty_return_makes_tips_hazy_and_the_next_go_brings_one_back(conn):
    clock = ManualClock(AFTERNOON)
    practice, know_how = Practice(conn), KnowHow(conn)
    long_ago = AFTERNOON - RUST_AFTER - timedelta(days=1)
    practice.go("tinkering", long_ago)
    know_how.revise(
        [
            ProposedTip(
                "tinkering", "Oil a spring before fitting it.", "until I oiled it"
            ),
            ProposedTip("tinkering", "File an edge slowly.", "Filing the edge slowly"),
        ],
        ["until I oiled it first", "Filing the edge slowly gave"],
        long_ago,
    )
    writer = PracticeWriter()
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop, _ = crafts_loop(
        conn, clock, mind, writer=writer, practice=practice, know_how=know_how
    )
    live(loop, clock, hours=0.9)
    [first, *_] = writer.practice
    assert first.know_how == [
        "Oil a spring before fitting it. (hazy)",
        "File an edge slowly. (hazy)",
    ]
    live(loop, clock, hours=0.9)
    assert [tip.hazy for tip in know_how.tips("tinkering")] == [False, True]


# --- Big moments and half remembering --------------------------------------------------


def kept_texts(conn):
    return [
        row["text"]
        for row in conn.execute("SELECT text FROM memories WHERE kept_at IS NOT NULL")
    ]


def test_the_first_note_from_the_keeper_is_kept_at_once(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "Hello, little one.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("check the mailbox"),
        letters=letters,
        keeper="the Keeper",
    )
    live(loop, clock, hours=0.2)
    assert 'the Keeper wrote: "Hello, little one."' in kept_texts(conn)
    letters.leave(KEEPER, clock.now(), "And again.")
    live(loop, clock, hours=0.2)
    assert 'the Keeper wrote: "And again."' not in kept_texts(conn)


def test_finishing_a_project_is_kept_at_once(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(
        yesterday, "workshop", "fitted the last gear of the watch", 0.6
    )
    reflector = FakeReflector()
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    threads.revise(
        [ProposedThread("mending the pocket watch", "the last gear")],
        ["fitted the last gear of the watch"],
        yesterday - timedelta(days=1),
    )
    [project] = threads.open_threads()
    reflector.threads = [
        ProposedThread(project.text, "the last gear of the watch", "done", project.id)
    ]
    loop.step()
    assert 'finished: "mending the pocket watch"' in kept_texts(conn)


def test_reaching_a_new_level_is_noticed_and_kept(conn):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    for go in range(2):
        practice.go("tinkering", AFTERNOON - timedelta(hours=go + 1))
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop = Loop(conn, TOWN, clock, mind, practice=practice)
    live(loop, clock, hours=1)
    assert "began to learn tinkering" in feed(conn, "noticed")
    assert "began to learn tinkering" in kept_texts(conn)


def test_faded_memories_are_half_remembered_at_night(conn):
    clock = ManualClock(AFTERNOON)
    memory = Memory(conn)
    long_ago = AFTERNOON - timedelta(days=200)
    memory.remember(long_ago, "garden", "a robin sang", 0.6)  # the garden's first
    memory.remember(long_ago, "garden", "saw a heron standing in the reeds", 0.6)
    for (memory_id,) in conn.execute("SELECT id FROM memories").fetchall():
        memory.keep(memory_id, long_ago)
    reflector = FakeReflector()
    loop = growth_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    [context] = reflector.contexts
    assert [m.text for m in context.faded] == ["saw a heron standing in the reeds"]


# --- Remember this, looking back, and links to threads ----------------------------------


class Remembering:
    """A mind that always tidies and always asks to remember something."""

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        move = "tidy the den" if "tidy the den" in offered else offered[0]
        return Decision(
            consider="", moves=(move,), because="", remember="the den, tidy"
        )


def test_a_moment_the_mind_asks_to_remember_is_kept_but_only_so_often(conn):
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Remembering())
    live(loop, clock, hours=3)
    asked = [t for t in feed(conn, "noticed") if t.startswith("wanted to remember")]
    assert asked == ['wanted to remember: "the den, tidy"'] * REMEMBER_A_DAY
    [(strength,)] = conn.execute(
        "SELECT strength FROM memories WHERE text = 'the den, tidy'"
    ).fetchall()
    assert strength >= REMEMBER_STRENGTH * 0.9


def seed_goes(growth, change):
    """Measure 60 goes, each leaving mood `change` above doing nothing."""
    for label in ("sort the jars of parts", "water the herbs", "skip stones"):
        activity = Activity(label, label, 20, frozenset(), {})
        for go in range(20):
            began = AFTERNOON - timedelta(days=3, hours=go)
            before = Snapshot(label, began, 0.5, {})
            growth.record(
                began + timedelta(minutes=20), activity, before, 0.5 + change, {}, 0.5
            )


def test_an_activity_far_from_the_usual_is_looked_back_on(conn):
    growth = Growth(conn)
    seed_goes(growth, 0.0001)
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("tidy the den"), growth=growth)
    loop.needs.levels["quiet"] = 0.9
    live(loop, clock, hours=0.5)
    assert "felt much better after tidying the den" in feed(conn, "noticed")


def test_a_go_like_most_others_is_not_looked_back_on(conn):
    growth = Growth(conn)
    seed_goes(growth, 0.5)
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("tidy the den"), growth=growth)
    loop.needs.levels["quiet"] = 0.9
    live(loop, clock, hours=0.5)
    assert not [t for t in feed(conn, "noticed") if t.startswith("felt ")]


def test_until_enough_goes_are_measured_nothing_is_looked_back_on(conn):
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("tidy the den"), growth=Growth(conn))
    loop.needs.levels["quiet"] = 0.9
    live(loop, clock, hours=0.5)
    assert not [t for t in feed(conn, "noticed") if t.startswith("felt ")]


def test_moving_a_thread_on_brings_back_the_memories_it_was_opened_with(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(yesterday, "workshop", "took the pocket watch apart", 0.6)
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread("mending the pocket watch", "the pocket watch apart")
    ]
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    [project] = threads.open_threads()
    [(apart,)] = conn.execute(
        "SELECT id FROM memories WHERE text = 'took the pocket watch apart'"
    ).fetchall()
    assert threads.memories_of(project.id) == [apart]

    # A day later, it looks back on the day it fitted the mainspring.
    Memory(conn).remember(
        AFTERNOON + timedelta(hours=2), "workshop", "fitted the mainspring", 0.6
    )
    clock.advance(timedelta(days=1))
    reflector.threads = [
        ProposedThread(project.text, "fitted the mainspring", "open", project.id)
    ]
    loop.step()
    [(days,)] = conn.execute(
        "SELECT recall_days FROM memories WHERE id = ?", (apart,)
    ).fetchall()
    assert days == 1


def test_writing_back_brings_back_what_its_promises_to_them_were_made_from(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(yesterday, "workshop", "the pocket watch finally ticked", 0.6)
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread(
            "tell the Keeper about the watch",
            "the pocket watch finally ticked",
            kind="promise",
            person="keeper",
        )
    ]
    letters = Letters(conn)
    writer = LetterWriter()
    loop, _ = threads_loop(
        conn,
        clock,
        Prefer("write a reply", "check the mailbox", "tidy the den"),
        reflector,
        letters=letters,
        writer=writer,
    )
    loop.step()  # reflects on yesterday and opens the promise
    letters.leave(KEEPER, clock.now(), "What have you been making?")
    clock.advance(timedelta(minutes=30))
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.letter_contexts
    assert "the pocket watch finally ticked" in [r.text for r in context.recollections]


# --- Looking things up --------------------------------------------------------------

MOSS = "why does moss grow thickest on the shady side?"
MOSS_PAGE = Source("Moss - Wikipedia", "https://en.wikipedia.org/wiki/Moss")


class FakeLooker:
    def __init__(self, found):
        self.found = found
        self.contexts = []

    def look_up(self, context):
        self.contexts.append(context)
        return self.found


def lookup_loop(conn, clock, looker, **more):
    threads = Threads(conn, names=["Juniper", "the Keeper"])
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("look something up at the old terminal", "sort the jars of parts"),
        threads=threads,
        keeper="the Keeper",
        looker=looker,
        lookups=Lookups(conn),
        **more,
    )
    loop.world.state.location = "workshop"
    return loop, threads


def wonder_about_moss(threads, at):
    proposed = ProposedThread(MOSS, "green moss on the north side", kind="question")
    [thread] = threads.revise([proposed], ["green moss on the north side"], at).opened
    return thread


def offered(loop):
    return [move.label for move in loop.world.offered_moves()]


def test_the_old_terminal_is_on_offer_only_with_something_to_look_up(conn):
    clock = ManualClock(AFTERNOON)
    loop, threads = lookup_loop(conn, clock, FakeLooker(None))
    assert "look something up at the old terminal" not in offered(loop)
    wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    assert "look something up at the old terminal" in offered(loop)
    notice = f'At the old terminal you could look up "{MOSS}".'
    assert notice in loop.world.observe().notices


def test_with_no_way_to_look_things_up_the_old_terminal_is_not_offered(conn):
    clock = ManualClock(AFTERNOON)
    loop, threads = lookup_loop(conn, clock, None)
    wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    assert "look something up at the old terminal" not in offered(loop)
    assert not any("old terminal" in notice for notice in loop.world.observe().notices)


def test_what_it_looks_up_goes_in_the_feed_and_is_remembered_with_its_question(
    conn,
):
    clock = ManualClock(AFTERNOON)
    found = LookedUp("Moss keeps damp in the shade.", (MOSS_PAGE,), 2, 1)
    looker = FakeLooker(found)
    loop, threads = lookup_loop(conn, clock, looker)
    thread = wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    live(loop, clock, hours=1)
    [context] = looker.contexts
    assert (context.topic.kind, context.topic.text, context.before) == (
        "question",
        MOSS,
        [],
    )
    line = f'looked up "{MOSS}": "Moss keeps damp in the shade." (en.wikipedia.org)'
    assert line in feed(conn, "noticed")
    [sitting] = Lookups(conn).on(reflection_day(AFTERNOON))
    assert (sitting.text, sitting.sources, sitting.searches, sitting.pages) == (
        "Moss keeps damp in the shade.",
        (MOSS_PAGE,),
        2,
        1,
    )
    [memory_id] = threads.memories_of(thread.id)
    [text] = conn.execute(
        "SELECT text FROM memories WHERE id = ?", (memory_id,)
    ).fetchone()
    assert text == f'looked up "{MOSS}" at the old terminal: "{found.text}"'
    assert "something to look up" not in loop._conditions()


def test_a_sitting_counts_even_when_the_old_terminal_will_not_wake(conn):
    clock = ManualClock(AFTERNOON)
    loop, threads = lookup_loop(conn, clock, FakeLooker(None))
    wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    live(loop, clock, hours=1)
    assert "sat at the old terminal, but it only hummed and showed nothing" in feed(
        conn, "did"
    )
    [sitting] = Lookups(conn).on(reflection_day(AFTERNOON))
    assert sitting.text is None
    assert "something to look up" not in loop._conditions()
    clock.advance(BREATHER)
    assert "something to look up" in loop._conditions()


def test_thinking_better_of_a_topic_leaves_it_out_of_the_feed_and_memory(conn):
    clock = ManualClock(AFTERNOON)
    declined = LookedUp("", (), 0, 0, declined=True)
    loop, threads = lookup_loop(conn, clock, FakeLooker(declined))
    thread = wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    live(loop, clock, hours=1)
    assert "sat down at the old terminal, then thought better of it" in feed(
        conn, "did"
    )
    assert not [text for text in feed(conn) if "moss" in text]
    assert threads.memories_of(thread.id) == []
    [sitting] = Lookups(conn).on(reflection_day(AFTERNOON))
    assert sitting.outcome == "declined"
    clock.advance(BREATHER)
    assert "something to look up" not in loop._conditions()  # it waits


# --- Translating what the pages show ------------------------------------------------


def translating_loop(conn, clock, translator):
    return Loop(
        conn,
        TOWN,
        clock,
        ScriptedMind(random.Random(1)),
        translator=translator,
        translations=Translations(conn),
    )


class Listening(ScriptedMind):
    """A scripted mind that keeps what it was told, and how it felt, each turn."""

    def decide(self, world, needs):
        self.heard = (world.observe().render(), needs.describe())
        return super().decide(world, needs)


def test_what_the_mind_is_told_each_turn_is_kept_for_the_pages(conn):
    mind = Listening(random.Random(1))
    Loop(
        conn,
        TOWN,
        ManualClock(MORNING),
        mind,
        translator=ScriptedTranslator(),
        translations=Translations(conn),
    ).step()
    told = load_state_value(conn, "told")
    assert (told["observation"], told["feelings"]) == mind.heard
    assert parse_db_time(told["at"]) == MORNING


def test_without_translations_nothing_is_kept_of_what_it_is_told(conn):
    make_loop(conn, ManualClock(MORNING)).step()
    assert load_state_value(conn, "told") is None


def test_what_the_pages_show_is_translated_between_ticks_a_batch_at_a_time(conn):
    clock = ManualClock(MORNING)
    translator = ScriptedTranslator()
    loop = translating_loop(conn, clock, translator)
    loop.step()
    assert len(translator.asked) == 1
    [first] = translator.asked
    assert first
    japanese = Translations(conn).in_language(first, "ja")
    assert japanese == {text: f"[ja] {text}" for text in first}
    # Something new to translate, but not until TRANSLATE_EVERY has gone by, in real
    # time; then only what is new.
    Memory(conn).add_feed(clock.now(), "did", "hummed a tune")
    clock.advance(TRANSLATE_EVERY - timedelta(seconds=1))
    loop.step()
    assert len(translator.asked) == 1
    clock.advance(timedelta(seconds=1))
    loop.step()
    assert len(translator.asked) == 2
    assert "hummed a tune" in translator.asked[1]
    assert not set(translator.asked[1]) & set(first)


def test_nothing_is_counted_as_failing_while_the_translator_is_away(conn):
    clock = ManualClock(MORNING)
    loop = translating_loop(conn, clock, ScriptedTranslator(away=True))
    loop.step()
    assert conn.execute("SELECT COUNT(*) FROM translation_tries").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM translations").fetchone()[0] == 0


def test_a_text_left_out_of_what_came_back_counts_as_failing(conn):
    clock = ManualClock(MORNING)
    # Away at first, so all of the first turn's texts are still waiting.
    loop = translating_loop(conn, clock, ScriptedTranslator(away=True))
    loop.step()
    waiting = [text for text, _ in Translations(conn).waiting(TRANSLATE_CHARS)]
    assert len(waiting) > 1
    loop.translator = ScriptedTranslator(refuse=frozenset({waiting[0]}))
    clock.advance(TRANSLATE_EVERY)
    loop.step()
    tries = dict(conn.execute("SELECT source, tries FROM translation_tries"))
    assert tries == {waiting[0]: 1}


def test_a_batch_that_failed_as_a_whole_is_tried_again_a_text_at_a_time(conn):
    clock = ManualClock(MORNING)
    loop = translating_loop(conn, clock, ScriptedTranslator(away=True))
    loop.step()
    waiting = [text for text, _ in Translations(conn).waiting(TRANSLATE_CHARS)]
    assert len(waiting) > 1
    translator = ScriptedTranslator(refuse=frozenset(waiting))
    loop.translator = translator
    clock.advance(TRANSLATE_EVERY)
    loop.step()
    # No text is blamed for a batch that failed as a whole...
    assert conn.execute("SELECT COUNT(*) FROM translation_tries").fetchone()[0] == 0
    # ...and the next ones go alone, so only one that fails alone is.
    clock.advance(TRANSLATE_EVERY)
    loop.step()
    assert len(translator.asked[-1]) == 1
    tries = [
        tuple(row)
        for row in conn.execute("SELECT source, tries FROM translation_tries")
    ]
    assert tries == [(translator.asked[-1][0], 1)]


# --- Each action goes in whole ----------------------------------------------------


def locked_on(monkeypatch, cls, name, call=1):
    """Make the `call`th call of `cls.name` fail, as a locked database would, and
    every other call work."""
    real, calls = getattr(cls, name), []

    def write(*args, **kwargs):
        calls.append(args)
        if len(calls) == call:
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(cls, name, write)


def test_a_night_that_fails_partway_is_undone_and_looked_back_on_again(
    conn, monkeypatch
):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    growth = Growth(conn)
    nap = next(a for a in TOWN.places["home"].activities if a.label == "take a nap")
    for number in range(3):
        started = AFTERNOON - timedelta(days=1, minutes=number)
        growth.record(started, nap, Snapshot(nap.label, started, 0.4, {}), 0.6, {}, 0.4)
    reflector = FakeReflector([ProposedBelief("Naps restore me.", nap.label, "lifts")])
    reflector.summary = "I found the old clock."
    nights = Nights(conn)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=growth,
        reflector=reflector,
        nights=nights,
    )
    # Its beliefs are replaced before the night's record fails to go in.
    locked_on(monkeypatch, Nights, "record")
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert growth.beliefs() == []
    assert nights.latest() is None
    clock.advance(timedelta(minutes=1))
    loop.step()  # looks back on the 26th again, at the cost of one more call
    assert len(reflector.contexts) == 2
    assert [belief.text for belief in growth.beliefs()] == ["Naps restore me."]
    assert feed(conn, "noticed").count('came to believe: "Naps restore me."') == 1
    assert nights.latest().summary == "I found the old clock."


def test_mail_that_fails_partway_is_read_again_whole(conn, monkeypatch):
    letters = Letters(conn)
    moss = letters.leave(KEEPER, AFTERNOON, "The moss is soft.")
    kettle = letters.leave(KEEPER, AFTERNOON, "The kettle is on.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("check the mailbox"), letters=letters)
    loop.step()
    clock.advance(timedelta(minutes=5))
    # The first letter is read and remembered before the second fails to be.
    locked_on(monkeypatch, Memory, "remember", call=2)
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert len(letters.unread()) == 2
    assert feed(conn, "noticed") == []
    loop.world.state.underway = None  # free to check again right away
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    assert letters.unread() == []
    assert len(feed(conn, "noticed")) == 2
    remembered = [
        row[0]
        for row in conn.execute(
            "SELECT letter FROM memories WHERE letter IS NOT NULL ORDER BY letter"
        )
    ]
    assert remembered == [moss.id, kettle.id]


def test_a_craft_answer_that_fails_partway_is_heard_once(conn, monkeypatch):
    clock = ManualClock(AFTERNOON)
    loop, crafts, _ = asked(conn, clock)
    crafts.answer(crafts.waiting().id, True, clock.now())
    yes = "the Keeper said yes: it can learn whittling in the workshop"
    # What it makes of the yes goes in before marking it told fails.
    locked_on(monkeypatch, Crafts, "told")
    clock.advance(timedelta(minutes=1))
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert len(crafts.untold()) == 1
    assert yes not in feed(conn, "noticed")
    clock.advance(timedelta(minutes=1))
    loop.step()
    assert feed(conn, "noticed").count(yes) == 1
    assert crafts.untold() == []


def test_keeping_a_find_that_fails_partway_leaves_the_shelf_as_it_was(
    conn, monkeypatch
):
    clock = ManualClock(AFTERNOON)
    mind = LetGo("a pebble 5", "keep what you found", "tidy the den")
    loop, finds = finds_loop(conn, clock, mind)
    fill_shelf(finds, AFTERNOON)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()  # finds the button, then chooses to keep it
    before = [found.name for found in finds.kept()]
    # A pebble is let go to make room before keeping the button fails.
    locked_on(monkeypatch, Finds, "keep_held")
    clock.advance(timedelta(minutes=2))
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert [found.name for found in finds.kept()] == before
    assert finds.held().name == "a brass button"
    assert not [text for text in feed(conn) if text.startswith("let a pebble 5 go")]


# --- Painting at the easel ----------------------------------------------------------

SUN = "background #e9eef2\n# the sun\ncircle 760 220 80 fill #f2c14e"


class EaselPainter:
    """A painter answering with `paintings`, in turn (nothing once they run out), and
    looking at each with `looked` (None: it does not look), keeping what it was
    given; it has it in it to paint while `able`."""

    def __init__(self, *paintings, looked=None, able=True):
        self.paintings = list(paintings)
        self.looked = looked
        self.able = able
        self.contexts = []
        self.looks = []

    def can_paint(self):
        return self.able

    def paint(self, context):
        self.contexts.append(context)
        return self.paintings.pop(0) if self.paintings else None

    def look(self, context):
        self.looks.append(context)
        return self.looked


def easel_loop(conn, tmp_path, painter, screener=None):
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("paint something"),
        writer=DeskWriter(),
        works=Works(conn),
        crafts=Crafts(conn, TOWN),
        practice=Practice(conn),
        painter=painter,
        picture_screener=screener if screener is not None else FakeScreener(),
        paintings_folder=tmp_path / "paintings",
    )
    loop.world.state.location = "workshop"
    return loop, clock


def paint_at_the_easel(loop, clock):
    """Start painting at the easel, and finish."""
    loop.step()
    clock.advance(timedelta(minutes=45))
    loop.step()


def test_at_the_easel_it_paints_looks_mends_and_keeps_its_painting(conn, tmp_path):
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        looked=Looked("Too plain.", "Noon Sun", {1: ""}, "circle 200 200 50 fill #fff"),
    )
    screener = FakeScreener()
    loop, clock = easel_loop(conn, tmp_path, painter, screener)
    paint_at_the_easel(loop, clock)
    [work] = Works(conn).paintings(5)
    assert (work.form, work.title, work.subject, work.place) == (
        "a sketch",
        "Noon Sun",
        "the sun",
        "workshop",
    )
    assert work.body == (
        "background #e9eef2\ncircle 760 220 80 fill #f2c14e\n"
        "circle 200 200 50 fill #ffffff"
    )
    # Its picture, as mended, is what was checked, and what is kept.
    picture = (tmp_path / "paintings" / f"{work.id}.webp").read_bytes()
    assert picture == painted(read_painting(work.body)[0])
    assert screener.pictures == [(picture, "Noon Sun")]
    # It looked at the picture as first painted.
    [look] = painter.looks
    assert look.picture == painted(read_painting(SUN)[0])
    assert 'painted a sketch, "Noon Sun", of the sun' in feed(conn, "did")
    assert conn.execute(
        "SELECT 1 FROM memories "
        "WHERE text = 'painted a sketch, \"Noon Sun\", of the sun'"
    ).fetchone()
    [context] = painter.contexts
    assert context.doing == "painting at the easel"
    assert (context.last, context.earlier, context.resting) == (None, [], frozenset())
    # The note on the go at painting is told what it painted, and what it made of
    # it.
    [note] = loop.writer.practice
    assert note.craft == "painting"
    assert note.made == [
        'What you just painted, a sketch of the sun called "Noon Sun".',
        "What you made of it, looking at it: Too plain.",
    ]


def test_a_painting_it_leaves_as_it_was_is_kept_so(conn, tmp_path):
    painter = EaselPainter(Painted("a sketch", "Noon", "the sun", SUN))
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    [work] = Works(conn).paintings(5)
    assert (work.title, work.body) == ("Noon", SUN)


def test_a_long_subject_is_cut_to_fit_and_the_painting_kept(conn, tmp_path):
    subject = "the heron standing very still at the edge of the pond, " * 3
    painter = EaselPainter(Painted("a sketch", "Heron", subject, SUN))
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    [work] = Works(conn).paintings(5)
    assert work.subject == "the heron standing very still at the edge of the pond, the"


def test_it_is_shown_its_last_painting_and_what_rests(conn, tmp_path):
    works = Works(conn)
    for minute in range(2):
        works.painting(
            "a sketch",
            f"Pond {minute}",
            "the pond",
            SUN,
            MORNING + timedelta(minutes=minute),
            "workshop",
        )
    painter = EaselPainter(Painted("a sketch", "Night", "a pond at night", SUN))
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    [context] = painter.contexts
    assert context.last.title == "Pond 1"
    assert [work.title for work in context.earlier] == ["Pond 0"]
    assert context.resting == {"pond"}
    # It painted what rests anyway: that is not kept.
    assert len(works.paintings(5)) == 2
    assert "stood at the easel but only the same old things came" in feed(conn, "did")
    assert not (tmp_path / "paintings").exists()


def test_a_painting_that_does_not_pass_its_check_is_not_kept(conn, tmp_path):
    painter = EaselPainter(Painted("a sketch", "Noon", "the sun", SUN))
    screener = FakeScreener(Verdict(False, "looks odd"))
    loop, clock = easel_loop(conn, tmp_path, painter, screener)
    paint_at_the_easel(loop, clock)
    assert Works(conn).paintings(5) == []
    assert "painted at the easel, but did not keep what it painted" in feed(conn, "did")
    assert not (tmp_path / "paintings").exists()
    # The go still counts toward the day's, as it cost.
    assert goes_at_the_easel(conn) == 1
    # Nor is one that could not be checked.
    screener.verdict = None
    clock.advance(timedelta(hours=1))
    painter.paintings.append(Painted("a sketch", "Noon", "the sun", SUN))
    paint_at_the_easel(loop, clock)
    assert Works(conn).paintings(5) == []


def test_when_nothing_comes_at_the_easel_the_feed_says_so(conn, tmp_path):
    loop, clock = easel_loop(conn, tmp_path, EaselPainter())
    paint_at_the_easel(loop, clock)
    assert "stood at the easel but nothing came" in feed(conn, "did")
    loop2, clock2 = easel_loop(
        conn,
        tmp_path,
        EaselPainter(Painted("a sketch", "Nothing", "nothing", "star 1 2")),
    )
    clock2.advance(timedelta(hours=1))
    paint_at_the_easel(loop2, clock2)
    assert Works(conn).paintings(5) == []
    # Each go counted all the same.
    assert goes_at_the_easel(conn) == 2


def goes_at_the_easel(conn):
    [(count,)] = conn.execute(
        "SELECT COUNT(*) FROM making_goes WHERE kind = 'painting'"
    )
    return count


def test_the_easel_is_not_offered_once_it_has_had_its_goes_today(conn, tmp_path):
    works = Works(conn)
    for number in range(MOST_PAINTED_A_DAY):
        works.went(PAINTING, MORNING + timedelta(minutes=number))
    loop, _ = easel_loop(conn, tmp_path, EaselPainter())
    offered = [move.label for move in loop.world.offered_moves()]
    assert "paint something" not in offered
    assert "tinker at the workbench" in offered


def test_the_easel_is_not_offered_without_it_in_it_to_paint(conn, tmp_path):
    loop, _ = easel_loop(conn, tmp_path, EaselPainter(able=False))
    assert "paint something" not in [m.label for m in loop.world.offered_moves()]
    loop, _ = easel_loop(conn, tmp_path, EaselPainter())
    assert "paint something" in [m.label for m in loop.world.offered_moves()]


def hung(conn):
    return {frame: work.title for frame, work in Works(conn).hanging().items()}


def test_it_hangs_what_it_chose_to_in_the_first_frame_free(conn, tmp_path):
    works = Works(conn)
    first = works.painting("a sketch", "Old", "the moon", SUN, MORNING, "workshop")
    works.hang(first.id, 1)
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        looked=Looked("Bright.", "Noon", hang=True),
    )
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    # It was shown what hung, as it looked.
    assert {f: w.title for f, w in painter.looks[0].hanging.items()} == {1: "Old"}
    assert hung(conn) == {1: "Old", 2: "Noon"}
    assert 'hung "Noon" in the gallery' in feed(conn, "did")


def test_its_walls_full_it_takes_down_the_one_it_named(conn, tmp_path):
    works = Works(conn)
    for frame in range(1, FRAMES + 1):
        work = works.painting(
            "a sketch",
            f"Old {frame}",
            f"thing {frame}",
            SUN,
            MORNING - timedelta(days=1),
            "workshop",
        )
        works.hang(work.id, frame)
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        looked=Looked("Bright.", "Noon", hang=True, take_down=4),
    )
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    assert hung(conn)[4] == "Noon"
    assert [work.title for work in works.in_storage()] == ["Old 4"]
    assert 'took "Old 4" down to art storage, and hung "Noon" in its place' in feed(
        conn, "did"
    )


def test_what_it_does_not_hang_or_has_no_room_for_goes_to_storage(conn, tmp_path):
    works = Works(conn)
    for frame in range(1, FRAMES + 1):
        work = works.painting(
            "a sketch",
            f"Old {frame}",
            f"thing {frame}",
            SUN,
            MORNING - timedelta(days=1),
            "workshop",
        )
        works.hang(work.id, frame)
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        Painted("a sketch", "Dusk", "the dusk", SUN),
        looked=Looked("Bright.", "Noon", hang=True, take_down=FRAMES + 3),
    )
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    painter.looked = Looked("Quiet.", "Dusk", hang=False)
    clock.advance(timedelta(hours=1))
    paint_at_the_easel(loop, clock)
    assert "Noon" not in hung(conn).values() and "Dusk" not in hung(conn).values()
    assert [work.title for work in works.in_storage()] == ["Dusk", "Noon"]
    assert not [line for line in feed(conn, "did") if line.startswith("hung")]
