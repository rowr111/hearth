"""Reading the books on the den's bookshelf (see reading.books and
thinking.reading)."""

import logging
from datetime import datetime

from hearth.loop.life import Life
from hearth.reading.books import FINISHED, PUT_DOWN, Book, Shelf
from hearth.storage import transaction
from hearth.thinking.reading import ChoiceContext, OnShelf, Reader, SittingContext

# How strong the memory of a sitting with a book starts.
READ_MEMORY_STRENGTH = 0.5

log = logging.getLogger(__name__)


class Bookshelf:
    def __init__(
        self,
        life: Life,
        shelf: Shelf | None = None,
        reader: Reader | None = None,
    ) -> None:
        """`shelf` is the den's bookshelf, and `reader` reads from it; without both,
        or with no books fetched onto the shelf, it is not offered a book to
        read."""
        self.life = life
        self.shelf = shelf
        self.reader = reader

    def room_to_read(self, now: datetime) -> bool:
        """Whether it may read a book now (see reading.books)."""
        return (
            self.shelf is not None
            and self.reader is not None
            and self.shelf.room_to_read(now)
        )

    def read_book(self, at: datetime, place: str) -> None:
        """Read a few pages at the den's bookshelf: of the book it has open, or of
        one it chooses from the shelf (see reading.books and thinking.reading).
        What struck it goes into its feed and memories, with the line it copied
        into its notebook, if one moved it; and whether it put the book down or
        finished it, so the night's look back can make something of it."""
        if self.shelf is None or self.reader is None:
            return
        memory = self.life.memory
        shelf = self.shelf
        book: Book | None = shelf.open_book()
        if book is None:
            choice = ChoiceContext(
                now=at,
                feelings=self.life.needs.describe(),
                interests=self.life.described_interests(at),
                shelf=self._on_shelf(),
            )
            book = self.reader.choose_book(choice)
            if book is None:
                memory.add_feed(
                    at, "did", "looked along the bookshelf, but nothing appealed"
                )
                return
        pages = shelf.next_pages(book)
        if pages is None:
            return
        sitting = self.reader.read(
            SittingContext(
                now=at,
                feelings=self.life.needs.describe(),
                interests=self.life.described_interests(at),
                pages=pages,
                last_time=shelf.last_struck(book),
            )
        )
        if sitting is None:
            memory.add_feed(
                at, "did", f'sat with "{book.title}" but could not settle to it'
            )
            return
        with transaction(self.life.conn):
            reading = shelf.read(pages, at, sitting.struck, sitting.line, sitting.go_on)
            began = "began" if pages.first else "read on in"
            text = f'{began} "{book.title}" by {book.author}: {sitting.struck}'
            memory.note(at, "noticed", text, place, READ_MEMORY_STRENGTH)
            if reading.line is not None:
                memory.add_feed(
                    at,
                    "did",
                    f'copied a line from "{book.title}" into its notebook: '
                    f'"{reading.line}"',
                )
            if reading.standing.status == FINISHED:
                memory.note(
                    at,
                    "did",
                    f'finished "{book.title}" by {book.author}',
                    place,
                    READ_MEMORY_STRENGTH,
                )
            elif reading.standing.status == PUT_DOWN:
                memory.add_feed(at, "did", f'put "{book.title}" down')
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
