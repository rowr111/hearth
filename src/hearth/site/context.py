"""What every page needs (PageContext): the local pages are views of the resident's
world, served only to this machine.

Every page reads the database read-only, so watching never affects the resident:
showing a memory here does not count as recalling it. Every page is the app's (see
web), made from data (see api); the town is drawn from its art and map (see art and
townmap). Here is what every page needs, with what more than one part of hearth
makes it with: the menu, who the resident is in a line, the count of notes held for
the owner, the version of what an open page holds on to, and the database opened
read-only.

The same pages make the public view, what anyone watching sees (see
PageContext.visitor): without what is the owner's alone, and with the owner named.
"""

import hashlib
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hearth.config import PROJECT_ROOT
from hearth.mail.letters import Letters
from hearth.reading.books import Book, BookWords, load_book_words
from hearth.remembering.diary import Diary
from hearth.resident.identity import Identity, IdentityError, Names
from hearth.site.art import find_look, load_art
from hearth.site.language import ENGLISH, LANGUAGES
from hearth.site.townmap import load_map
from hearth.site.townwords import TownWords, load_town_words, town_wording_files
from hearth.site.words import Words, load_words, wording_files
from hearth.town.clock import Clock
from hearth.town.finds import FINDS_FILE, load_finds
from hearth.town.world import Town

WEB_DIR = PROJECT_ROOT / "web"


@dataclass(frozen=True, slots=True)
class PageContext:
    """Everything the pages need. `allowance` is the day's spending allowance, if
    known, to show beside what has been spent. `art` is the town's art as JSON (see
    art), `town_map` its map as JSON (see townmap), and `version` a fingerprint of
    them, with the stylesheet and the pages' wording (see page_version; the server
    folds the app's build into it). `token` is what the pages' forms are sent with
    (see web). `language` is the one a page is shown in (see language): the server
    keeps one context, and each request gets a copy in its own language.
    `wording` is the pages' own wording in every language (see words), and `words`
    and `names` the wording, and how the resident and the owner are named, in the
    page's; `town_wording` and `town_words` the same for the town's own words, its
    places, activities and finds (see townwords). `visitor` makes the pages the
    public view, what anyone watching sees: without what is the owner's alone (the
    note page and the Friends page, what the resident is told, what the day costs,
    how strong a memory is), and with the owner named, not "you". `door` makes them
    the owner's view at the front door (see frontdoor.sending), with what only the
    front door can do: invites, whose links it makes. `friend`, the id of a friend
    logged in at the front door, makes the public view theirs: with the form to
    write on Letters, their own notes not yet shown to everyone, and a way to
    answer what is on the noticeboard. `books` are the books on the den's
    bookshelf, and `books_folder` where their texts are fetched to (see
    reading.books); `book_wording` how each is named in every language, and
    `book_words` in the page's. `paintings_folder` is where the pictures of its
    paintings are kept (see making.works), served as they are."""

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
    art: bytes = b"{}"
    town_map: bytes = b"{}"
    version: str = ""
    language: str = ENGLISH
    wording: Mapping[str, Words] = field(default_factory=dict)
    town_wording: Mapping[str, TownWords] = field(default_factory=dict)
    visitor: bool = False
    door: bool = False
    friend: str | None = None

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


def load_page_context(
    database: Path,
    town: Town,
    resident: Identity,
    clock: Clock,
    diary: Diary | None = None,
    allowance: float | None = None,
    look: Path | None = None,
    books: tuple[Book, ...] = (),
    books_folder: Path | None = None,
    paintings_folder: Path | None = None,
) -> PageContext:
    """Everything the pages need, the town's art and map and the pages' wording
    among them, checked as they load. The forms' secret token is new each run, and
    the version is a fingerprint of what an open page holds on to (see
    page_version). `look` is the file of the resident's look (see find_look); by
    default, the one hearth comes with for it. `books` and `books_folder` are the
    den's bookshelf, and `paintings_folder` where its paintings' pictures are kept
    (see PageContext). Raises IdentityError if the identity names the resident in a
    language the pages do not have."""
    others = sorted(set(LANGUAGES) - {ENGLISH})
    strange = sorted(set(resident.names) - set(others))
    if strange:
        raise IdentityError(
            f"The identity names {resident.name} in {strange}, but the pages only "
            f"come in English and {others}: use [names.<language>] for those."
        )
    wording = load_words()
    town_wording = load_town_words(town, load_finds(FINDS_FILE, town))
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


def held_count(context: PageContext) -> int:
    """How many friends' notes are held for the owner, for the menu to say: none,
    in the public view."""
    if context.visitor:
        return 0
    conn = connect_read_only(context.database)
    try:
        return len(Letters(conn).held())
    finally:
        conn.close()


def subtitle(context: PageContext) -> str:
    """What the resident is, and where it lives, under its name in the header."""
    words, names = context.words, context.names
    if names.town:
        return words.say("layout.subtitle_town", species=names.species, town=names.town)
    return words.say("layout.subtitle", species=names.species)


def connect_read_only(database: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def menu_links(
    words: Words, name: str, held: int = 0, visitor: bool = False
) -> list[tuple[str, str]]:
    """The menu's pages, each by its path and its label: the owner's, whose Friends
    page says how many notes are `held` for them, if any; or a `visitor`'s, who
    reads the letters on the Letters page, and has neither the note page nor the
    Friends page."""
    links = [
        ("/", words.say("menu.town")),
        ("/self", words.say("menu.self", name=name)),
        ("/days", words.say("menu.days", name=name)),
        ("/memories", words.say("menu.memories")),
        ("/details", words.say("menu.details")),
    ]
    if visitor:
        links.append(("/letters", words.say("menu.letters")))
    else:
        friends = (
            words.say("menu.friends_held", count=held)
            if held
            else words.say("menu.friends")
        )
        links += [("/note", words.say("menu.note")), ("/friends", friends)]
    return links
