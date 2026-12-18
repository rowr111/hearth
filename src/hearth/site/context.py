"""What every page needs (PageContext), who it is for (Viewer), and what it loads at
start (PageAssets). Pages read the database read-only, so watching never affects the
resident: showing a memory does not count as recalling it.
"""

import hashlib
import secrets
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

from hearth.config import PROJECT_ROOT, FriendLimits
from hearth.languages import ENGLISH, LANGUAGES
from hearth.mail.people import KEEPER, SOMEONE
from hearth.reading.books import Book, BookWords, load_book_words
from hearth.remembering.diary import Diary
from hearth.resident.identity import Identity, IdentityError, Names
from hearth.site.art import find_look, load_art
from hearth.site.townmap import load_map
from hearth.site.townwords import TownWords, load_town_words, town_wording_files
from hearth.site.words import Words, load_words, wording_files
from hearth.situation import ABLE_TO_ALL, Able
from hearth.town.clock import Clock
from hearth.town.finds import FINDS_FILE, Find, load_finds
from hearth.town.world import Town

WEB_DIR = PROJECT_ROOT / "web"


@dataclass(frozen=True, slots=True)
class PageAssets:
    """What the pages load once, at start; `version` is page_version's fingerprint."""

    stylesheet: bytes = b""
    art: bytes = b"{}"
    town_map: bytes = b"{}"
    wording: Mapping[str, Words] = field(default_factory=dict)
    town_wording: Mapping[str, TownWords] = field(default_factory=dict)
    book_wording: Mapping[str, Mapping[str, BookWords]] = field(default_factory=dict)
    version: str = ""

    @classmethod
    def load(
        cls,
        town: Town,
        resident: Identity,
        look: Path | None = None,
        books: tuple[Book, ...] = (),
        finds: Sequence[Find] | None = None,
    ) -> Self:
        """The assets, checked as they load; `look` and `finds` default to hearth's own.
        Raises IdentityError for a name in a language the pages lack."""
        others = sorted(set(LANGUAGES) - {ENGLISH})
        strange = sorted(set(resident.names) - set(others))
        if strange:
            raise IdentityError(
                f"The identity names {resident.name} in {strange}, but the pages "
                f"only come in English and {others}: use [names.<language>] for those."
            )
        wording = load_words()
        if finds is None:
            finds = load_finds(FINDS_FILE, town)
        town_wording = load_town_words(town, finds)
        stylesheet = (WEB_DIR / "style.css").read_bytes()
        art = load_art(look or find_look(resident.look, resident.species))
        art_json = art.to_json()
        town_map = load_map(art, town).to_json()
        return cls(
            stylesheet=stylesheet,
            art=art_json,
            town_map=town_map,
            wording=wording,
            town_wording=town_wording,
            book_wording=load_book_words(books) if books else {},
            version=page_version(
                stylesheet,
                art_json,
                town_map,
                *wording_files(),
                *town_wording_files(),
            ),
        )


@dataclass(frozen=True, slots=True)
class Viewer:
    """Who a page is for: `person` is KEEPER, a friend's id, or None (the public view),
    and `door` whether at the front door."""

    person: str | None = KEEPER
    door: bool = False

    @classmethod
    def at_front_door(cls, person: str) -> Self:
        """The viewer the front door names `person` (SOMEONE is anyone)."""
        return cls(None if person == SOMEONE else person, door=True)

    @property
    def owner(self) -> bool:
        return self.person == KEEPER

    @property
    def friend(self) -> str | None:
        """The friend's id, if a friend is looking."""
        return None if self.owner else self.person


@dataclass(frozen=True, slots=True)
class PageContext:
    """Everything the pages need. Each request gets a copy in its `language`, whose
    `words`, `town_words` and `names` it has."""

    database: Path
    town: Town
    resident: Identity
    clock: Clock
    assets: PageAssets = field(default_factory=PageAssets)
    # What the pages' forms are sent with.
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    diary: Diary | None = None
    # The den's bookshelf, and the folder its books are in.
    books: tuple[Book, ...] = ()
    books_folder: Path | None = None
    paintings_folder: Path | None = None
    # The day's spending allowance, if known.
    allowance: float | None = None
    able: Able = ABLE_TO_ALL
    language: str = ENGLISH
    viewer: Viewer = Viewer()
    friends: FriendLimits = field(default_factory=FriendLimits)
    # Whether the town has real weather, and its place's name, by language.
    weather: bool = False
    weather_places: Mapping[str, str] = field(default_factory=dict)
    # Whether the resident can look things up.
    searching: bool = False
    # A read-only connection for the pages, kept open by whoever made this.
    reader: sqlite3.Connection | None = None

    @property
    def words(self) -> Words:
        return self.assets.wording[self.language]

    @property
    def town_words(self) -> TownWords:
        return self.assets.town_wording[self.language]

    @property
    def book_words(self) -> Mapping[str, BookWords]:
        return self.assets.book_wording.get(self.language, {})

    @property
    def names(self) -> Names:
        return self.resident.names_in(self.language)

    @property
    def weather_place(self) -> str | None:
        """The weather's place in the page's language or else English, if named."""
        return self.weather_places.get(self.language) or self.weather_places.get(
            ENGLISH
        )


def load_page_context(
    database: Path,
    town: Town,
    resident: Identity,
    clock: Clock,
    *,
    look: Path | None = None,
    books: tuple[Book, ...] = (),
    finds: Sequence[Find] | None = None,
) -> PageContext:
    """The owner's page context; the run adds its own facts with replace()."""
    assets = PageAssets.load(town, resident, look, books, finds)
    return PageContext(database, town, resident, clock, assets, books=books)


def page_version(*parts: bytes) -> str:
    """A short fingerprint of what an open page holds on to; when it changes, the page
    loads itself again."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()[:12]


@contextmanager
def read_only(context: PageContext) -> Iterator[sqlite3.Connection]:
    """The database read-only, through `reader` or else a connection of its own."""
    if context.reader is not None:
        yield context.reader
        return
    with closing(open_read_only(context.database)) as conn:
        yield conn


def open_read_only(database: Path) -> sqlite3.Connection:
    """A new read-only connection to `database`."""
    conn = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn
