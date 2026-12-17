"""The books on the den's bookshelf (see reading.books): the list, the pages a sitting
reads, the bookmarks, the limit a day, and the notebook."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from hearth.languages import LANGUAGES
from hearth.reading.books import (
    BOOK_KINDS,
    FINISHED,
    MOST_A_DAY,
    MOST_LINE_CHARS,
    PAGE_CHARS,
    PAGE_WORDS,
    PUT_DOWN,
    READING,
    Book,
    BooksError,
    Shelf,
    book_key,
    in_pages,
    load_book_words,
    load_books,
    parse_books,
)

# A town morning, after the day began at 4 am.
NOW = datetime(2026, 12, 2, 9).astimezone()
WALDEN = Book(
    key="henry-david-thoreau-walden",
    title="Walden",
    author="Henry David Thoreau",
    about="A cabin by a pond.",
    kind="nature",
    language="en",
    source="https://standardebooks.org/ebooks/henry-david-thoreau/walden",
)
MITTENS = Book(
    key="aozora-637",
    title="Buying Mittens",
    author="Niimi Nankichi",
    about="A fox cub buys mittens.",
    kind="childrens",
    language="ja",
    source="https://www.aozora.gr.jp/cards/000121/card637.html",
)
LISTED = {
    "title": "Walden",
    "author": "Henry David Thoreau",
    "about": "A cabin by a pond.",
    "kind": "nature",
    "language": "en",
    "source": "https://standardebooks.org/ebooks/henry-david-thoreau/walden",
}


def words(count, start=0):
    return " ".join(f"w{number}" for number in range(start, start + count))


def shelf_with(conn, tmp_path, texts):
    """A shelf of WALDEN and MITTENS, with the texts given fetched (by key)."""
    for key, text in texts.items():
        (tmp_path / f"{key}.txt").write_text(text, encoding="utf-8")
    return Shelf(conn, [WALDEN, MITTENS], tmp_path)


# --- The list ------------------------------------------------------------------------


def test_the_real_list_has_sixty_one_books_each_with_its_own_key():
    books = load_books()
    assert len(books) == 61
    assert sum(book.language == "en" for book in books) == 46
    assert len({book.key for book in books}) == 61
    assert {book.kind for book in books} <= set(BOOK_KINDS)
    assert {book.language for book in books} == set(LANGUAGES)


def test_a_book_is_known_by_a_key_from_its_page():
    assert book_key(WALDEN.source) == "henry-david-thoreau-walden"
    assert (
        book_key(
            "https://standardebooks.org/ebooks/johanna-spyri/heidi/elisabeth-p-stork"
        )
        == "johanna-spyri-heidi-elisabeth-p-stork"
    )
    assert book_key(MITTENS.source) == "aozora-637"
    assert book_key("https://www.gutenberg.org/ebooks/1887") == "gutenberg-1887"


@pytest.mark.parametrize(
    "source",
    [
        "http://standardebooks.org/ebooks/henry-david-thoreau/walden",
        "https://standardebooks.org/ebooks/walden",
        "https://example.org/ebooks/henry-david-thoreau/walden",
        "https://www.aozora.gr.jp/cards/121/card637.html",
        "https://www.aozora.gr.jp/index_pages/person121.html",
        "http://www.gutenberg.org/ebooks/1887",
        "https://www.gutenberg.org/ebooks/search",
        "https://www.gutenberg.org/ebooks/0",
        # The mirror a book's text is fetched from is not its page.
        "https://gutenberg.pglaf.org/cache/epub/1887/pg1887.txt",
    ],
)
def test_a_page_from_anywhere_else_is_refused(source):
    with pytest.raises(BooksError, match="is not the page"):
        book_key(source)


def test_a_listed_book_is_read_with_its_translator_if_it_has_one():
    [book] = parse_books({"books": [{**LISTED, "translator": " Someone "}]})
    assert book == replace(WALDEN, translator="Someone")
    assert parse_books({"books": [LISTED]}) == (WALDEN,)


def test_a_listed_book_is_read_with_the_words_its_text_begins_and_ends_at():
    begun = {**LISTED, "begins": "Economy", "ends": "the morning star."}
    [book] = parse_books({"books": [begun]})
    assert (book.begins, book.ends) == ("Economy", "the morning star.")
    assert (WALDEN.begins, WALDEN.ends) == (None, None)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"kind": "cookbook"}, "'kind' must be one of"),
        ({"language": "fr"}, "'language' must be one of"),
        ({"title": " "}, "'title' must be some text"),
        ({"translator": ""}, "'translator' must be some text"),
        ({"begins": ""}, "'begins' must be some text"),
        ({"ends": " "}, "'ends' must be some text"),
    ],
)
def test_a_book_listed_wrongly_is_refused(change, why):
    with pytest.raises(BooksError, match=why):
        parse_books({"books": [{**LISTED, **change}]})


def test_a_book_listed_twice_is_refused():
    with pytest.raises(BooksError, match="more than once"):
        parse_books({"books": [LISTED, LISTED]})


# --- The pages a sitting reads -------------------------------------------------------


def test_only_the_books_fetched_are_on_the_shelf(conn, tmp_path):
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: "Some text."})
    assert shelf.on_shelf() == [WALDEN]
    assert shelf.next_pages(MITTENS) is None
    assert shelf.room_to_read(NOW)
    assert not Shelf(conn, [WALDEN], tmp_path / "empty").room_to_read(NOW)


def test_a_sitting_reads_whole_paragraphs_to_about_so_many_words(conn, tmp_path):
    paragraphs = [words(700, start) for start in range(0, 7000, 700)]
    text = "\n\n".join(paragraphs)
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: text})
    pages = shelf.next_pages(WALDEN)
    assert pages is not None
    # Three paragraphs make it past PAGE_WORDS.
    assert pages.text == "\n\n".join(paragraphs[:3])
    assert 3 * 700 >= PAGE_WORDS
    assert (pages.start, pages.first, pages.last) == (0, True, False)
    assert text[pages.end :].startswith(paragraphs[3])


def test_the_next_sitting_goes_on_from_the_bookmark_to_the_end(conn, tmp_path):
    paragraphs = [words(1500, start) for start in range(0, 4500, 1500)]
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: "\n\n".join(paragraphs)})
    first = shelf.next_pages(WALDEN)
    assert first is not None and first.text == "\n\n".join(paragraphs[:2])
    shelf.read(first, NOW, "A good start.", None, go_on=True)
    second = shelf.next_pages(WALDEN)
    assert second is not None
    assert (second.text, second.first, second.last) == (paragraphs[2], False, True)


def test_a_paragraph_that_runs_long_ends_at_a_sentence(conn, tmp_path):
    long = " ".join(f"word{number}." for number in range(3 * PAGE_WORDS))
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: long})
    pages = shelf.next_pages(WALDEN)
    assert pages is not None
    assert len(pages.text.split()) == PAGE_WORDS
    assert not pages.last


def test_a_book_in_japanese_is_read_by_characters(conn, tmp_path):
    stop = chr(0x3002)
    line = chr(0x304D) * 99 + stop
    text = "\n\n".join([line] * 100)
    shelf = shelf_with(conn, tmp_path, {MITTENS.key: text})
    pages = shelf.next_pages(MITTENS)
    assert pages is not None
    assert pages.text.count(stop) == PAGE_CHARS // 100


# --- Bookmarks ------------------------------------------------------------------------


def test_reading_marks_how_it_stands_with_the_book(conn, tmp_path):
    text = "\n\n".join(words(1500, start) for start in range(0, 9000, 1500))
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: text})
    assert shelf.open_book() is None
    pages = shelf.next_pages(WALDEN)
    reading = shelf.read(pages, NOW, "A cabin.", None, go_on=True)
    assert reading.standing.status == READING
    assert reading.standing.place == pages.end
    assert shelf.open_book() == WALDEN
    assert shelf.last_struck(WALDEN) == "A cabin."
    assert 0 < shelf.how_far(WALDEN) < 1
    # Put down, it is no longer the book open.
    pages = shelf.next_pages(WALDEN)
    later = NOW + timedelta(hours=1)
    assert shelf.read(pages, later, "Slow.", None, go_on=False).standing.status == (
        PUT_DOWN
    )
    assert shelf.open_book() is None
    assert shelf.last_struck(WALDEN) == "Slow."


def test_how_far_follows_the_book_s_text_when_it_is_fetched_again(conn, tmp_path):
    text = "\n\n".join(words(1500, start) for start in range(0, 9000, 1500))
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: text})
    shelf.read(shelf.next_pages(WALDEN), NOW, "A cabin.", None, go_on=True)
    far = shelf.how_far(WALDEN)
    shelf_with(conn, tmp_path, {WALDEN.key: text + text})
    assert shelf.how_far(WALDEN) == pytest.approx(far / 2)


def test_a_book_finished_begins_again_from_the_start(conn, tmp_path):
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: words(100)})
    pages = shelf.next_pages(WALDEN)
    assert pages.last
    reading = shelf.read(pages, NOW, "Short and sweet.", None, go_on=True)
    assert (reading.standing.status, reading.standing.finished) == (FINISHED, 1)
    assert shelf.open_book() is None
    again = shelf.next_pages(WALDEN)
    assert (again.start, again.first) == (0, True)
    later = NOW + timedelta(days=3)
    reading = shelf.read(again, later, "Still sweet.", None, go_on=True)
    assert (reading.standing.finished, reading.standing.started_at) == (2, later)


def test_it_reads_so_many_times_a_day(conn, tmp_path):
    text = "\n\n".join(words(100, start) for start in range(0, 10000, 100))
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: text})
    for number in range(MOST_A_DAY):
        assert shelf.room_today(NOW)
        pages = shelf.next_pages(WALDEN)
        shelf.read(pages, NOW + timedelta(minutes=number), "More.", None, go_on=True)
    assert not shelf.room_today(NOW)
    assert not shelf.room_to_read(NOW)
    assert shelf.room_today(NOW + timedelta(days=1))


# --- The notebook ----------------------------------------------------------------------


def test_a_line_from_the_pages_goes_in_the_notebook(conn, tmp_path):
    text = "I went to the woods because I wished to live deliberately."
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: text})
    pages = shelf.next_pages(WALDEN)
    line = '"I wished to live deliberately."'
    reading = shelf.read(pages, NOW, "Deliberately!", line, go_on=True)
    assert reading.line == "I wished to live deliberately."
    [row] = conn.execute("SELECT book, line, reading FROM notebook").fetchall()
    assert tuple(row) == (WALDEN.key, reading.line, reading.id)


def test_a_line_not_in_the_pages_is_not_copied(conn, tmp_path):
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: "Simplify, simplify."})
    pages = shelf.next_pages(WALDEN)
    reading = shelf.read(pages, NOW, "Simple.", "Complicate, complicate.", go_on=True)
    assert reading.line is None
    assert conn.execute("SELECT COUNT(*) FROM notebook").fetchone()[0] == 0


def test_a_line_matches_whatever_its_quotation_marks_and_spaces():
    curly = f"He said, {chr(0x201C)}Simplify,\nsimplify.{chr(0x201D)}"
    assert in_pages('He said, "Simplify, simplify."', curly) == (
        'He said, "Simplify, simplify."'
    )
    assert in_pages("  ", curly) is None
    assert in_pages(None, curly) is None


def test_the_notebook_by_book_and_the_books_finished_come_newest_first(conn, tmp_path):
    walden = "Simplify, simplify. Live deliberately."
    shelf = shelf_with(conn, tmp_path, {WALDEN.key: walden, MITTENS.key: "Snow."})
    hour = timedelta(hours=1)
    shelf.read(shelf.next_pages(WALDEN), NOW, "Plain.", "Simplify, simplify.", True)
    shelf.read(shelf.next_pages(MITTENS), NOW + hour, "Cold.", "Snow.", True)
    shelf.read(shelf.next_pages(WALDEN), NOW + 2 * hour, "Again.", walden[20:], True)
    # The book it copied from last first, each with how many lines it copied from
    # it in all, and the last of them, newest first.
    by_book = shelf.notebook(5)
    assert [(c.book, c.count) for c in by_book] == [(WALDEN, 2), (MITTENS, 1)]
    assert [(c.line, c.at) for c in by_book[0].newest] == [
        ("Live deliberately.", NOW + 2 * hour),
        ("Simplify, simplify.", NOW),
    ]
    assert [(c.count, [line.line for line in c.newest]) for c in shelf.notebook(1)] == [
        (2, ["Live deliberately."]),
        (1, ["Snow."]),
    ]
    assert [(book, standing.finished) for book, standing in shelf.finished_books()] == [
        (WALDEN, 2),
        (MITTENS, 1),
    ]


def test_the_books_words_come_in_english_and_from_the_japanese_file(tmp_path):
    heidi = replace(WALDEN, key="heidi", title="Heidi", translator="Someone")
    japanese = tmp_path / "books.toml"
    japanese.write_text(
        '[books.heidi]\ntitle = "Heidi"\nauthor = "Spyri"\nabout = "Alps."\n',
        encoding="utf-8",
    )
    words = load_book_words([heidi], japanese)
    assert words["en"]["heidi"].author == "Henry David Thoreau, translated by Someone"
    assert words["ja"]["heidi"].about == "Alps."


@pytest.mark.parametrize(
    ("written", "why"),
    [
        ("", "needs a \\[books.<key>\\] table"),
        ('[books.other]\ntitle = "x"\nauthor = "y"\nabout = "z"\n', "missing"),
        ('[books.heidi]\ntitle = "x"\nauthor = "y"\n', "'about' must be some text"),
    ],
)
def test_japanese_books_words_missing_or_extra_are_refused(tmp_path, written, why):
    heidi = replace(WALDEN, key="heidi")
    japanese = tmp_path / "books.toml"
    japanese.write_text(written, encoding="utf-8")
    with pytest.raises(BooksError, match=why):
        load_book_words([heidi], japanese)


def test_the_real_japanese_words_have_every_book():
    words = load_book_words(load_books())
    assert len(words["ja"]) == len(words["en"]) == 61


def test_a_line_too_long_is_not_copied():
    long = "a" * (MOST_LINE_CHARS + 1)
    assert in_pages(long, long) is None
    assert in_pages(long[:-1], long) == long[:-1]
