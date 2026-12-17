"""The tables and diary hearth keeps, opened once for a run and shared by the loop,
the mind and what it knows."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from hearth.config import DataPaths
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.making.works import Works
from hearth.reading.books import Book, Shelf
from hearth.remembering.diary import Diary
from hearth.remembering.lookups import Lookups
from hearth.remembering.nights import Nights
from hearth.resident.beliefs import Beliefs
from hearth.resident.character import Character
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.identity import Identity
from hearth.resident.interests import Interests
from hearth.resident.knowhow import KnowHow
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.resident.threads import Threads
from hearth.resident.views import Views
from hearth.town.chores import Chores
from hearth.town.clock import TownClock
from hearth.town.finds import Find, Finds
from hearth.town.gifts import Offerings
from hearth.town.mending import Mending
from hearth.town.world import Town
from hearth.translations import Translations


@dataclass(frozen=True, slots=True, kw_only=True)
class Records:
    """Each table, if it is kept: without one, what it is for is off."""

    growth: Growth | None = None
    beliefs: Beliefs | None = None
    practice: Practice | None = None
    character: Character | None = None
    nights: Nights | None = None
    finds: Finds | None = None
    mending: Mending | None = None
    offerings: Offerings | None = None
    threads: Threads | None = None
    interests: Interests | None = None
    letters: Letters | None = None
    people: People | None = None
    board: Board | None = None
    crafts: Crafts | None = None
    settled: Settled | None = None
    views: Views | None = None
    chores: Chores | None = None
    know_how: KnowHow | None = None
    lookups: Lookups | None = None
    works: Works | None = None
    shelf: Shelf | None = None
    diary: Diary | None = None
    translations: Translations | None = None

    @classmethod
    def open(
        cls,
        conn: sqlite3.Connection,
        paths: DataPaths,
        town: Town,
        resident: Identity,
        clock: TownClock,
        finds: Sequence[Find],
        books: Sequence[Book],
    ) -> Self:
        """Every table, with the listed finds and the den's books."""
        # Its name and the owner's, in every language: no one may take them as their
        # own, and they never count toward the fixation ceilings.
        names = resident.names_taken()
        diary = Diary(paths.diary, real_time=clock.real_of)
        crafts = Crafts(conn, town, real_time=clock.real_of)
        return cls(
            growth=Growth(conn),
            beliefs=Beliefs(conn),
            practice=Practice(conn),
            character=Character(conn, resident),
            nights=Nights(conn),
            finds=Finds(conn, finds),
            mending=Mending(conn),
            offerings=Offerings(conn),
            threads=Threads(conn, names=names),
            interests=Interests(conn, names=names),
            letters=Letters(conn),
            people=People(conn, taken=names),
            board=Board(conn),
            crafts=crafts,
            settled=Settled(conn, names=names),
            views=Views(conn),
            chores=Chores(conn, town),
            know_how=KnowHow(conn, names=names),
            lookups=Lookups(conn),
            works=Works(conn),
            shelf=Shelf(conn, books, paths.books),
            diary=diary,
            translations=Translations(conn, diary=diary, crafts=crafts),
        )
