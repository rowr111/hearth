"""The local pages: views of the resident's world, served only to this machine.

Every page reads the database read-only, so watching never affects the resident:
showing a memory here does not count as recalling it. Every value is escaped. The
Town page, the home page, and Details, Who it is, Its days and Memories are the
app's (see web), made from data (see api); the town is drawn from its art and map
(see art and townmap). Here is what every page needs (PageContext), and the frame
of the pages still made here, the note page, Letters and the Friends page (see
in_layout), none of which needs JavaScript.

The same pages make the public view, what anyone watching sees (see
PageContext.visitor): without what is the owner's alone, and with the owner named.
"""

import hashlib
import html
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from string import Template

from hearth.config import PROJECT_ROOT
from hearth.mail.letters import Letters
from hearth.remembering.diary import Diary
from hearth.resident.identity import Identity, IdentityError, Names
from hearth.site.art import find_look, load_art
from hearth.site.language import ENGLISH, LANGUAGES, picker
from hearth.site.townmap import load_map
from hearth.site.townwords import TownWords, load_town_words, town_wording_files
from hearth.site.when import (
    real_when,
)
from hearth.site.words import Words, load_words, wording_files
from hearth.town.clock import (
    Clock,
    real_clock,
)
from hearth.town.finds import FINDS_FILE, load_finds
from hearth.town.world import Town

WEB_DIR = PROJECT_ROOT / "web"


@dataclass(frozen=True, slots=True)
class PageContext:
    """Everything the pages need. `allowance` is the day's spending allowance, if
    known, to show beside what has been spent. `art` is the town's art as JSON (see
    art), `town_map` its map as JSON (see townmap), and `version` a fingerprint of
    them, with the stylesheet, the pages' frame and their wording (see page_version;
    the server folds the app's build into it). `language` is the one a page is shown in (see language): the
    server keeps one context, and each request gets a copy in its own language.
    `wording` is the pages' own wording in every language (see words), and `words`
    and `names` the wording, and how the resident and the owner are named, in the
    page's; `town_wording` and `town_words` the same for the town's own words, its
    places, activities and finds (see townwords). `visitor` makes the pages the
    public view, what anyone watching sees: without what is the owner's alone (the
    note page and the Friends page, what the resident is told, what the day costs,
    how strong a memory is), and with the owner named, not "you"."""

    database: Path
    town: Town
    resident: Identity
    clock: Clock
    templates: Mapping[str, Template]
    stylesheet: bytes
    token: str
    diary: Diary | None = None
    allowance: float | None = None
    art: bytes = b"{}"
    town_map: bytes = b"{}"
    version: str = ""
    language: str = ENGLISH
    wording: Mapping[str, Words] = field(default_factory=dict)
    town_wording: Mapping[str, TownWords] = field(default_factory=dict)
    visitor: bool = False

    @property
    def words(self) -> Words:
        return self.wording[self.language]

    @property
    def town_words(self) -> TownWords:
        return self.town_wording[self.language]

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
) -> PageContext:
    """Everything the pages need, the town's art and map and the pages' wording
    among them, checked as they load. The note form's secret token is new each run,
    and the version is a fingerprint of what an open page holds on to (see
    page_version). `look` is the file of the resident's look (see find_look); by
    default, the one hearth comes with for it. Raises IdentityError if the identity
    names the resident in a language the pages do not have."""
    others = sorted(set(LANGUAGES) - {ENGLISH})
    strange = sorted(set(resident.names) - set(others))
    if strange:
        raise IdentityError(
            f"The identity names {resident.name} in {strange}, but the pages only "
            f"come in English and {others}: use [names.<language>] for those."
        )
    wording = load_words()
    town_wording = load_town_words(town, load_finds(FINDS_FILE, town))
    names = ["layout", "note", "letters", "friends"]
    templates = {
        name: Template((WEB_DIR / f"{name}.html").read_text(encoding="utf-8"))
        for name in names
    }
    stylesheet = (WEB_DIR / "style.css").read_bytes()
    art = load_art(look or find_look(resident.look, resident.species))
    art_json = art.to_json()
    town_map = load_map(art, town).to_json()
    return PageContext(
        database=database,
        town=town,
        resident=resident,
        clock=clock,
        templates=templates,
        stylesheet=stylesheet,
        token=secrets.token_urlsafe(32),
        diary=diary,
        allowance=allowance,
        art=art_json,
        town_map=town_map,
        version=page_version(
            stylesheet,
            templates["layout"].template.encode("utf-8"),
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
    stylesheet, the frame, the town's art and map, the wording, and the app's
    build). It changes only when one of them does, and tells the page to load
    itself again."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()[:12]


def in_layout(
    context: PageContext, path: str, content: str, refresh: int | None
) -> str:
    """A page's content in the shared frame, with the menu showing which page it is,
    and how many friends' notes are held for the owner, if any. `refresh` is how
    often it reloads itself, in seconds, or None for never (the note page and the
    Friends page, so nothing interrupts typing). The language picker, which every
    page has, goes at the header's top right. The page says which language it is
    in, and is worded in it."""
    words, names = context.words, context.names
    held = held_count(context)
    # When the page was made, in real time, not the town's.
    updated = real_when(words, real_clock(context.clock).now(), seconds=True)
    reload_tag = ""
    if refresh is None:
        footer = words.say("layout.updated", time=updated)
    else:
        reload_tag = f'<meta http-equiv="refresh" content="{refresh}">'
        footer = words.say("layout.updated_reloading", count=refresh, time=updated)
    return context.templates["layout"].substitute(
        lang=context.language,
        name=esc(names.name),
        subtitle=esc(subtitle(context)),
        title=esc(words.say("layout.title", name=names.name)),
        reload_tag=reload_tag,
        menu=_menu(words, names.name, path, held, context.visitor),
        corner=picker(context.language, path, words.say("picker.label")),
        content=content,
        footer=esc(footer),
    )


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


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def _menu(
    words: Words, name: str, current: str, held: int = 0, visitor: bool = False
) -> str:
    """The menu of pages, the one at `current` marked: the owner's, whose Friends
    page says how many notes are `held` for them, if any; or a `visitor`'s, who
    reads the letters on the Letters page, and has neither the note page nor the
    Friends page."""
    return "\n".join(
        f'<a href="{path}" aria-current="page">{esc(label)}</a>'
        if path == current
        else f'<a href="{path}">{esc(label)}</a>'
        for path, label in menu_links(words, name, held, visitor)
    )


def menu_links(
    words: Words, name: str, held: int = 0, visitor: bool = False
) -> list[tuple[str, str]]:
    """The menu's pages, each by its path and its label, as for _menu."""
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
