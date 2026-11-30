"""The local pages: views of the resident's world, served only to this machine.

Every page reads the database read-only, so watching never affects the resident:
showing a memory here does not count as recalling it. Every value is escaped. No page
needs JavaScript but the Town page, which draws the town with a small script of its
own (town.js); the others each reload themselves, the page about right now every few
seconds and the rest now and then. Once the app is built (see web), Details is the
app's instead, which keeps itself up to date in place from the same, sent as data
(see api); the page made here is shown while it is not.

- Town, the home page: the town, drawn in pixels from its art and map (see art and
  townmap), with its panels around it (see panels).
- Details: what it is told; its latest thoughts, as a running stream, and what it
  is holding; the feed. (How well its needs are met, and the weather, are on the
  Town page.)
- Who it is: what is on its mind; its character sheet, the owner's lines beside its
  own; how its lines and beliefs have changed; what it has decided; what it has said
  about itself; what it thinks, and used to think; what it is into; its practice,
  with its latest note on each craft and any ask to learn a new one; what today has
  cost.
- Its days: last night's look back, the days before in brief, today's diary and
  today's thoughts (behind a link, since there can be a few hundred), what it found
  and kept, the threads it closed, and the noticeboard.
- Memories: what it keeps for good, and what it remembers most just now, each with
  how strong it is in a word ("vivid"), and for the owner as a number too.

The same pages make the public view, what anyone watching sees (see
PageContext.visitor): without what is the owner's alone, and with the owner named.
"""

import hashlib
import html
import secrets
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from string import Template

from hearth.config import PROJECT_ROOT
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.remembering.diary import Diary, Entry
from hearth.remembering.lookups import Lookups, what_to_look_up
from hearth.remembering.memory import Memory, StoredMemory, feeling
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.character import (
    UNSUPPORTED_FOR,
    Character,
    OwnLine,
    how_it_ended,
)
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.identity import CharacterLine, Identity, IdentityError, Names
from hearth.resident.interests import HOBBY_WITHIN, Interest, Interests
from hearth.resident.knowhow import KnowHow, Tip
from hearth.resident.needs import Needs
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.resident.threads import Thread, Threads
from hearth.resident.views import FormerView, View, Views
from hearth.site.art import find_look, load_art
from hearth.site.language import ENGLISH, LANGUAGES, picker
from hearth.site.townmap import load_map
from hearth.site.townwords import TownWords, load_town_words, town_wording_files
from hearth.site.translated import Translated
from hearth.site.when import (
    day_in_sentence,
    day_label,
    real_when,
    town_time,
)
from hearth.site.words import Words, load_words, wording_files
from hearth.situation import (
    conditions_now,
    had_enough,
    place_notices,
    stale_on,
    to_look_up,
)
from hearth.state import load_state
from hearth.storage import load_state_value, parse_db_time
from hearth.thinking.budget import Budget
from hearth.town.chores import Chores
from hearth.town.clock import (
    Clock,
    day_number,
    day_of,
    real_clock,
    reflection_day,
    reflection_span,
)
from hearth.town.finds import FINDS_FILE, Finds, Found, load_finds
from hearth.town.weather import Weather, still_counts, weather_from_json
from hearth.town.world import Town, World
from hearth.translations import TOLD

WEB_DIR = PROJECT_ROOT / "web"

FEED_LIMIT = 40
THOUGHTS_SHOWN = 10
KEPT_SHOWN = 20
RECENT_SHOWN = 10
CHANGES_SHOWN = 30
CLOSED_SHOWN = 10
FINDS_SHOWN = 20
NIGHTS_SHOWN = 7
FORMER_SHOWN = 10
FORMER_VIEWS_SHOWN = 5

# Each need as a gauge, named for what fills it: a full gauge means the need is well
# met. Mood has a gauge of its own. In this order; their names are in the wording
# files ([gauges]).
GAUGES = ("rest", "curiosity", "company", "expression", "quiet", "novelty")
# Browsers color a gauge red below GAUGE_LOW and green from GAUGE_HIGH up.
GAUGE_LOW = 0.3
GAUGE_HIGH = 0.7
# How strong a memory is, in a word: vivid from VIVID, clear from CLEAR, faint below.
VIVID = 0.7
CLEAR = 0.4


@dataclass(frozen=True, slots=True)
class Page:
    """A page: where it is served, its template, and how often it reloads itself
    (in seconds)."""

    path: str
    template: str
    refresh: int


PAGES = {
    page.path: page
    for page in (
        Page("/details", "now", 2),
        Page("/self", "self", 30),
        Page("/days", "days", 30),
        Page("/memories", "memories", 30),
    )
}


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
    names = [
        "layout",
        "note",
        "letters",
        "friends",
        "town",
        *(page.template for page in PAGES.values()),
    ]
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


def render_page(
    context: PageContext, path: str = "/details", open_thoughts: bool = False
) -> str:
    """The page served at `path`, one of PAGES. `open_thoughts` opens the whole day's
    thoughts on the Its days page: the address says so, so they stay open as the page
    reloads itself."""
    page = PAGES[path]
    now = context.clock.now()
    conn = connect_read_only(context.database)
    try:
        if page.template == "days":
            content = _days(context, conn, now, open_thoughts)
        else:
            content = _CONTENT[page.template](context, conn, now)
    finally:
        conn.close()
    return in_layout(context, page.path, content, page.refresh)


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


def _list(items: list[str], empty: str) -> str:
    return "\n".join(items) if items else f"<li>{esc(empty)}</li>"


def _day(words: Words, at: datetime) -> str:
    """The town's day a moment fell on, within a sentence: "since day 3 of year
    1"."""
    return day_in_sentence(words, day_number(at))


def _day_label(words: Words, at: datetime) -> str:
    """The town's day a moment fell on, as a label: "Year 1, Day 3"."""
    return day_label(words, day_number(at))


def _headings(
    words: Words, section: str, keys: Sequence[str], **values: object
) -> dict[str, str]:
    """A page's fixed headings and lines, escaped, for its template's places named
    "h_" and the key: each the wording at "<section>.<key>", filled from
    `values`."""
    return {f"h_{key}": esc(words.say(f"{section}.{key}", **values)) for key in keys}


# --- Now --------------------------------------------------------------------------


def _now(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    """The Details page: what the resident is told (the owner's alone, since it
    would help anyone writing a note to steer it), its thinking, and the feed."""
    words = context.words
    return context.templates["now"].substitute(
        _headings(words, "details", ("thinking", "feed")),
        told="" if context.visitor else _told(context, conn, now),
        thoughts=thought_stream(context, conn),
        holding=holding_line(context, conn),
        feed=_list(feed_items(context, conn), words.say("details.nothing")),
    )


def _told(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    """What the resident is told, word for word, as its own section."""
    words, name = context.words, context.names.name
    told = what_it_is_told(context, conn, now)
    said = Translated(conn, context.language)
    shown, feelings, told_at = esc(told.observation), told.feelings, ""
    if told.at is not None:
        # In another language, what it was told at its latest turn, translated
        # line by line: what it is told live is only ever English.
        lines = told.observation.splitlines()
        shown = "\n".join(said.block(line) if line.strip() else "" for line in lines)
        feelings = said.text(told.feelings) if told.feelings else ""
        when = town_time(words, told.at, context.clock)
        told_at = f'<p class="status">{words.html("details.told_at", when=when)}</p>'
    heading = esc(words.say("details.told", name=name))
    return (
        '<section class="now">\n'
        f"    <h2>{heading}</h2>\n"
        f"    {told_at}\n"
        f'    <pre class="observation">{shown}</pre>\n'
        f'    <p class="feelings">{esc(feelings)}</p>\n'
        "  </section>"
    )


@dataclass(frozen=True, slots=True)
class Told:
    """What the resident is told, as written: what it observes and how it feels.
    `at` is the town moment it was told it, when that matters: in another language
    than English, a page shows what it was told at its latest turn, translated line
    by line, since what it is told live is only ever English; in English, or before
    its first turn, it is what it is told now."""

    observation: str
    feelings: str
    at: datetime | None = None


def what_it_is_told(
    context: PageContext, conn: sqlite3.Connection, now: datetime
) -> Told:
    """What the resident is told (see Told), in the page's language."""
    words, name = context.words, context.names.name
    world_state, needs = load_state(conn, context.town)
    weather = known_weather(conn, real_clock(context.clock).now())
    waking = words.say("panels.waking", name=name)
    if world_state is None or needs is None:
        observation, feelings = waking, ""
    else:
        # Built as the loop builds its own, so what it is told here is what it is
        # told there.
        today = reflection_day(now)
        older_diary = context.diary is not None and context.diary.has_entries_before(
            today
        )
        topic = to_look_up(Lookups(conn), Threads(conn), Interests(conn), now)
        world = World(
            context.town,
            context.clock,
            world_state,
            conditions_source=lambda: conditions_now(
                older_diary,
                Letters(conn),
                Board(conn),
                Finds(conn, ()),
                weather,
                something_to_look_up=topic is not None,
            ),
            extras_source=Crafts(conn, context.town).activities_at,
            weather_source=lambda: weather,
            chores_source=lambda: Chores(conn, context.town).states(now),
            stale_source=lambda: stale_on(today, Growth(conn), context.town),
            enough_source=lambda: had_enough(needs.recent),
            notices_source=lambda place: place_notices(
                context.town,
                place,
                Letters(conn),
                Board(conn),
                now,
                what_to_look_up(topic) if topic is not None else None,
            ),
        )
        observation = world.observe().render()
        feelings = needs.describe()
    told = None if context.language == ENGLISH else load_state_value(conn, TOLD)
    if told is None:
        return Told(observation, feelings)
    return Told(told["observation"], told["feelings"], parse_db_time(told["at"]))


def known_weather(conn: sqlite3.Connection, now: datetime) -> Weather | None:
    """The weather the resident last heard, if it still counts at `now` (real
    time): what it is told on the Details page, and what the Town page shows and
    draws."""
    return still_counts(weather_from_json(load_state_value(conn, "weather")), now)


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


def thought_stream(
    context: PageContext, conn: sqlite3.Connection, after_latest: bool = False
) -> str:
    """Its latest thoughts, newest first, as a running stream. `after_latest`
    leaves out the very latest, for where that one is shown on its own."""
    skip = 1 if after_latest else 0
    latest = Thoughts(conn).latest(THOUGHTS_SHOWN + skip)[skip:]
    said = Translated(conn, context.language)
    items = [thought_item(thought, context, said) for thought in latest]
    nothing = context.words.say("thoughts.nothing")
    return f'<ol class="thoughts">\n{_list(items, nothing)}\n</ol>'


def holding_line(context: PageContext, conn: sqlite3.Connection) -> str:
    """What it is holding, if anything, and where it found it."""
    holding = holding_words(context, conn)
    if holding is None:
        return ""
    return f'<p class="holding">{esc(holding)}</p>'


def holding_words(context: PageContext, conn: sqlite3.Connection) -> str | None:
    """What it is holding, and where it found it, in a sentence; or None if it is
    holding nothing."""
    held = Finds(conn, ()).held()
    if held is None:
        return None
    what = found_words(context, held, Translated(conn, context.language))
    return context.words.say("found.holding", what=what)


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


# --- Who it is --------------------------------------------------------------------


def _self(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    words, name = context.words, context.names.name
    said = Translated(conn, context.language)
    day = reflection_day(now)
    people = People(conn).known(context.names.keeper)
    character = Character(conn, context.resident)
    owner, own = context.resident.lines, character.own_lines()
    open_threads = Threads(conn).open_threads()
    interests = Interests(conn)
    active = interests.active(day)
    growth = Growth(conn)
    night = Nights(conn).latest()
    views = Views(conn)
    keeper = context.names.keeper
    tiles = [
        (
            _tile(words, "written_by", len(owner), name, keeper=keeper)
            if context.visitor
            else _tile(words, "written", len(owner), name)
        ),
        _tile(words, "added", len(own), name),
        _tile(words, "on_mind", len(open_threads), name),
        _tile(words, "into", len(active), name),
    ]
    notes = ""
    if night is not None and night.notes:
        notes = f"<h3>{esc(words.say('self.notes_for_tomorrow'))}</h3>\n<ul>\n"
        notes += "\n".join(f"<li>{said.block(note)}</li>" for note in night.notes)
        notes += "\n</ul>"
    former = interests.former(FORMER_SHOWN)
    used_to = ""
    if former:
        listed = words.say("self.used_to_separator").join(
            words.say(
                "self.used_to_item",
                name=said.text(f.name),
                day=_day(words, f.dropped_at),
            )
            for f in former
        )
        used_to = words.say("self.used_to_be_into", interests=listed)
        used_to = f'<p class="status">{esc(used_to)}</p>'
    beliefs = sorted(growth.beliefs(), key=lambda b: b.evidence, reverse=True)
    headings = (
        "on_mind",
        "sheet",
        "written_for",
        "added_by",
        "changed",
        "decided",
        "said",
        "thinks",
        "into",
        "practices",
    )
    still_wrote = (
        words.say("self.still_keeper_wrote", name=name, keeper=keeper)
        if context.visitor
        else words.say("self.still_you_wrote", name=name)
    )
    return context.templates["self"].substitute(
        _headings(words, "self", headings, name=name),
        tiles="\n".join(tiles),
        threads=_list(
            [
                f"<li>{esc(_thread(words, said, t, people))} "
                f'<span class="status">'
                f"{esc(words.say('self.threads.since', day=_day(words, t.opened_at)))}"
                "</span></li>"
                for t in open_threads
            ],
            words.say("self.nothing_open"),
        ),
        notes=notes,
        sheet_count=esc(
            words.say("self.sheet_count", written=len(owner), added=len(own), name=name)
        ),
        owner_lines=_list(
            [_owner_line(words, said, line) for line in owner],
            words.say("self.none_written"),
        ),
        own_lines=_list([_own_line(words, said, line) for line in own], still_wrote),
        changes=_list(
            _changes(words, said, character, growth), words.say("self.no_changes")
        ),
        beliefs=_list(
            [
                f"<li>{said.block(b.text)} "
                f'<span class="status">'
                f"{esc(words.say('self.borne_out', count=b.evidence))}</span></li>"
                for b in beliefs
            ],
            words.say("self.nothing_decided"),
        ),
        said=_list(
            [
                f"<li>{said.block(s.text)} "
                f'<span class="status">'
                + esc(
                    words.say(
                        "self.said_status",
                        about=said.text(s.about),
                        day=_day(words, s.said_at),
                    )
                )
                + "</span></li>"
                for s in Settled(conn).held()
            ],
            words.say("self.nothing_settled"),
        ),
        views=_list(
            [_view(words, said, view, day) for view in views.current()],
            words.say("self.no_views"),
        ),
        used_to_think=_used_to_think(words, said, views.former(FORMER_VIEWS_SHOWN)),
        interests=_list(
            [_interest(words, said, interests, i, day) for i in active],
            words.say("self.nothing_in_particular"),
        ),
        former=used_to,
        practice=_list(_practice(conn, context, now), words.say("self.no_practice")),
        asking=_asking(conn, context),
        # What the day costs is the owner's alone.
        spending="" if context.visitor else _spending_section(context, conn),
    )


def _spending_section(context: PageContext, conn: sqlite3.Connection) -> str:
    """What the real day has cost so far, and translating's share of it."""
    heading = esc(context.words.say("self.spending"))
    return (
        '<section class="spending">\n'
        f"    <h2>{heading}</h2>\n"
        f"    <p>{esc(_spending(context, conn))}</p>\n"
        f"    {_translating(context, conn)}\n"
        "  </section>"
    )


def _practice(
    conn: sqlite3.Connection, context: PageContext, now: datetime
) -> list[str]:
    """Each craft it has practiced, and each of its own not yet tried: how many goes,
    its level and whether it is rusty, since when it is its own or set aside, its
    latest note on it, and what it has worked out about it."""
    words, said = context.words, Translated(conn, context.language)
    crafts = Crafts(conn, context.town)
    own = {craft.name: craft for craft in crafts.own()}
    aside = {craft.name: craft for craft in crafts.set_aside()}
    standings = Practice(conn).standings()
    know_how = KnowHow(conn)
    items = []
    for craft in dict.fromkeys([*standings, *own, *aside]):
        standing = standings.get(craft)
        if standing is None:
            status = words.say("self.practice.not_tried")
        else:
            goes = words.say("self.practice.goes", count=standing.goes)
            level = words.say(f"self.practice.levels.{standing.level}")
            if standing.rusty(now):
                level = words.say("self.practice.rusty", level=level)
            status = words.say("self.practice.status", goes=goes, level=level)
        if craft in own:
            since = own[craft].answered_at or own[craft].asked_at
            status = words.say(
                "self.practice.own_since", status=status, day=_day(words, since)
            )
        elif craft in aside and aside[craft].set_aside_at is not None:
            status = words.say(
                "self.practice.set_aside_since",
                status=status,
                day=_day(words, aside[craft].set_aside_at),
            )
        latest = crafts.notes(craft, 1)
        note = f'<p class="entry">{said.block(latest[0].text)}</p>' if latest else ""
        items.append(
            f'<li>{said.block(craft)} <span class="status">{esc(status)}</span>{note}'
            f"{_tips(words, said, know_how.tips(craft))}</li>"
        )
    return items


def _tips(words: Words, said: Translated, tips: list[Tip]) -> str:
    """What it has worked out about a craft, hazy tips marked."""
    if not tips:
        return ""
    hazy = f' <span class="status">{esc(words.say("self.practice.hazy"))}</span>'
    items = "".join(
        f"<li>{said.block(tip.text)}{hazy if tip.hazy else ''}</li>" for tip in tips
    )
    return f'<ul class="tips">{items}</ul>'


def _asking(conn: sqlite3.Connection, context: PageContext) -> str:
    """Its ask to learn a craft, if one is waiting for an answer: with a link to
    answer it, for the owner; asking the owner, by name, for a visitor."""
    waiting = Crafts(conn, context.town).waiting()
    if waiting is None:
        return ""
    words, said = context.words, Translated(conn, context.language)
    craft = said.block(waiting.name)
    if context.visitor:
        keeper = esc(context.names.keeper)
        asking = words.html("self.asking_keeper", craft=craft, keeper=keeper)
    else:
        link = f'<a href="/note">{esc(words.say("self.asking_link"))}</a>'
        asking = words.html("self.asking", craft=craft, link=link)
    return f'<p class="status">{asking}</p>'


def _tile(words: Words, key: str, number: int, name: str, **more: object) -> str:
    said = words.say(f"self.tiles.{key}", count=number, name=name, **more)
    return f'<p class="tile"><span class="number">{number}</span> {esc(said)}</p>'


def _owner_line(words: Words, said: Translated, line: CharacterLine) -> str:
    locked = ""
    if line.locked:
        locked = f' <span class="status">{esc(words.say("self.locked"))}</span>'
    return f"<li>{said.block(line.text)}{locked}</li>"


def _own_line(words: Words, said: Translated, line: OwnLine) -> str:
    borne_out = words.say(
        "self.borne_out_on",
        count=line.nights,
        evidence=said.text(line.evidence),
        day=_day(words, line.formed_at),
    )
    return f'<li>{said.block(line.text)}<p class="evidence">{esc(borne_out)}</p></li>'


def _thread(
    words: Words, said: Translated, thread: Thread, people: Mapping[str, str]
) -> str:
    """A thread on its mind, in the page's words: its own words, and what kind of
    thread it is ("a promise to the Keeper"). `people` names the people it knows
    by their internal keys. (The mind has its own, see threads.describe.)"""
    if thread.kind == "project" and thread.craft:
        kind = words.say("self.threads.craft_project", craft=said.text(thread.craft))
    elif thread.kind in ("project", "question"):
        kind = words.say(f"self.threads.{thread.kind}")
    elif thread.person is None:
        kind = words.say("self.threads.promise_to_self")
    else:
        someone = words.say("self.threads.someone")
        person = people.get(thread.person, someone)
        kind = words.say("self.threads.promise_to", person=person)
    return words.say("self.threads.item", text=said.text(thread.text), kind=kind)


def _changes(
    words: Words, said: Translated, character: Character, growth: Growth
) -> list[str]:
    """Every change to its own lines and its beliefs, newest first."""
    events: list[tuple[datetime, str, str, str]] = []
    for line in character.history():
        evidence = said.text(line.evidence)
        borne_out = words.say("self.changes.borne_out_by", evidence=evidence)
        events.append((line.formed_at, "added", line.text, borne_out))
        ended = how_it_ended(line)
        if line.dropped_at is not None and ended == "faded":
            detail = words.say(
                "self.changes.nothing_bore_it_out", count=UNSUPPORTED_FOR.days
            )
            events.append((line.dropped_at, "faded", line.text, detail))
        elif line.dropped_at is not None and ended == "let go":
            events.append((line.dropped_at, "let_go", line.text, ""))
    for belief in growth.belief_history():
        events.append((belief.formed_at, "came_to_believe", belief.text, ""))
        if belief.dropped_at is not None:
            events.append((belief.dropped_at, "stopped_believing", belief.text, ""))
    events.sort(key=lambda event: event[0], reverse=True)
    return [
        f"<li><time>{esc(_day_label(words, at))}</time> "
        f'<span class="kind">{esc(words.say(f"self.changes.{kind}"))}</span> '
        f"{said.block(text)}"
        + (f'<p class="evidence">{esc(detail)}</p>' if detail else "")
        + "</li>"
        for at, kind, text, detail in events[:CHANGES_SHOWN]
    ]


def _view(words: Words, said: Translated, view: View, day: date) -> str:
    """A view, with what it is of, how firm it is (0 to 1) and since when."""
    status = words.say(
        "self.view_status",
        name=said.text(view.name),
        firmness=f"{view.firmness_on(day):.2f}",
        day=_day(words, view.formed_at),
    )
    return f'<li>{said.block(view.text)} <span class="status">{esc(status)}</span></li>'


def _used_to_think(words: Words, said: Translated, former: list[FormerView]) -> str:
    """The latest views it gave up, with why, or let lapse."""
    if not former:
        return ""
    items = []
    for view in former:
        day = _day(words, view.ended_at)
        if view.ended == "changed":
            how = words.say("self.changed_on", day=day, why=said.text(view.why or ""))
        else:
            how = words.say("self.let_go_on", day=day)
        status = words.say("self.view_ended", name=said.text(view.name), how=how)
        items.append(
            f'<li>{said.block(view.text)} <span class="status">{esc(status)}</span></li>'
        )
    heading = esc(words.say("self.used_to_think"))
    return f"<h3>{heading}</h3>\n<ul>\n" + "\n".join(items) + "\n</ul>"


def _interest(
    words: Words,
    said: Translated,
    interests: Interests,
    interest: Interest,
    day: date,
) -> str:
    named = interest.stage if interest.stage in ("spark", "hobby", "fading") else None
    stage = words.say(f"self.interests.{named or 'curious'}")
    if interest.last_fed is None and interest.given:
        stage = words.say("self.interests.given")
    if interest.stage == "fading" and interest.faded_on is not None:
        stage = words.say("self.interests.too_tired")
    elif interest.unfulfilling:
        stage = words.say("self.interests.not_lifting", stage=stage)
    first = day - HOBBY_WITHIN + timedelta(days=1)
    fed = interests.nights_fed(interest.id, first, day)
    nights = [first + timedelta(days=n) for n in range(HOBBY_WITHIN.days)]
    strip = "".join(
        f'<span class="night{" fed" if night in fed else ""}" '
        f'title="{esc(day_label(words, day_of(night)))}"></span>'
        for night in nights
    )
    label = words.say("self.fed_on", fed=len(fed), nights=HOBBY_WITHIN.days)
    return (
        f'<li>{said.block(interest.name)} <span class="status">{esc(stage)}</span>'
        f'<span class="nights" role="img" aria-label="{esc(label)}">{strip}</span></li>'
    )


def _spending(context: PageContext, conn: sqlite3.Connection) -> str:
    words = context.words
    budget = Budget(conn, real_clock(context.clock), context.allowance or 0.0)
    spent = f"${budget.spent_today():.2f}"
    if context.allowance is not None:
        spent = words.say(
            "self.spent_of", spent=spent, allowance=f"${context.allowance:.2f}"
        )
    return words.say("self.spent", count=budget.calls_today(), spent=spent)


def _translating(context: PageContext, conn: sqlite3.Connection) -> str:
    """What translating the pages has cost today, of the most it may, when the
    allowance is known (see budget)."""
    if context.allowance is None:
        return ""
    budget = Budget(conn, real_clock(context.clock), context.allowance)
    said = context.words.say(
        "self.translating",
        spent=f"${budget.translating_today():.2f}",
        ceiling=f"${budget.translating_ceiling():.2f}",
    )
    return f'<p class="status">{esc(said)}</p>'


# --- Its days ---------------------------------------------------------------------


def _days(
    context: PageContext,
    conn: sqlite3.Connection,
    now: datetime,
    open_thoughts: bool = False,
) -> str:
    words, name = context.words, context.names.name
    said = Translated(conn, context.language)
    nights = Nights(conn).recent(NIGHTS_SHOWN + 1)
    last = nights[-1] if nights else None
    if last is not None and last.summary:
        last_night = (
            f"<p><time>{esc(day_label(words, day_of(last.day)))}</time></p>"
            f'<p class="entry">{said.block(last.summary)}</p>'
        )
    else:
        last_night = f"<p>{esc(words.say('days.not_looked_back', name=name))}</p>"
    week = [
        f"<li><time>{esc(day_label(words, day_of(night.day)))}</time> "
        f"{said.block(night.summary)}</li>"
        for night in reversed(nights[:-1])
        if night.summary
    ]
    kept = list(reversed(Finds(conn, ()).kept()))[:FINDS_SHOWN]
    finds = []
    for found in kept:
        thing = find_name(context, found, said)
        where = context.town_words.where(found.place)
        shown = words.say("days.found_at", name=thing, where=where) if where else thing
        label = esc(_day_label(words, found.at))
        finds.append(f"<li><time>{label}</time> {esc(shown)}</li>")
    closed = []
    for t in Threads(conn).closed(CLOSED_SHOWN):
        if t.closed_at is not None:
            outcome = words.say(f"days.outcomes.{t.outcome}") if t.outcome else ""
            closed.append(
                f"<li><time>{esc(_day_label(words, t.closed_at))}</time> "
                f'<span class="kind">{esc(outcome)}</span> {said.block(t.text)}</li>'
            )
    nothing_written = f"<p>{esc(words.say('days.nothing_written'))}</p>"
    headings = (
        "last_night",
        "days_before",
        "diary",
        "thoughts",
        "found",
        "closed",
        "board",
    )
    return context.templates["days"].substitute(
        _headings(words, "days", headings, name=name),
        last_night=last_night,
        week=_list(week, words.say("days.nothing")),
        diary=diary_today(context, now, said) or nothing_written,
        thoughts=_day_thoughts(context, conn, now, open_thoughts),
        finds=_list(finds, words.say("days.nothing_kept")),
        closed=_list(closed, words.say("days.nothing_closed")),
        board=_list(_board(words, said, conn), words.say("days.nothing_pinned")),
    )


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


def _day_thoughts(
    context: PageContext, conn: sqlite3.Connection, now: datetime, shown: bool
) -> str:
    """Today's thoughts, newest first, when `shown`; otherwise a link that shows
    them, since there can be a few hundred."""
    words = context.words
    start, end = reflection_span(reflection_day(now))
    count = Thoughts(conn).count_between(start, end)
    if not count:
        return f"<p>{esc(words.say('days.no_thoughts'))}</p>"
    if not shown:
        show = esc(words.say("days.show_thoughts", count=count))
        return f'<p><a href="/days?thoughts=1">{show}</a></p>'
    thoughts = Thoughts(conn).between(start, end)
    said = Translated(conn, context.language)
    items = "\n".join(thought_item(t, context, said) for t in reversed(thoughts))
    return (
        f'<p><a href="/days">{esc(words.say("days.hide_thoughts"))}</a></p>\n'
        f'<ol class="thoughts">\n{items}\n</ol>'
    )


def _written(words: Words, entry: Entry) -> str:
    """When an entry was really written, in local time, if the diary knows."""
    if entry.written is None:
        return ""
    when = real_when(words, entry.written)
    return f' <span class="status">{esc(words.say("days.written", when=when))}</span>'


def _board(words: Words, said: Translated, conn: sqlite3.Connection) -> list[str]:
    answered = f' <span class="status">{esc(words.say("cards.board.answered"))}</span>'
    return [
        f'<li><span class="kind kind-{esc(pin.kind)}">'
        f"{esc(words.say(f'cards.board.kinds.{pin.kind}'))}</span> "
        f"{said.block(pin.text)}{answered if pin.answered_at else ''}</li>"
        for pin in Board(conn).pinned()
    ]


# --- Memories ---------------------------------------------------------------------


def _memories(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    words, memory = context.words, Memory(conn)
    said = Translated(conn, context.language)
    kept = memory.strongest(now, KEPT_SHOWN, kept=True)
    recent = memory.strongest(now, RECENT_SHOWN)
    return context.templates["memories"].substitute(
        _headings(words, "memories", ("kept", "strongest")),
        kept=_list(
            [_memory(context, said, m) for m in kept],
            words.say("memories.nothing_kept"),
        ),
        recent=_list(
            [_memory(context, said, m) for m in recent],
            words.say("memories.no_memories"),
        ),
    )


def _memory(context: PageContext, said: Translated, memory: StoredMemory) -> str:
    """A memory at the last time it happened, with how often it has and how it
    felt, if strongly, and the few words it is half remembered as, if it is."""
    words = context.words
    notes = (
        [words.say("memories.times", count=memory.times)] if memory.times > 1 else []
    )
    felt = feeling(memory.mood)
    if felt is not None:
        notes.append(words.say(f"memories.felt.{felt}"))
    extra = ""
    if notes:
        extra = words.say("memories.separator").join(notes)
        extra = f' <span class="status">{esc(extra)}</span>'
    if memory.gist:
        gist = words.say("memories.half_remembered", gist=said.text(memory.gist))
        extra += f' <span class="status">{esc(gist)}</span>'
    when = town_time(words, memory.at, context.clock)
    shown = words.html("memories.item", when=when, text=said.block(memory.text))
    # How strong it is, as a soft hint; the number itself is the owner's alone.
    hint = (
        f'<span class="hint">{esc(words.say(f"memories.{vividness(memory)}"))}</span>'
    )
    if not context.visitor:
        hint = f'<span class="strength">{memory.strength:.2f}</span> {hint}'
    return f"<li>{hint} {shown}{extra}</li>"


def vividness(memory: StoredMemory) -> str:
    """How strong a memory is, in a word: "vivid", "clear" or "faint"."""
    if memory.strength >= VIVID:
        return "vivid"
    if memory.strength >= CLEAR:
        return "clear"
    return "faint"


_CONTENT: dict[str, Callable[[PageContext, sqlite3.Connection, datetime], str]] = {
    "now": _now,
    "self": _self,
    "days": _days,
    "memories": _memories,
}
