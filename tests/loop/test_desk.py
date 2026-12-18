import random
from datetime import timedelta

import pytest
from loop_town import (
    AFTERNOON,
    MORNING,
    TOWN,
    FakeWriter,
    Prefer,
    diary_loop,
    feed,
    interests_loop,
    live,
    local,
    make_loop,
)

from hearth.making.works import LET_GO_AFTER, MOST_A_TOWN_DAY, WRITING, Occasion, Works
from hearth.remembering.diary import Diary
from hearth.remembering.memory import Memory
from hearth.resident.crafts import Crafts
from hearth.resident.interests import Interests
from hearth.resident.practice import Practice
from hearth.thinking.crafts.pieces import PieceText
from hearth.town.clock import ManualClock
from hearth.translations import DIARY_KIND, Translations

# --- Writing the diary ------------------------------------------------------------


def test_finishing_the_diary_writes_an_entry(conn, tmp_path):
    writer = FakeWriter()
    loop, clock, diary = diary_loop(conn, tmp_path, writer)
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()

    [entry] = diary.entries_on(AFTERNOON.date())
    assert entry.text == "Today was a good day."
    [context] = writer.diary_contexts
    assert "finished writing in the diary" in [e.text for e in context.today]
    assert context.feelings == loop.needs.describe()
    assert any(line.startswith(f"{loop.world.place.name}:") for line in context.known)


def test_the_entry_waits_to_be_translated_as_soon_as_it_is_written(conn, tmp_path):
    clock = ManualClock(AFTERNOON)
    translations = Translations(conn)
    translations.track()
    loop = make_loop(
        conn,
        clock,
        Prefer("write in the diary"),
        writer=FakeWriter(),
        diary=Diary(tmp_path / "diary"),
        translations=translations,
    )
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert ("Today was a good day.", DIARY_KIND) in translations.waiting(1000)


def test_when_no_words_come_the_feed_says_so(conn, tmp_path):
    loop, clock, diary = diary_loop(conn, tmp_path, FakeWriter(diary=None))
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert diary.entries_on(AFTERNOON.date()) == []
    assert "sat with the diary but found no words" in feed(conn, "did")


def test_the_diary_is_written_with_today_s_practice_notes(conn, tmp_path):
    """Writing in the diary is practice at writing, but its entry is its written
    work, so it leaves no note of its own."""
    clock = ManualClock(AFTERNOON)
    crafts = Crafts(conn, TOWN)
    crafts.add_note(AFTERNOON - timedelta(days=1), "tinkering", "yesterday's go")
    crafts.add_note(AFTERNOON - timedelta(hours=1), "tinkering", "today's go")
    writer = FakeWriter()
    loop = make_loop(
        conn,
        clock,
        Prefer("write in the diary"),
        writer=writer,
        diary=Diary(tmp_path / "diary"),
        crafts=crafts,
    )
    live(loop, clock, hours=1)
    [context, *_] = writer.diary_contexts
    assert [note.text for note in context.practice_notes] == ["today's go"]
    assert writer.note_contexts == []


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
    [context] = writer.diary_contexts
    assert [r.text for r in context.recollections] == [
        "found a blue feather by the stream"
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
    [context] = writer.diary_contexts
    assert context.recollections == []


# --- Writing of its own at the desk -----------------------------------------------


def desk_loop(conn, writer, **more):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(
        conn,
        clock,
        Prefer("write something of your own"),
        writer=writer,
        works=Works(conn),
        crafts=Crafts(conn, TOWN),
        practice=Practice(conn),
        **more,
    )
    # It sits at the desk, whatever it was doing when a loop before this stopped.
    loop.world.state.location = "home"
    loop.world.state.underway = None
    return loop, clock


def sit_at_the_desk(loop, clock):
    """Start writing at the desk, and finish."""
    loop.step()
    clock.advance(timedelta(minutes=40))
    loop.step()


def test_at_the_desk_it_writes_a_piece_and_notes_what_it_thinks_of_it(conn):
    writer = FakeWriter(pieces=[PieceText("a poem", "Heron", "Grey and still.")])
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
    [context] = writer.piece_contexts
    assert context.at_work.doing == "writing at the desk"
    assert (context.last, context.older, context.serials) == (None, None, [])
    # The note on the go at writing is told what it wrote.
    [note] = writer.note_contexts
    assert note.craft == "writing"
    assert note.made == [
        'What you just wrote, a poem called "Heron":',
        "Grey and still.",
    ]


@pytest.mark.parametrize(("about", "kept"), [("Herons", True), ("kites", False)])
def test_a_piece_about_what_it_is_into_is_kept_as_about_it(conn, about, kept):
    interests = Interests(conn, names=["Juniper", "the Keeper"])
    interests.seed(["herons"], MORNING)
    writer = FakeWriter(
        pieces=[PieceText("a poem", "Heron", "Grey and still.", about=about)]
    )
    loop, clock = desk_loop(conn, writer, interests=interests)
    sit_at_the_desk(loop, clock)
    [context] = writer.piece_contexts
    assert context.at_work.interests == ["herons"]
    [(herons,)] = conn.execute("SELECT id FROM interests WHERE name = 'herons'")
    [(interest,)] = conn.execute("SELECT interest FROM works")
    # A name it does not hold is about none of them.
    assert interest == (herons if kept else None)


def test_it_is_shown_its_own_writing_and_open_serials_at_the_desk(conn):
    works = Works(conn)
    works.piece("a poem", "Moss", "Moss on the stones.", Occasion(MORNING, "home"))
    works.start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "Lit.",
        Occasion(MORNING + timedelta(minutes=1), "home"),
    )
    writer = FakeWriter(
        pieces=[
            PieceText(
                "a little fiction",
                "The Bridge",
                "Then a bridge.",
                serial=1,
                so_far="A lamp, a bridge.",
            )
        ]
    )
    loop, clock = desk_loop(conn, writer)
    sit_at_the_desk(loop, clock)
    [context] = writer.piece_contexts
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
        "Old Thing", "an essay", "It was.", "One", "Once.", Occasion(MORNING, "home")
    )
    writer = FakeWriter(
        pieces=[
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
        ]
    )
    loop, clock = desk_loop(conn, writer)
    sit_at_the_desk(loop, clock)
    did = feed(conn, "did")
    assert 'put "Old Thing" down, not to go on with it' in did
    assert (
        'began a little fiction, "The Lantern Keeper", with its first part, '
        '"The Lamp"' in did
    )
    loop2, clock2 = desk_loop(conn, writer)
    clock2.advance(timedelta(days=1))
    sit_at_the_desk(loop2, clock2)
    assert 'finished "The Lantern Keeper" with its last part, "The End"' in feed(
        conn, "did"
    )
    assert works.open_serials() == []


def test_when_nothing_it_writes_can_be_kept_the_feed_says_so(conn):
    works = Works(conn)
    works.piece("a poem", "Heron", "Earlier.", Occasion(MORNING, "home"))
    loop, clock = desk_loop(
        conn, FakeWriter(pieces=[PieceText("a poem", "heron!", "Grey again.")])
    )
    sit_at_the_desk(loop, clock)
    assert "sat at the desk but found no words of its own" in feed(conn, "did")
    assert [work.title for work in works.latest(5)] == ["Heron"]
    # The go still counts toward the day's, as it cost.
    [(at,)] = conn.execute("SELECT at FROM making_goes WHERE kind = 'writing'")
    assert at is not None


def test_the_desk_is_not_offered_once_it_has_had_its_goes_today(conn):
    works = Works(conn)
    for number in range(MOST_A_TOWN_DAY):
        works.went(WRITING, MORNING + timedelta(minutes=number))
    loop, _ = desk_loop(conn, FakeWriter())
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
        Occasion(AFTERNOON - LET_GO_AFTER, "home"),
    )
    loop, clock = desk_loop(conn, FakeWriter())
    sit_at_the_desk(loop, clock)
    assert 'let "Old Thing" go, after leaving it so long' in feed(conn, "did")
    assert works.open_serials() == []


# --- Rereading the diary ----------------------------------------------------------


def test_an_older_diary_lets_juniper_reread_it(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(AFTERNOON - timedelta(days=3), "I found a blue feather. It was lovely.")
    clock = ManualClock(AFTERNOON)
    loop = make_loop(
        conn,
        clock,
        Prefer("read the old diary"),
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
    loop = make_loop(
        conn,
        ManualClock(AFTERNOON),
        Prefer("read the old diary"),
        diary=diary,
    )
    loop.step()
    assert loop.world.state.underway.move.label != "read the old diary"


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
