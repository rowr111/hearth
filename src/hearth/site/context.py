"""What every page needs (PageContext), who it is made for (Viewer), and what it
loads at start (PageAssets). The pages read the database read-only (see
read_only), so watching never affects the resident: showing a memory does not
count as recalling it.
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
from hearth.situation import Able
from hearth.town.clock import Clock
from hearth.town.finds import FINDS_FILE, Find, load_finds
from hearth.town.world import Town

WEB_DIR = PROJECT_ROOT / "web"


@dataclass(frozen=True, slots=True)
class PageAssets:
    """What the pages load once, at start: the stylesheet, the town's art and map as
    JSON, the pages', the town's and the books' words in every language, and
    `version`, a fingerprint of what an open page holds on to (see page_version)."""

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
        """The assets for `town` and `resident`, checked as they load; without them,
        `look` is the one hearth comes with and `finds` the listed ones. Raises
        IdentityError if the identity names the resident in a language the pages
        lack."""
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
    """Who a page is made for: `person`, the owner (KEEPER), a friend logged in at
    the front door (their id), or None for anyone, who sees the public view; and
    whether they are at the front door (`door`)."""

    person: str | None = KEEPER
    door: bool = False

    @classmethod
    def at_front_door(cls, person: str) -> Self:
        """The one the front door names `person`: KEEPER, a friend's id, or
        SOMEONE, anyone it does not name."""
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
    """Everything the pages need. Each request gets a copy in its `language`; `words`,
    `town_words` and `names` are those of its language. `token` is what the pages'
    forms are sent with.

    `viewer` is who it is made for (see Viewer), and `friends` what a friend may
    leave in a day. `allowance` is the day's spending allowance, if known; `weather`
    whether the town has real weather, and `weather_places` its place's name by
    language; `searching` whether the resident can look things up. `books` is the
    den's bookshelf, in `books_folder`; `paintings_folder` holds the paintings.
    `able` is what the resident can do now (all of it, without). `reader` is a
    read-only connection kept open by whoever made this, for the pages to read
    through."""

    database: Path
    town: Town
    resident: Identity
    clock: Clock
    assets: PageAssets = field(default_factory=PageAssets)
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    diary: Diary | None = None
    books: tuple[Book, ...] = ()
    books_folder: Path | None = None
    paintings_folder: Path | None = None
    allowance: float | None = None
    able: Able | None = None
    language: str = ENGLISH
    viewer: Viewer = Viewer()
    friends: FriendLimits = field(default_factory=FriendLimits)
    weather: bool = False
    weather_places: Mapping[str, str] = field(default_factory=dict)
    searching: bool = False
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
        """What the place the weather is from is called in the page's language, or
        else in English, if the owner has named it at all."""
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
    """The owner's page context, its assets loaded (see PageAssets.load) and `books`
    on its shelf; the run sets its own facts with replace()."""
    assets = PageAssets.load(town, resident, look, books, finds)
    return PageContext(database, town, resident, clock, assets, books=books)


def page_version(*parts: bytes) -> str:
    """A short fingerprint of what an open page holds on to once it has loaded (the
    stylesheet, the town's art and map, the wording, and the app's build). It
    changes only when one of them does, and tells the page to load itself again."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()[:12]


@contextmanager
def read_only(context: PageContext) -> Iterator[sqlite3.Connection]:
    """The database read-only, as every page reads it: through the context's
    `reader` if it has one, or else opened for this alone and closed once done."""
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
