"""The local pages: views of the resident's world, served only to this machine.

Every page reads the database read-only, so watching never affects the resident:
showing a memory here does not count as recalling it. Every value is escaped. No page
made here needs JavaScript but the Town page, the home page, which draws the town in
pixels from its art and map (see art and townmap) with a small script of its own
(town.js), with its panels around it (see panels). Details, Who it is, Its days and
Memories are the app's (see web), made from data (see api). Here is what the pages
share: everything they need (PageContext), the frame of the pages made here (see
in_layout), and the pieces the Town page's panels show.

The same pages make the public view, what anyone watching sees (see
PageContext.visitor): without what is the owner's alone, and with the owner named.
"""

import hashlib
import html
import secrets
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from string import Template

from hearth.config import PROJECT_ROOT
from hearth.mail.letters import Letters
from hearth.remembering.diary import Diary, Entry
from hearth.remembering.thoughts import Thought
from hearth.resident.identity import Identity, IdentityError, Names
from hearth.resident.needs import Needs
from hearth.site.art import find_look, load_art
from hearth.site.language import ENGLISH, LANGUAGES, picker
from hearth.site.townmap import load_map
from hearth.site.townwords import TownWords, load_town_words, town_wording_files
from hearth.site.translated import Translated
from hearth.site.when import (
    real_when,
    town_time,
)
from hearth.site.words import Words, load_words, wording_files
from hearth.storage import load_state_value, parse_db_time
from hearth.town.clock import (
    Clock,
    real_clock,
    reflection_day,
)
from hearth.town.finds import FINDS_FILE, Found, load_finds
from hearth.town.weather import Weather, still_counts, weather_from_json
from hearth.town.world import Town

WEB_DIR = PROJECT_ROOT / "web"

FEED_LIMIT = 40

# Each need as a gauge, named for what fills it: a full gauge means the need is well
# met. Mood has a gauge of its own. In this order; their names are in the wording
# files ([gauges]).
GAUGES = ("rest", "curiosity", "company", "expression", "quiet", "novelty")
# Browsers color a gauge red below GAUGE_LOW and green from GAUGE_HIGH up.
GAUGE_LOW = 0.3
GAUGE_HIGH = 0.7


@dataclass(frozen=True, slots=True)
class PageContext:
    """Everything the pages need. `allowance` is the day's spending allowance, if
    known, to show beside what has been spent. `script` is the Town page's script,
    `panels_script` the one that keeps its panels up to date, `sounds_script` the one
    that makes its sounds, `art` the town's art
    as JSON (see art), `town_map` its map as JSON (see townmap), and `version` a
    fingerprint of them all, with the stylesheet and the Town page's templates (see
    page_version). `language` is the one a page is shown in (see language): the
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
    script: bytes = b""
    panels_script: bytes = b""
    sounds_script: bytes = b""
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
    and the version is a fingerprint of what an open Town page holds on to (see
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
    names = ["layout", "note", "letters", "friends", "town"]
    templates = {
        name: Template((WEB_DIR / f"{name}.html").read_text(encoding="utf-8"))
        for name in names
    }
    stylesheet = (WEB_DIR / "style.css").read_bytes()
    script = (WEB_DIR / "town.js").read_bytes()
    panels_script = (WEB_DIR / "panels.js").read_bytes()
    sounds_script = (WEB_DIR / "sounds.js").read_bytes()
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
        script=script,
        panels_script=panels_script,
        sounds_script=sounds_script,
        art=art_json,
        town_map=town_map,
        version=page_version(
            stylesheet,
            script,
            panels_script,
            sounds_script,
            templates["layout"].template.encode("utf-8"),
            templates["town"].template.encode("utf-8"),
            art_json,
            town_map,
            *wording_files(),
            *town_wording_files(),
        ),
        wording=wording,
        town_wording=town_wording,
    )


def page_version(*parts: bytes) -> str:
    """A short fingerprint of what an open Town page holds on to once it has loaded
    (its stylesheet, scripts, templates, art and map). It changes only when one of
    them does, and tells the page to load itself again."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()[:12]


def render_town_page(context: PageContext, panels: Mapping[str, str]) -> str:
    """The Town page, the home page: a canvas its script draws the town on, framed,
    with its `panels` around it (see panels), as they are when the page is first
    served; its other script keeps them up to date. It never reloads itself, so the
    drawing is never interrupted. Its speaker, in the header's corner, turns its
    sounds on and off (see sounds.js). The words its scripts show (the button that
    shows inside or out, the speaker's titles) go on the page with them, in its
    language."""
    words, names = context.words, context.names
    # The town by its name, when the identity file gives it one.
    canvas = (
        words.say("town.canvas_town", name=names.name, town=names.town)
        if names.town
        else words.say("town.canvas", name=names.name)
    )
    content = context.templates["town"].substitute(
        canvas=esc(canvas),
        inside=esc(words.say("town.inside")),
        outside=esc(words.say("town.outside")),
        show_town=esc(words.say("town.show_town")),
        show_inside=esc(words.say("town.show_inside")),
        top=panels["top"],
        needs=panels["needs"],
        right=panels["right"],
        under=panels["under"],
    )
    return in_layout(context, "/", content, refresh=None, corner=_speaker(words))


# The Town page's speaker, off at first: the muted speaker emoji, written as its code
# point so the page's source stays plain ASCII (sounds.js turns it on and off).
def _speaker(words: Words) -> str:
    """The speaker, with its titles for on, off and waiting to be heard, for
    sounds.js to show."""
    label, on, off, waiting = (
        esc(words.say(f"speaker.{key}")) for key in ("label", "on", "off", "waiting")
    )
    return (
        '<button type="button" class="sound-toggle" id="sound-toggle" '
        f'aria-label="{label}" aria-pressed="false" title="{off}" data-on="{on}" '
        f'data-off="{off}" data-waiting="{waiting}">&#x1F507;</button>'
    )


def in_layout(
    context: PageContext,
    path: str,
    content: str,
    refresh: int | None,
    corner: str = "",
) -> str:
    """A page's content in the shared frame, with the menu showing which page it is,
    and how many friends' notes are held for the owner, if any. `refresh` is how
    often it reloads itself, in seconds, or None for never (the note page and the
    Friends page, so nothing interrupts typing, and the Town page, which keeps
    itself up to date with its script). `corner` is what goes at the header's top
    right (the Town page's speaker), as HTML, after the language picker, which every
    page has. The page says which language it is in, and is worded in it."""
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
        corner=picker(context.language, path, words.say("picker.label")) + corner,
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


# --- Shared with the app's data -------------------------------------------------------
# What both the Town page's panels (see panels) and the app's data (see api) are made
# with: the weather, finds and their names, a thought's choice in words, and the feed.


def known_weather(conn: sqlite3.Connection, now: datetime) -> Weather | None:
    """The weather the resident last heard, if it still counts at `now` (real
    time): what it is told on the Details page, and what the Town page shows and
    draws."""
    return still_counts(weather_from_json(load_state_value(conn, "weather")), now)


def found_words(context: PageContext, found: Found, said: Translated) -> str:
    """Something it found, by its name, and where it found it, if that place is
    still in the town ("a marble, found in the garden"), in the town's words in
    the page's language (see find_name)."""
    name, where = find_name(context, found, said), context.town_words.where(found.place)
    return context.words.say("found.at", name=name, where=where) if where else name


def find_name(context: PageContext, found: Found, said: Translated) -> str:
    """A find's name in the page's language: a listed one's in the town's words,
    and one the model made up as the translations have it."""
    return (
        said.text(found.name) if found.made_up else context.town_words.find(found.name)
    )


def made_by_words(words: Words, thought: Thought) -> str | None:
    """Which of the minds that follow rules made a thought, as its label says
    ("autopilot"), or None for one a model made."""
    if thought.by_model:
        return None
    return words.say(f"thoughts.made_by.{thought.made_by}")


def chose_words(context: PageContext, said: Translated, thought: Thought) -> str:
    """What a thought chose to do, in a sentence: "Chose to a, b, then c."."""
    # The town's own moves in its words; one it named itself (practicing a craft)
    # as the translations have it.
    moves = [said.text(context.town_words.move(move)) for move in thought.moves]
    return context.words.say("thoughts.chose", moves=_listed(context.words, moves))


def _listed(words: Words, moves: Sequence[str]) -> str:
    """The moves it chose, listed in the page's language: "a, b, then c"."""
    if len(moves) <= 1:
        return "".join(moves)
    between = words.say("thoughts.separator")
    return between.join(moves[:-1]) + words.say("thoughts.then") + moves[-1]


def feed_rows(
    conn: sqlite3.Connection, limit: int = FEED_LIMIT, skip: str | None = None
) -> list[sqlite3.Row]:
    """The newest `limit` lines of its feed, newest first, each with its id, town
    time, kind and text, but for the newest line that reads `skip`, as for
    feed_items."""
    rows = conn.execute(
        "SELECT id, at, kind, text FROM feed ORDER BY id DESC LIMIT ?", (limit + 1,)
    ).fetchall()
    if skip is not None:
        same = next((n for n, row in enumerate(rows) if row["text"] == skip), None)
        if same is not None:
            rows = rows[:same] + rows[same + 1 :]
    return rows[:limit]


# --- The Town page's panels, as HTML --------------------------------------------------
# What the Town page's panels show (see panels), made into HTML here.


def weather_line(words: Words, weather: Weather | None, daylight: bool) -> str:
    """The weather in a few words, kept at the top of the page while it is known:
    the sky (sunny, for clear in daylight), how warm, and the wind if there is
    one, as the weather itself tells them."""
    if weather is None:
        return ""
    sky = "sunny" if weather.kind == "clear" and daylight else weather.kind
    parts = [
        words.say(f"weather.sky.{sky}"),
        words.say("weather.degrees", degrees=round(weather.temperature)),
    ]
    if weather.windiness is not None:
        parts.append(words.say(f"weather.wind.{weather.windiness}"))
    brief = words.say("weather.separator").join(parts)
    # Open-Meteo's data is CC BY 4.0, so it is credited wherever it is shown.
    source = '<a href="https://open-meteo.com/">Open-Meteo</a>'
    credit = words.html("weather.credit", source=source)
    return f'<p class="weather">{esc(brief)} <span class="status">{credit}</span></p>'


def need_gauges(words: Words, needs: Needs) -> str:
    """How well each need is met, and the mood, as gauges."""
    gauges = [(words.say(f"gauges.{need}"), 1 - needs.levels[need]) for need in GAUGES]
    gauges.append((words.say("gauges.mood"), needs.mood))
    return "\n".join(
        f'<label class="gauge">{esc(label)} '
        f'<meter min="0" max="1" low="{GAUGE_LOW}" high="{GAUGE_HIGH}" optimum="1" '
        f'value="{value:.2f}">{round(value * 100)}%</meter></label>'
        for label, value in gauges
    )


def thought_item(thought: Thought, context: PageContext, said: Translated) -> str:
    """A thought: when and where, what it considered in a paragraph of its own under
    them, then what it chose and why, in the page's language as far as the
    translations go (`said`). Those autopilot or the scripted mind made are quieter,
    and labeled."""
    words = context.words
    at = town_time(words, thought.at, context.clock)
    place = context.town_words.where(thought.place)
    where = f' <span class="status">{esc(place)}</span>' if place else ""
    made_by, aside = "", ""
    label = made_by_words(words, thought)
    if label is not None:
        made_by = f' <span class="kind">{esc(label)}</span>'
        aside = ' class="aside"'
    chose = chose_words(context, said, thought)
    return (
        f"<li{aside}>{at}{made_by}{where}"
        f'<p class="considered">{said.block(thought.consider)}</p>'
        f'<p class="chose">{esc(chose)} {said.block(thought.because)}</p></li>'
    )


def feed_items(
    context: PageContext,
    conn: sqlite3.Connection,
    limit: int = FEED_LIMIT,
    skip: str | None = None,
) -> list[str]:
    """The newest `limit` lines of its feed, newest first, each a list item with its
    town time and kind, and what happened in a paragraph of its own under them;
    but for the newest line that reads `skip`, if there is one among them (the Town
    page leaves out what it is doing now, said under the town)."""
    words, said = context.words, Translated(conn, context.language)
    items = []
    for row in feed_rows(conn, limit, skip):
        at = town_time(words, parse_db_time(row["at"]), context.clock)
        kind = esc(row["kind"])
        shown = esc(words.say(f"details.kinds.{row['kind']}"))
        items.append(
            f'<li>{at} <span class="kind kind-{kind}">{shown}</span>'
            f'<p class="what">{said.block(row["text"])}</p></li>'
        )
    return items


def diary_today(context: PageContext, now: datetime, said: Translated) -> str:
    """Today's diary entries, newest first, each with its time, in the page's
    language as far as the translations go (`said`), or nothing."""
    if context.diary is None:
        return ""
    entries = context.diary.entries_on(reflection_day(now))
    return "\n".join(
        f"<article>{town_time(context.words, entry.at, context.clock)}"
        f"{_written(context.words, entry)}"
        f'<p class="entry">{said.block(entry.text)}</p></article>'
        for entry in reversed(entries)
    )


def _written(words: Words, entry: Entry) -> str:
    """When an entry was really written, in local time, if the diary knows."""
    if entry.written is None:
        return ""
    when = real_when(words, entry.written)
    return f' <span class="status">{esc(words.say("days.written", when=when))}</span>'
