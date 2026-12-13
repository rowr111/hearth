"""The books on the den's bookshelf (see content/books.toml), read a few pages at a
sitting (see loop.bookshelf), each from its own text in the data folder (see
fetching); how the resident stands with each, by its bookmark; its notebook of
lines it loved; and the books' words in each language the pages come in (see
load_book_words).

Some limits are kept here, in code, whatever the reader says: a sitting reads the
next PAGE_WORDS words from the bookmark (PAGE_CHARS characters, for a book in
Japanese), to the end of a paragraph, or to the end of a sentence in a paragraph
that runs long; at most MOST_A_DAY sittings in a town day (see room_today); and a
line goes in the notebook only if it is word for word in the pages just read, but
for spaces and the kind of quotation marks, and at most MOST_LINE_CHARS long.
"""

import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from hearth import storage
from hearth.config import CONTENT_DIR
from hearth.languages import LANGUAGES
from hearth.storage import db_time, parse_db_time
from hearth.toml_files import (
    choice,
    entry_list,
    load_toml,
    optional_text,
    repeated,
    same_keys,
    text,
)
from hearth.town.clock import today_span
from hearth.words import QUOTES, fold_quotes, one_line

BOOKS_FILE = CONTENT_DIR / "books.toml"
# The books' words in Japanese (see load_book_words).
JAPANESE_BOOKS_FILE = CONTENT_DIR / "ja" / "books.toml"
type Kind = Literal[
    "nature",
    "childrens",
    "poetry",
    "tales",
    "crafts",
    "adventure",
    "essays",
    "fiction",
]
KINDS: tuple[Kind, ...] = (
    "nature",
    "childrens",
    "poetry",
    "tales",
    "crafts",
    "adventure",
    "essays",
    "fiction",
)
# Where the books come from (see fetching).
STANDARD_EBOOKS = "standardebooks.org"
AOZORA = "www.aozora.gr.jp"
GUTENBERG = "www.gutenberg.org"

PAGE_WORDS = 2000
PAGE_CHARS = 4000
MOST_A_DAY = 4
MOST_LINE_CHARS = 300

# How it stands with a book it has opened.
type Status = Literal["reading", "put down", "finished"]
READING: Status = "reading"
PUT_DOWN: Status = "put down"
FINISHED: Status = "finished"

# The end of a sentence, in English and in Japanese.
SENTENCE_END = re.compile(r"[.!?][\"')\]]*$")
JAPANESE_STOP = chr(0x3002)


class BooksError(ValueError):
    """The list of books cannot be read: why, in a sentence."""


@dataclass(frozen=True, slots=True)
class Book:
    """A book on the shelf, as content/books.toml lists it: its key (from its
    source, see book_key), title, author, a line about it, its kind, its language,
    its page at its source, and its translator, for a translation; and the words
    its text begins at (`begins`), for one whose title page, contents or publisher's
    notes come first, unmarked, and the words it ends with (`ends`), for one with an
    index, corrections or advertisements after it (see fetching)."""

    key: str
    title: str
    author: str
    about: str
    kind: Kind
    language: str
    source: str
    translator: str | None = None
    begins: str | None = None
    ends: str | None = None


@dataclass(frozen=True, slots=True)
class Standing:
    """How the resident stands with a book it has opened: its bookmark (how far
    into the book's text it has read), whether it is reading it, put it down or
    finished it, when it began it and last read it (town time), and how many times
    it has finished it."""

    book: str
    place: int
    status: Status
    started_at: datetime
    read_at: datetime
    finished: int


@dataclass(frozen=True, slots=True)
class Pages:
    """The pages a sitting reads: from `start` to `end` in the book's text, the
    text itself, and whether they begin the book and whether they end it."""

    book: Book
    start: int
    end: int
    text: str
    first: bool
    last: bool


@dataclass(frozen=True, slots=True)
class Reading:
    """A sitting kept: its id, how the resident stands with the book after it, and
    the line it copied into its notebook, if one went in."""

    id: int
    standing: Standing
    line: str | None


@dataclass(frozen=True, slots=True)
class Copied:
    """A line in the resident's notebook: the book it is from, the line, and when
    it was copied (town time)."""

    book: Book
    line: str
    at: datetime


@dataclass(frozen=True, slots=True)
class CopiedFrom:
    """The lines in the resident's notebook from one book (see Shelf.notebook): the
    book, how many it copied from it in all, and the last of them, newest first."""

    book: Book
    count: int
    newest: tuple[Copied, ...]


@dataclass(frozen=True, slots=True)
class BookWords:
    """How a book is named in a language: its title, its author (and translator,
    if it has one), and the line about it."""

    title: str
    author: str
    about: str


def book_key(source: str) -> str:
    """A book's key, from its page at its source: a Standard Ebooks ebook's path
    ("henry-david-thoreau-walden"), "aozora-" and an Aozora Bunko card's number
    ("aozora-43754"), or "gutenberg-" and a Project Gutenberg ebook's number
    ("gutenberg-1887"). Raises BooksError for any other page."""
    parts = urlsplit(source)
    path = parts.path.strip("/").split("/")
    if parts.scheme == "https" and parts.netloc == STANDARD_EBOOKS:
        names = path[1:]
        if (
            path[0] == "ebooks"
            and len(names) >= 2
            and all(re.fullmatch(r"[a-z0-9_-]+", name) for name in names)
        ):
            return "-".join(names).replace("_", "-")
    if parts.scheme == "https" and parts.netloc == AOZORA and len(path) == 3:
        card = re.fullmatch(r"card(\d+)\.html", path[2])
        if path[0] == "cards" and re.fullmatch(r"\d{6}", path[1]) and card:
            return f"aozora-{card.group(1)}"
    if (
        parts.scheme == "https"
        and parts.netloc == GUTENBERG
        and len(path) == 2
        and path[0] == "ebooks"
        and re.fullmatch(r"[1-9]\d*", path[1])
    ):
        return f"gutenberg-{path[1]}"
    raise BooksError(
        f"{source!r} is not the page of a Standard Ebooks ebook, an Aozora Bunko "
        "card or a Project Gutenberg ebook."
    )


def load_books(path: Path = BOOKS_FILE) -> tuple[Book, ...]:
    """The books listed in `path` (see content/books.toml). Raises BooksError if
    the list cannot be read."""
    data = load_toml(path, BooksError, missing=f"No list of books at {path}.")
    return parse_books(data)


def parse_books(data: Mapping[str, Any]) -> tuple[Book, ...]:
    raw_books = entry_list(data, "books", BooksError)
    books = tuple(
        _parse_book(raw, f"book {number}")
        for number, raw in enumerate(raw_books, start=1)
    )
    twice = repeated(book.key for book in books)
    if twice:
        raise BooksError(f"These books are listed more than once: {twice}.")
    return books


def load_book_words(
    books: Sequence[Book], path: Path = JAPANESE_BOOKS_FILE
) -> dict[str, dict[str, BookWords]]:
    """Each book's words, by language and then by the book's key: in English from
    the list itself (its translator, if any, after its author), and in Japanese from
    `path` (see content/ja/books.toml), which must have every book on the list,
    with all its words, and nothing else. Raises BooksError if it does not."""
    english = {
        book.key: BookWords(
            book.title,
            book.author
            if book.translator is None
            else f"{book.author}, translated by {book.translator}",
            book.about,
        )
        for book in books
    }
    data = load_toml(path, BooksError, missing=f"No Japanese book words at {path}.")
    raw = data.get("books")
    if not isinstance(raw, dict):
        raise BooksError(f"{path.name} needs a [books.<key>] table for each book.")
    same_keys(
        raw,
        (book.key for book in books),
        BooksError,
        f"{path.name} must have every book's words",
    )
    japanese = {}
    for key, entry in raw.items():
        where = f"{path.name}'s {key}"
        if not isinstance(entry, Mapping):
            raise BooksError(f"In {where}: a book's words must be a table.")
        japanese[key] = BookWords(
            text(entry, "title", where, BooksError),
            text(entry, "author", where, BooksError),
            text(entry, "about", where, BooksError),
        )
    return {"en": english, "ja": japanese}


def _parse_book(raw: Any, where: str) -> Book:
    if not isinstance(raw, Mapping):
        raise BooksError(f"In {where}: a book must be a table.")
    kind = choice(raw, "kind", where, BooksError, KINDS)
    language = choice(raw, "language", where, BooksError, LANGUAGES)
    source = text(raw, "source", where, BooksError)
    return Book(
        key=book_key(source),
        title=text(raw, "title", where, BooksError),
        author=text(raw, "author", where, BooksError),
        about=text(raw, "about", where, BooksError),
        kind=kind,
        language=language,
        source=source,
        translator=optional_text(raw, "translator", where, BooksError),
        begins=optional_text(raw, "begins", where, BooksError),
        ends=optional_text(raw, "ends", where, BooksError),
    )


class Shelf:
    """The den's bookshelf: the books listed (`books`); those whose text has been
    fetched into `folder`, one file each, named by its key (see fetching); and how
    the resident stands with them, its sittings and its notebook (the bookmarks,
    readings and notebook tables)."""

    def __init__(
        self, conn: sqlite3.Connection, books: Sequence[Book], folder: Path
    ) -> None:
        self.conn = conn
        self.books = tuple(books)
        self.folder = folder
        self._by_key = {book.key: book for book in self.books}

    def path(self, book: Book) -> Path:
        """Where `book`'s text is, once fetched."""
        return self.folder / f"{book.key}.txt"

    def on_shelf(self) -> list[Book]:
        """The books whose text has been fetched, in the list's order."""
        return [book for book in self.books if self.path(book).is_file()]

    def standing(self, book: Book) -> Standing | None:
        """How it stands with `book`, if it has opened it."""
        row = self.conn.execute(f"{BOOKMARKS} WHERE book = ?", (book.key,)).fetchone()
        return _standing(row) if row is not None else None

    def how_far(self, book: Book) -> float | None:
        """How far into `book` it has read, from 0 to 1, if it has opened it and its
        text is on the shelf."""
        standing = self.standing(book)
        try:
            size = len(self.path(book).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        if standing is None or not size:
            return None
        return min(1.0, standing.place / size)

    def last_struck(self, book: Book) -> str | None:
        """What struck it at its last sitting with `book`, if it had one."""
        row = self.conn.execute(
            "SELECT struck FROM readings WHERE book = ? ORDER BY read_at DESC, id DESC"
            " LIMIT 1",
            (book.key,),
        ).fetchone()
        return row["struck"] if row is not None else None

    def open_book(self) -> Book | None:
        """The book it is reading, if any: of those it has opened and neither put
        down nor finished, the one it read last, while its text is on the shelf."""
        rows = self.conn.execute(
            f"{BOOKMARKS} WHERE status = ? ORDER BY read_at DESC", (READING,)
        )
        for row in rows:
            book = self._by_key.get(row["book"])
            if book is not None and self.path(book).is_file():
                return book
        return None

    def finished_books(self) -> list[tuple[Book, Standing]]:
        """The books it has finished at least once, the one it read last first,
        each with how it stands with it."""
        rows = self.conn.execute(
            f"{BOOKMARKS} WHERE finished > 0 ORDER BY read_at DESC"
        )
        return [
            (self._by_key[row["book"]], _standing(row))
            for row in rows
            if row["book"] in self._by_key
        ]

    def notebook(self, most: int) -> list[CopiedFrom]:
        """Its notebook, by the book each line is from, of the books still on the
        list: the one it copied from last first, each with how many lines it copied
        from it in all, and the last `most` of them, newest first."""
        rows = self.conn.execute(
            "SELECT book, line, copied_at, copied FROM ("
            " SELECT id, book, line, copied_at,"
            " ROW_NUMBER() OVER ("
            "  PARTITION BY book ORDER BY copied_at DESC, id DESC) AS nth,"
            " COUNT(*) OVER (PARTITION BY book) AS copied"
            " FROM notebook)"
            " WHERE nth <= ? ORDER BY copied_at DESC, id DESC",
            (most,),
        )
        # Newest first, so each book comes first with its newest line, and the
        # books in the order it last copied from them.
        by_book: dict[str, tuple[int, list[Copied]]] = {}
        for row in rows:
            book = self._by_key.get(row["book"])
            if book is None:
                continue
            _, lines = by_book.setdefault(book.key, (row["copied"], []))
            lines.append(Copied(book, row["line"], parse_db_time(row["copied_at"])))
        return [
            CopiedFrom(self._by_key[key], count, tuple(lines))
            for key, (count, lines) in by_book.items()
        ]

    def room_today(self, now: datetime) -> bool:
        """Whether it may read more today: it has had fewer than MOST_A_DAY
        sittings in the town day `now` is in."""
        start, end = today_span(now)
        (count,) = self.conn.execute(
            "SELECT COUNT(*) FROM readings WHERE read_at >= ? AND read_at < ?",
            (db_time(start), db_time(end)),
        ).fetchone()
        return count < MOST_A_DAY

    def room_to_read(self, now: datetime) -> bool:
        """Whether it can read now: there are books on the shelf, and it may read
        more today (see room_today)."""
        return any(self.path(book).is_file() for book in self.books) and (
            self.room_today(now)
        )

    def next_pages(self, book: Book) -> Pages | None:
        """The next pages of `book`, from its bookmark (from the start, for a book
        not begun, or finished and to be read again); or None if its text is not on
        the shelf, or has nothing in it."""
        try:
            whole = self.path(book).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        standing = self.standing(book)
        start = 0
        if standing is not None and standing.status != FINISHED:
            start = standing.place
        # Past a text fetched again shorter, it begins again.
        if not whole[start:].strip():
            start = 0
        end = _pages_end(whole, start, book.language)
        pages = whole[start:end].strip()
        if not pages:
            return None
        return Pages(
            book=book,
            start=start,
            end=end,
            text=pages,
            first=start == 0,
            last=not whole[end:].strip(),
        )

    def read(
        self,
        pages: Pages,
        at: datetime,
        struck: str,
        line: str | None,
        go_on: bool,
    ) -> Reading:
        """Keep a sitting with `pages` at `at`: what struck it, and `line`, which
        goes in the notebook if it is from these pages (see in_pages); move the
        bookmark on to the pages' end; and mark the book finished if they end it,
        put down if it does not go on with it, or still being read."""
        book = pages.book
        before = self.standing(book)
        if pages.last:
            status = FINISHED
        elif go_on:
            status = READING
        else:
            status = PUT_DOWN
        finished = (before.finished if before is not None else 0) + (
            1 if pages.last else 0
        )
        # Begun again from the start, a book counts as begun anew.
        started = at if before is None or pages.first else before.started_at
        kept = in_pages(line, pages.text)
        with storage.transaction(self.conn):
            reading_id = self.conn.execute(
                "INSERT INTO readings (book, start, end, struck, read_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (book.key, pages.start, pages.end, struck, db_time(at)),
            ).lastrowid
            assert reading_id is not None
            self.conn.execute(
                "INSERT INTO bookmarks (book, place, status, started_at, read_at,"
                " finished) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (book) DO UPDATE"
                " SET place = excluded.place, status = excluded.status,"
                " started_at = excluded.started_at, read_at = excluded.read_at,"
                " finished = excluded.finished",
                (book.key, pages.end, status, db_time(started), db_time(at), finished),
            )
            if kept is not None:
                self.conn.execute(
                    "INSERT INTO notebook (book, line, copied_at, reading)"
                    " VALUES (?, ?, ?, ?)",
                    (book.key, kept, db_time(at), reading_id),
                )
        standing = self.standing(book)
        assert standing is not None
        return Reading(reading_id, standing, kept)


def in_pages(line: str | None, pages: str) -> str | None:
    """`line`, trimmed of spaces, if it is from `pages` (but for spaces and line
    breaks, and the kind of quotation marks) and at most MOST_LINE_CHARS long; or,
    failing that, trimmed of quotation marks round it too (as it may be, copied
    out); or None."""
    if not line:
        return None
    kept = one_line(line)
    for candidate in (kept, kept.strip("".join(['"', "'", *QUOTES])).strip()):
        if (
            candidate
            and len(candidate) <= MOST_LINE_CHARS
            and _plain(candidate) in _plain(pages)
        ):
            return candidate
    return None


def _plain(words: str) -> str:
    """`words` as compared: plain quotation marks, and one space between words."""
    return one_line(fold_quotes(words))


def _pages_end(whole: str, start: int, language: str) -> int:
    """Where the pages that begin at `start` in `whole` end: after whole paragraphs
    (each ending in a blank line) of PAGE_WORDS words, or PAGE_CHARS characters in
    Japanese, without going past twice that; or, when the first paragraph alone
    would, at the end of a sentence in it past that much."""
    most = PAGE_CHARS if language == "ja" else PAGE_WORDS
    size, at = 0, start
    while at < len(whole) and size < most:
        blank = whole.find("\n\n", at)
        end = len(whole) if blank < 0 else blank + 2
        length = _size(whole[at:end], language)
        if size + length > 2 * most:
            if size:
                break
            return _cut(whole, at, end, most, language)
        size, at = size + length, end
    return at


def _size(paragraph: str, language: str) -> int:
    """How long `paragraph` is: in words, or in characters (but spaces) in
    Japanese."""
    if language == "ja":
        return sum(not char.isspace() for char in paragraph)
    return len(paragraph.split())


def _cut(whole: str, start: int, end: int, most: int, language: str) -> int:
    """Where to end the pages in the long paragraph from `start` to `end`: at the
    end of the first sentence past `most` words (or characters, in Japanese), or
    the paragraph's end if none ends."""
    if language == "ja":
        stop = whole.find(JAPANESE_STOP, start + most, end)
        return end if stop < 0 else stop + 1
    for number, word in enumerate(re.finditer(r"\S+", whole[start:end]), start=1):
        if number >= most and SENTENCE_END.search(word.group()):
            return start + word.end()
    return end


# What the queries read: how it stands with each book.
BOOKMARKS = "SELECT book, place, status, started_at, read_at, finished FROM bookmarks"


def _standing(row: sqlite3.Row) -> Standing:
    return Standing(
        book=row["book"],
        place=row["place"],
        status=row["status"],
        started_at=parse_db_time(row["started_at"]),
        read_at=parse_db_time(row["read_at"]),
        finished=row["finished"],
    )
