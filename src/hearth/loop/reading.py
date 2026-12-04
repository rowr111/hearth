"""What the resident reads: its old diary entries and its own works, reread; the books
on the den's bookshelf (see reading.books and thinking.reading); and what it looks up
at the old terminal (see remembering.lookups and thinking.looking)."""

import logging
from datetime import date, datetime

from hearth.loop.life import Life
from hearth.making.works import IN_CABINET, Folder, Kept, WorkError, Works
from hearth.reading.books import FINISHED, PUT_DOWN, Book, Shelf
from hearth.remembering.diary import Diary
from hearth.remembering.lookups import Lookups, Topic, sites, what_was_looked_up
from hearth.situation import to_look_up
from hearth.storage import transaction
from hearth.thinking.looking import Looker, LookupContext
from hearth.thinking.reading import ChoiceContext, OnShelf, Reader, SittingContext
from hearth.thinking.tidying import (
    Filing,
    Renaming,
    ScriptedTidier,
    Tidier,
    TidyContext,
    TidyPiece,
)
from hearth.town.clock import reflection_day, when_text
from hearth.words import excerpt, join

# How strong the memory of rereading an old entry starts.
REREAD_MEMORY_STRENGTH = 0.5
# How strong the memory of a sitting with a book starts.
READ_MEMORY_STRENGTH = 0.5
# How strong the memory of tidying the gallery's cabinet starts.
TIDY_MEMORY_STRENGTH = 0.4

# How strong the memory of what it found out at the old terminal starts.
LOOKUP_MEMORY_STRENGTH = 0.6

log = logging.getLogger(__name__)


class Reading:
    def __init__(
        self,
        life: Life,
        diary: Diary | None = None,
        works: Works | None = None,
        shelf: Shelf | None = None,
        reader: Reader | None = None,
        looker: Looker | None = None,
        lookups: Lookups | None = None,
        tidier: Tidier | None = None,
    ) -> None:
        """`diary` holds the entries it rereads, and `works` what it made. `shelf` is
        the den's bookshelf, and `reader` reads from it; without both, or with no
        books fetched onto the shelf, it is not offered a book to read. `looker`
        looks things up on the web at the old terminal, and `lookups` keeps what it
        looked up there: without `lookups` there is nothing to look up, and without
        a looker it is not offered. `tidier` tidies the gallery's cabinet as it
        looks over its work; without one, it tidies nothing, and the oldest go to
        the archive past the cabinet's room."""
        self.life = life
        self.diary = diary
        self.works = works
        self.shelf = shelf
        self.reader = reader
        self.looker = looker
        self.lookups = lookups
        self.tidier = tidier if tidier is not None else ScriptedTidier()
        # Whether the diary has an entry from an earlier day (once true, always).
        self._older_diary = False

    def older_diary(self, today: date) -> bool:
        """Whether the diary has an entry from a day before `today`, to reread."""
        # Once there is an entry from an earlier day there always is, so the diary's
        # folder need not be looked through again.
        if not self._older_diary and self.diary is not None:
            self._older_diary = self.diary.has_entries_before(today)
        return self._older_diary

    def has_works(self) -> bool:
        """Whether it has made anything to reread."""
        return self.works is not None and bool(self.works.latest(1))

    def room_to_read(self, now: datetime) -> bool:
        """Whether it may read a book now (see reading.books)."""
        return (
            self.shelf is not None
            and self.reader is not None
            and self.shelf.room_to_read(now)
        )

    def to_look_up(self) -> Topic | None:
        """What it could look up at the old terminal now (see to_look_up); nothing
        without a looker, so the terminal is not offered, nor noticed."""
        if self.looker is None:
            return None
        return to_look_up(
            self.lookups,
            self.life.threads,
            self.life.interests,
            self.life.clock.now(),
        )

    def reread_diary(self, at: datetime, place: str) -> None:
        """Reread an older entry: note what it said, and bring back that day."""
        if self.diary is None:
            return
        interests = self.life.interests
        into = (
            [i.name for i in interests.active(reflection_day(at))] if interests else []
        )
        entry = self.diary.pick_to_reread(reflection_day(at), self.life.rng, into)
        if entry is None:
            self.life.memory.add_feed(at, "noticed", "found nothing older in the diary")
            return
        text = (
            f"reread the diary entry written {when_text(entry.at, at)}: "
            f'"{excerpt(entry.text)}"'
        )
        with transaction(self.life.conn):
            self.life.memory.note(at, "noticed", text, place, REREAD_MEMORY_STRENGTH)
            brought_back = self.life.memory.strengthen_day(reflection_day(entry.at), at)
        log.info(
            "Reread an old entry; %d memories from that day came back.", brought_back
        )

    def look_over_work(self, at: datetime, place: str) -> None:
        """Look over its work at the gallery: reread something of its own (see
        reread_work), then tidy the cabinet (see tidy_cabinet)."""
        self.reread_work(at, place)
        self.tidy_cabinet(at, place)

    def tidy_cabinet(self, at: datetime, place: str) -> None:
        """Tidy the gallery's cabinet, if there is something to tidy: pieces not
        filed yet, or more than it has room for (IN_CABINET). The tidier's moves
        are made as far as the limits allow (see making.works), renaming first, so
        a piece may be filed under a folder's new name; then, if the cabinet is
        still over, the oldest are taken out, and every folder left empty is let
        go. What it did goes in the feed, and is remembered, in a line."""
        if self.works is None:
            return
        works = self.works
        cabinet = works.in_cabinet()
        if len(cabinet) <= IN_CABINET and all(k.folder is not None for k in cabinet):
            return
        before = works.folders()
        names = {folder.id: folder for folder in before}
        context = TidyContext(
            now=at,
            folders=tuple(
                (f.name, names[f.inside].name if f.inside is not None else None)
                for f in before
            ),
            pieces=tuple(_piece(kept, names) for kept in cabinet),
            room=IN_CABINET,
        )
        tidy = self.tidier.tidy(context)
        renamed = filed = 0
        taken_out: list[Kept] = []
        with transaction(self.life.conn):
            if tidy is not None:
                for renaming in tidy.renamed:
                    renamed += self._rename(renaming)
                for filing in tidy.filed:
                    filed += self._file(cabinet[filing.piece - 1], filing, at)
                for number in tidy.taken_out:
                    works.take_out(cabinet[number - 1])
                    taken_out.append(cabinet[number - 1])
            oldest = works.archive_oldest(IN_CABINET)
            works.drop_empty_folders()
            made = [f.name for f in works.folders() if f.id not in names]
            text = _tidied(filed, made, renamed, len(taken_out) + len(oldest))
            if text is not None:
                self.life.memory.note(at, "did", text, place, TIDY_MEMORY_STRENGTH)
        log.info(
            "Tidied the cabinet: %d filed, %d folders made, %d renamed, %d taken "
            "out, %d oldest taken out.",
            filed,
            len(made),
            renamed,
            len(taken_out),
            len(oldest),
        )

    def _rename(self, renaming: Renaming) -> bool:
        """Rename the folder `renaming` names, if there is one by that name where it
        says and the new name is free beside it: whether it was."""
        assert self.works is not None
        folder = self.works.folder_named(renaming.folder, renaming.inside)
        if folder is None:
            log.info("No folder %r to rename.", renaming.folder)
            return False
        try:
            self.works.rename_folder(folder, renaming.to)
        except WorkError as error:
            log.info("A folder was not renamed: %s", error)
            return False
        return True

    def _file(self, kept: Kept, filing: Filing, at: datetime) -> bool:
        """File `kept` as `filing` says, if the limits allow it: whether it was
        moved (filed where it was already is no move)."""
        assert self.works is not None
        try:
            folder = self.works.file(kept, filing.folder, filing.inside, at)
        except WorkError as error:
            log.info('"%s" was not filed: %s', kept.title, error)
            return False
        return folder.id != kept.folder

    def reread_work(self, at: datetime, place: str) -> None:
        """Reread something of its own, at random, as the gallery's cabinet keeps
        it: note what it was and what it said, and bring back the day it was
        written."""
        if self.works is None:
            return
        work = self.works.one_older(self.life.rng, skip=0)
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
        with transaction(self.life.conn):
            self.life.memory.note(at, "noticed", text, place, REREAD_MEMORY_STRENGTH)
            brought_back = self.life.memory.strengthen_day(
                reflection_day(work.made_at), at
            )
        log.info(
            "Reread a piece of its own; %d memories from that day came back.",
            brought_back,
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

    def look_up(self, at: datetime, place: str) -> None:
        """Look one thing up at the old terminal. What it found goes in the feed,
        with the sites it read it on, and becomes a memory, linked to the question
        it was about, if it was one. When it thinks better of it, as not suiting an
        all-ages town, only that goes in the feed, without the topic, and nothing is
        remembered. The sitting is kept either way, so it counts toward the day's
        (see lookups)."""
        if self.lookups is None:
            return
        memory, threads = self.life.memory, self.life.threads
        topic = self.lookups.next_topic(at, threads, self.life.interests)
        if topic is None:
            return
        context = LookupContext(topic, self.lookups.found_before(topic))
        found = self.looker.look_up(context) if self.looker is not None else None
        done = what_was_looked_up(topic)
        # The sitting, and what it makes of it, go in together.
        with transaction(self.life.conn):
            if found is None:
                self.lookups.record(at, topic, "hummed")
                memory.add_feed(
                    at,
                    "did",
                    "sat at the old terminal, but it only hummed and showed nothing",
                )
                return
            if found.declined:
                self.lookups.record(
                    at, topic, "declined", searches=found.searches, pages=found.pages
                )
                memory.add_feed(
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
            memory.add_feed(
                at,
                "noticed",
                f'{done}: "{found.text}"' + (f" ({join(on)})" if on else ""),
            )
            memory_id = memory.remember(
                at,
                place,
                f'{done} at the old terminal: "{found.text}"',
                LOOKUP_MEMORY_STRENGTH,
            )
            if topic.thread_id is not None and threads is not None:
                threads.link(topic.thread_id, [memory_id])
        log.info("%s.", done.capitalize())


def _piece(kept: Kept, folders: dict[int, Folder]) -> TidyPiece:
    """`kept` as the resident is told of it as it tidies: by its title and form, how
    many parts it has, where it is filed, by its folders' names, and how it
    begins."""
    folder = folders.get(kept.folder) if kept.folder is not None else None
    outer = (
        folders.get(folder.inside)
        if folder is not None and folder.inside is not None
        else None
    )
    first = kept.parts[0]
    return TidyPiece(
        title=kept.title,
        form=kept.serial.form if kept.serial is not None else first.form,
        parts=len(kept.parts),
        folder=folder.name if folder is not None else None,
        inside=outer.name if outer is not None else None,
        start=excerpt(first.body, max_words=12),
    )


def _tidied(filed: int, made: list[str], renamed: int, taken_out: int) -> str | None:
    """What it did, tidying the cabinet, in a line for the feed and its memory; None
    if it did nothing."""
    done = []
    if filed:
        done.append(f"filed {_count(filed, 'a piece', 'pieces')} in its folders")
    if made:
        named = join(f'"{name}"' for name in made)
        done.append(
            f"made {'a new folder' if len(made) == 1 else 'new folders'} called {named}"
        )
    if renamed:
        done.append(f"renamed {_count(renamed, 'a folder', 'folders')}")
    if taken_out:
        done.append(f"took {_count(taken_out, 'a piece', 'pieces')} out to the archive")
    return f"tidied the writing cabinet: {join(done)}" if done else None


def _count(count: int, one: str, many: str) -> str:
    """`one` for a single thing ("a piece"), or how many of `many` ("3 pieces")."""
    return one if count == 1 else f"{count} {many}"
