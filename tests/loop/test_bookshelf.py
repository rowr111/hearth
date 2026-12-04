from datetime import timedelta

from loop_town import (
    AFTERNOON,
    MORNING,
    TOWN,
    ChooseFirst,
    feed,
    offered,
)

from hearth.loop import Loop
from hearth.reading.books import MOST_A_DAY as MOST_READINGS_A_DAY
from hearth.reading.books import Book, Shelf
from hearth.thinking.reading import Sitting
from hearth.town.clock import ManualClock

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
