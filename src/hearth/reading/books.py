"""The den's bookshelf: the books in content/books.toml, read a few pages a sitting,
each with a bookmark and a notebook of loved lines. Kept here whatever the reader
says: how much a sitting reads, MOST_A_DAY a town day, notebook lines word for word.
"""

import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from hearth import storage
from hearth.config import CONTENT_DIR
from hearth.errors import HearthError
from hearth.languages import LANGUAGES
from hearth.literals import literal_values
from hearth.storage import columns, db_time, from_row, how_many, parse_db_time
from hearth.toml_files import Entry, entries, load_toml, repeated, same_keys
from hearth.town.clock import today_span
from hearth.words import QUOTES, fold_quotes, one_line

BOOKS_FILE = CONTENT_DIR / "books.toml"
# The books' words in Japanese (see load_book_words).
JAPANESE_BOOKS_FILE = CONTENT_DIR / "ja" / "books.toml"
type BookKind = Literal[
    "nature",
    "childrens",
    "poetry",
    "tales",
    "crafts",
    "adventure",
    "essays",
    "fiction",
]
BOOK_KINDS: tuple[BookKind, ...] = literal_values(BookKind)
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


class BooksError(HearthError):
    """The list of books cannot be read: why, in a sentence."""


@dataclass(frozen=True, slots=True)
class Book:
    """A book on the shelf, as content/books.toml lists it; `begins` and `ends` are the
    words its text begins at and ends with, for unmarked front or back matter."""

    key: str
    title: str
    author: str
    about: str
    kind: BookKind
    language: str
    source: str
    translator: str | None = None
    begins: str | None = None
    ends: str | None = None


@dataclass(frozen=True, slots=True)
class Standing:
    """How the resident stands with a book it opened; `place` is its bookmark, how far
    into the text, and the times are town time."""

    book: str
    place: int
    status: Status
    started_at: datetime
    read_at: datetime
    finished: int


@dataclass(frozen=True, slots=True)
class Pages:
    """The pages a sitting reads, `start` to `end` in the book's text."""

    book: Book
    start: int
    end: int
    text: str
    first: bool
    last: bool


@dataclass(frozen=True, slots=True)
class Reading:
    """A sitting kept, with the standing after it and the line copied, if any."""

    id: int
    standing: Standing
    line: str | None


@dataclass(frozen=True, slots=True)
class Copied:
    """A line in the resident's notebook, copied `at` (town time)."""

    book: Book
    line: str
    at: datetime


@dataclass(frozen=True, slots=True)
class CopiedFrom:
    """A book's notebook lines: `count` in all, and the `newest`, newest first."""

    book: Book
    count: int
    newest: tuple[Copied, ...]


@dataclass(frozen=True, slots=True)
class BookWords:
    """How a book is named in a language; `author` includes any translator."""

    title: str
    author: str
    about: str


def book_key(source: str) -> str:
    """A book's key from its source page ("henry-david-thoreau-walden", "aozora-43754",
    "gutenberg-1887"). Raises BooksError for a page of any other kind."""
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
    """The books listed in `path`; raises BooksError if the list cannot be read."""
    data = load_toml(path, BooksError, missing=f"No list of books at {path}.")
    return parse_books(data)


def parse_books(data: Mapping[str, Any]) -> tuple[Book, ...]:
    books = tuple(
        _parse_book(entry) for entry in entries(data, "books", BooksError, "book")
    )
    twice = repeated(book.key for book in books)
    if twice:
        raise BooksError(f"These books are listed more than once: {twice}.")
    return books


def load_book_words(
    books: Sequence[Book], path: Path = JAPANESE_BOOKS_FILE
) -> dict[str, dict[str, BookWords]]:
    """Each book's words, by language then key: English from the list (a translator
    after the author), Japanese from `path`, which must have every book's, no more."""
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
    for key, table in raw.items():
        where = f"{path.name}'s {key}"
        if not isinstance(table, Mapping):
            raise BooksError(f"In {where}: a book's words must be a table.")
        entry = Entry(table, where, BooksError)
        japanese[key] = BookWords(
            entry.text("title"), entry.text("author"), entry.text("about")
        )
    return {"en": english, "ja": japanese}


def _parse_book(entry: Entry) -> Book:
    kind = entry.choice("kind", BOOK_KINDS)
    language = entry.choice("language", LANGUAGES)
    source = entry.text("source")
    return Book(
        key=book_key(source),
        title=entry.text("title"),
        author=entry.text("author"),
        about=entry.text("about"),
        kind=kind,
        language=language,
        source=source,
        translator=entry.optional_text("translator"),
        begins=entry.optional_text("begins"),
        ends=entry.optional_text("ends"),
    )


class Shelf:
    """The den's bookshelf: the books listed, their texts fetched into `folder`, and the
    resident's bookmarks, sittings and notebook."""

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
        return from_row(Standing, row) if row is not None else None

    def how_far(self, book: Book) -> float | None:
        """How far into `book` it has read, from 0 to 1, if it has opened it and its
        text is on the shelf."""
        standing = self.standing(book)
        path = self.path(book)
        try:
            found = path.stat()
            size = _length(path, found.st_mtime_ns, found.st_size)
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
        """The books it has finished, the last read first, each with its standing."""
        rows = self.conn.execute(
            f"{BOOKMARKS} WHERE finished > 0 ORDER BY read_at DESC"
        )
        return [
            (self._by_key[row["book"]], from_row(Standing, row))
            for row in rows
            if row["book"] in self._by_key
        ]

    def notebook(self, most: int) -> list[CopiedFrom]:
        """Its notebook by book, for books still listed, last copied from first; each
        with its last `most` lines, newest first."""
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
        """Whether it had fewer than MOST_A_DAY sittings in the town day of `now`."""
        start, end = today_span(now)
        sittings = how_many(
            self.conn,
            "readings",
            "read_at >= ? AND read_at < ?",
            (db_time(start), db_time(end)),
        )
        return sittings < MOST_A_DAY

    def room_to_read(self, now: datetime) -> bool:
        """Whether there are books on the shelf and it may read more today."""
        return any(self.path(book).is_file() for book in self.books) and (
            self.room_today(now)
        )

    def next_pages(self, book: Book) -> Pages | None:
        """The next pages of `book` from its bookmark (the start if finished), or None
        if its text is missing or empty."""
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
        """Keep a sitting with `pages` and move the bookmark on; `line` goes in the
        notebook only if it is from these pages."""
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
            [(reading_id,)] = self.conn.execute(
                "INSERT INTO readings (book, start, end, struck, read_at)"
                " VALUES (?, ?, ?, ?, ?) RETURNING id",
                (book.key, pages.start, pages.end, struck, db_time(at)),
            ).fetchall()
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
    """`line`, trimmed, if it is in `pages` (spacing and quote marks aside) and at most
    MOST_LINE_CHARS, perhaps once its outer quote marks are off; or None."""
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


@cache
def _length(path: Path, changed: int, size: int) -> int:
    """The text's length in characters, cached by its `changed` time and `size`."""
    return len(path.read_text(encoding="utf-8"))


def _plain(words: str) -> str:
    """`words` as compared: plain quotation marks, and one space between words."""
    return one_line(fold_quotes(words))


def _pages_end(whole: str, start: int, language: str) -> int:
    """Where the pages from `start` end: after whole paragraphs of PAGE_WORDS words
    (PAGE_CHARS characters in Japanese), at most twice that; a first paragraph longer
    than that is cut at a sentence's end."""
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
    """`paragraph`'s length in words, or in characters but spaces in Japanese."""
    if language == "ja":
        return sum(not char.isspace() for char in paragraph)
    return len(paragraph.split())


def _cut(whole: str, start: int, end: int, most: int, language: str) -> int:
    """Where to cut a long paragraph: after the first sentence past `most` words (or
    characters, in Japanese), or at its end."""
    if language == "ja":
        stop = whole.find(JAPANESE_STOP, start + most, end)
        return end if stop < 0 else stop + 1
    for number, word in enumerate(re.finditer(r"\S+", whole[start:end]), start=1):
        if number >= most and SENTENCE_END.search(word.group()):
            return start + word.end()
    return end


# What the queries read: how it stands with each book.
BOOKMARKS = f"SELECT {columns(Standing)} FROM bookmarks"
