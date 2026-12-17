"""What every page needs (PageContext). The pages are views of the resident's world,
served only to this machine, and read the database read-only (see read_only), so
watching never affects the resident: showing a memory does not count as recalling
it. The same pages make the public view (see PageContext.visitor).
"""

import hashlib
import secrets
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from hearth.config import PROJECT_ROOT, FriendLimits
from hearth.languages import ENGLISH, LANGUAGES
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
class PageContext:
    """Everything the pages need. `allowance` is the day's spending allowance, if
    known; `art` and `town_map` the town's art and map as JSON; `version` a
    fingerprint of what an open page holds on to (see page_version); `token` what
    the pages' forms are sent with. Each request gets a copy in its `language`;
    `wording` and `town_wording` are the pages' and the town's words in every
    language, and `words`, `town_words` and `names` those in the page's.

    `visitor` makes the pages the public view: without what is the owner's alone,
    and with the owner named, not "you"; `door` the owner's view at the front door,
    which makes invites; `friend` the view of a friend logged in there. `friends` is
    how many notes and gifts a friend may leave in a day. `weather` says whether the
    town has real weather, and `weather_places` what its place is called, by
    language; `searching` whether the resident can look things up on the web.
    `books` is the den's bookshelf, fetched to `books_folder` and named in
    `book_wording`; `paintings_folder` holds the paintings' pictures. `able` is what
    the resident can do right now, as its run knows (all of it, without). `reader`
    is a read-only connection kept open by whoever made this, which the pages read
    through instead of opening their own."""

    database: Path
    town: Town
    resident: Identity
    clock: Clock
    stylesheet: bytes
    token: str
    diary: Diary | None = None
    books: tuple[Book, ...] = ()
    books_folder: Path | None = None
    book_wording: Mapping[str, Mapping[str, BookWords]] = field(default_factory=dict)
    paintings_folder: Path | None = None
    allowance: float | None = None
    able: Able | None = None
    art: bytes = b"{}"
    town_map: bytes = b"{}"
    version: str = ""
    language: str = ENGLISH
    wording: Mapping[str, Words] = field(default_factory=dict)
    town_wording: Mapping[str, TownWords] = field(default_factory=dict)
    visitor: bool = False
    door: bool = False
    friend: str | None = None
    friends: FriendLimits = field(default_factory=FriendLimits)
    weather: bool = False
    weather_places: Mapping[str, str] = field(default_factory=dict)
    searching: bool = False
    reader: sqlite3.Connection | None = None

    @property
    def words(self) -> Words:
        return self.wording[self.language]

    @property
    def town_words(self) -> TownWords:
        return self.town_wording[self.language]

    @property
    def book_words(self) -> Mapping[str, BookWords]:
        return self.book_wording.get(self.language, {})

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
    diary: Diary | None = None,
    allowance: float | None = None,
    look: Path | None = None,
    books: tuple[Book, ...] = (),
    finds: Sequence[Find] | None = None,
    books_folder: Path | None = None,
    paintings_folder: Path | None = None,
    able: Able | None = None,
    friends: FriendLimits | None = None,
    weather: bool = False,
    weather_places: Mapping[str, str] | None = None,
    searching: bool = False,
) -> PageContext:
    """Everything the pages need, their art, map and wording checked as they load,
    with a new token for the forms. Without them, `look` is the one hearth comes with
    and `finds` the listed ones. Raises IdentityError if the identity names the
    resident in a language the pages lack."""
    others = sorted(set(LANGUAGES) - {ENGLISH})
    strange = sorted(set(resident.names) - set(others))
    if strange:
        raise IdentityError(
            f"The identity names {resident.name} in {strange}, but the pages only "
            f"come in English and {others}: use [names.<language>] for those."
        )
    wording = load_words()
    if finds is None:
        finds = load_finds(FINDS_FILE, town)
    town_wording = load_town_words(town, finds)
    stylesheet = (WEB_DIR / "style.css").read_bytes()
    art = load_art(look or find_look(resident.look, resident.species))
    art_json = art.to_json()
    town_map = load_map(art, town).to_json()
    return PageContext(
        database=database,
        town=town,
        resident=resident,
        clock=clock,
        stylesheet=stylesheet,
        token=secrets.token_urlsafe(32),
        diary=diary,
        books=books,
        books_folder=books_folder,
        book_wording=load_book_words(books) if books else {},
        paintings_folder=paintings_folder,
        allowance=allowance,
        able=able,
        art=art_json,
        town_map=town_map,
        version=page_version(
            stylesheet,
            art_json,
            town_map,
            *wording_files(),
            *town_wording_files(),
        ),
        wording=wording,
        town_wording=town_wording,
        friends=friends or FriendLimits(),
        weather=weather,
        weather_places=weather_places or {},
        searching=searching,
    )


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
