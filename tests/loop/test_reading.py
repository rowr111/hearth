import random
from datetime import timedelta

from loop_town import (
    AFTERNOON,
    MORNING,
    TOWN,
    ChooseFirst,
    Prefer,
    feed,
    interests_loop,
    live,
    local,
    offered,
)

from hearth.loop import Loop
from hearth.making.works import MOST_TOP_FOLDERS, Works
from hearth.reading.books import MOST_A_DAY as MOST_READINGS_A_DAY
from hearth.reading.books import Book, Shelf
from hearth.remembering.diary import Diary
from hearth.remembering.lookups import BREATHER, Lookups, Source
from hearth.resident.threads import ProposedThread, Threads
from hearth.thinking.looking import LookedUp
from hearth.thinking.reading import Sitting
from hearth.thinking.tidying import Filing, Renaming, Tidy
from hearth.town.clock import ManualClock, reflection_day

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


# --- Tidying the cabinet as it looks over its work --------------------------------


class Tidying:
    """A tidier that makes the moves it is given, keeping what it was told."""

    def __init__(self, tidy=None):
        self.tidy_made = tidy
        self.told = []

    def tidy(self, context):
        self.told.append(context)
        return self.tidy_made


def tidy_over_work(conn, tidier):
    """Look over its work at the gallery with `tidier`, and finish."""
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("look over your work"),
        works=Works(conn),
        tidier=tidier,
        rng=random.Random(1),
    )
    loop.world.state.location = "gallery"
    loop.step()
    clock.advance(timedelta(minutes=15))
    loop.step()


def write(conn, *titles):
    """Pieces written that morning, each a minute after the one before."""
    works = Works(conn)
    for minute, title in enumerate(titles):
        works.piece(
            "a poem",
            title,
            f"{title} all day.",
            MORNING + timedelta(minutes=minute),
            "home",
        )


def test_looking_over_its_work_it_files_what_is_loose_as_it_chooses(conn):
    write(conn, "Heron", "Rain", "Moss")
    tidier = Tidying(
        Tidy(
            renamed=(),
            filed=(
                Filing(1, "Green things", None),
                Filing(2, "Weather", "Outdoors"),
                Filing(3, "Birds", None),
            ),
            taken_out=(),
        )
    )
    tidy_over_work(conn, tidier)
    # Told of every piece, newest first, how each begins, and its folders.
    [told] = tidier.told
    assert [(p.title, p.folder, p.start) for p in told.pieces] == [
        ("Moss", None, "Moss all day."),
        ("Rain", None, "Rain all day."),
        ("Heron", None, "Heron all day."),
    ]
    assert told.folders == ()
    works = Works(conn)
    folders = {folder.id: folder.name for folder in works.folders()}
    assert {k.title: folders[k.folder] for k in works.in_cabinet()} == {
        "Moss": "Green things",
        "Rain": "Weather",
        "Heron": "Birds",
    }
    did = (
        "tidied the writing cabinet: filed 3 pieces in its folders and made new "
        'folders called "Birds", "Green things", "Outdoors" and "Weather"'
    )
    assert did in feed(conn, "did")
    assert conn.execute("SELECT 1 FROM memories WHERE text = ?", (did,)).fetchone()


def test_with_everything_filed_and_room_to_spare_it_does_not_tidy(conn):
    write(conn, "Heron")
    works = Works(conn)
    [heron] = works.in_cabinet()
    works.file(heron, "Birds", None, MORNING)
    tidier = Tidying()
    tidy_over_work(conn, tidier)
    assert tidier.told == []
    assert not [line for line in feed(conn, "did") if "cabinet" in line]


def test_it_renames_before_filing_and_a_move_past_the_limits_is_left_out(conn):
    write(conn, "Heron", "Rain")
    works = Works(conn)
    heron = works.in_cabinet()[1]
    works.file(heron, "Birds", None, MORNING)
    for n in range(MOST_TOP_FOLDERS - 1):
        works.file(heron, f"Spare {n}", None, MORNING)
    works.file(heron, "Birds", None, MORNING)
    tidier = Tidying(
        Tidy(
            renamed=(Renaming("birds", None, "Feathers"), Renaming("Gone", None, "X")),
            # Under the folder's new name; and a ninth folder there is no room for.
            filed=(Filing(2, "Feathers", None), Filing(1, "Weather", None)),
            taken_out=(),
        )
    )
    tidy_over_work(conn, tidier)
    rain, heron = works.in_cabinet()
    feathers = works.folder_named("Feathers")
    assert feathers is not None
    assert (heron.folder, rain.folder) == (feathers.id, None)
    # The spare folders were empty, so they were let go.
    assert [folder.name for folder in works.folders()] == ["Feathers"]
    assert "tidied the writing cabinet: renamed a folder" in feed(conn, "did")


def test_over_its_room_what_it_takes_out_goes_and_then_the_oldest(conn, monkeypatch):
    monkeypatch.setattr("hearth.loop.reading.IN_CABINET", 2)
    write(conn, "Heron", "Rain", "Moss", "Fern")
    tidier = Tidying(Tidy(renamed=(), filed=(), taken_out=(2,)))
    tidy_over_work(conn, tidier)
    [told] = tidier.told
    assert told.room == 2
    works = Works(conn)
    assert [kept.title for kept in works.in_cabinet()] == ["Fern", "Rain"]
    assert [kept.title for kept in works.archived()] == ["Moss", "Heron"]
    assert "tidied the writing cabinet: took 2 pieces out to the archive" in feed(
        conn, "did"
    )


def test_without_a_tidier_its_writing_stays_loose_and_the_oldest_go(conn, monkeypatch):
    monkeypatch.setattr("hearth.loop.reading.IN_CABINET", 1)
    write(conn, "Heron", "Rain")
    look_over_work(conn)
    works = Works(conn)
    [rain] = works.in_cabinet()
    assert (rain.title, rain.folder) == ("Rain", None)
    assert [kept.title for kept in works.archived()] == ["Heron"]


# --- Reading at the den's bookshelf -----------------------------------------------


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


# --- Looking things up ------------------------------------------------------------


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
