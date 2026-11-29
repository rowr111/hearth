"""The local pages: views of the resident's world, served only to this machine.

Every page reads the database read-only, so watching never affects the resident:
showing a memory here does not count as recalling it. Every value is escaped. No page
needs JavaScript but the Town page, which draws the town with a small script of its
own (town.js); the others each reload themselves, the page about right now every few
seconds and the rest now and then.

- Town, the home page: the town, drawn in pixels from its art and map (see art and
  townmap), with its panels around it (see panels).
- Details: how well each of its needs is met, as gauges; what it is told; its latest
  thoughts, as a running stream, and what it is holding; the feed.
- Who it is: what is on its mind; its character sheet, the owner's lines beside its
  own; how its lines and beliefs have changed; what it has decided; what it has said
  about itself; what it thinks, and used to think; what it is into; its practice,
  with its latest note on each craft and any ask to learn a new one; what today has
  cost.
- Its days: last night's look back, the days before in brief, today's diary and
  today's thoughts (behind a link, since there can be a few hundred), what it found
  and kept, the threads it closed, and the noticeboard.
- Memories: what it keeps for good, and what it remembers most just now.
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
from hearth.mail.letters import KEEPER, Letters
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
from hearth.resident.threads import Threads, describe
from hearth.resident.views import FormerView, View, Views
from hearth.site.art import load_art
from hearth.site.language import ENGLISH, LANGUAGES, picker
from hearth.site.townmap import load_map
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
    clock_text,
    day_number,
    day_of,
    part_of_day,
    real_clock,
    reflection_day,
    reflection_span,
    to_local,
    when_text,
)
from hearth.town.finds import Finds
from hearth.town.weather import Weather, still_counts, weather_from_json
from hearth.town.world import Town, World
from hearth.words import count_of, times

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
# met. Mood has a gauge of its own.
GAUGES = {
    "rest": "Energy",
    "curiosity": "Wonder",
    "company": "Company",
    "expression": "Expression",
    "quiet": "Calm",
    "novelty": "Freshness",
}
# Browsers color a gauge red below GAUGE_LOW and green from GAUGE_HIGH up.
GAUGE_LOW = 0.3
GAUGE_HIGH = 0.7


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
    page's."""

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

    @property
    def words(self) -> Words:
        return self.wording[self.language]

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
) -> PageContext:
    """Everything the pages need, the town's art and map and the pages' wording
    among them, checked as they load. The note form's secret token is new each run,
    and the version is a fingerprint of what an open Town page holds on to (see
    page_version). Raises IdentityError if the identity names the resident in a
    language the pages do not have."""
    others = sorted(set(LANGUAGES) - {ENGLISH})
    strange = sorted(set(resident.names) - set(others))
    if strange:
        raise IdentityError(
            f"The identity names {resident.name} in {strange}, but the pages only "
            f"come in English and {others}: use [names.<language>] for those."
        )
    wording = load_words()
    names = ["layout", "note", "town", *(page.template for page in PAGES.values())]
    templates = {
        name: Template((WEB_DIR / f"{name}.html").read_text(encoding="utf-8"))
        for name in names
    }
    stylesheet = (WEB_DIR / "style.css").read_bytes()
    script = (WEB_DIR / "town.js").read_bytes()
    panels_script = (WEB_DIR / "panels.js").read_bytes()
    sounds_script = (WEB_DIR / "sounds.js").read_bytes()
    art = load_art()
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
        ),
        wording=wording,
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
    words = context.words
    content = context.templates["town"].substitute(
        canvas=esc(words.say("town.canvas", name=context.names.name)),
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
    """A page's content in the shared frame, with the menu showing which page it is.
    `refresh` is how often it reloads itself, in seconds, or None for never (the note
    page, so nothing interrupts typing, and the Town page, which keeps itself up to
    date with its script). `corner` is what goes at the header's top right (the
    Town page's speaker), as HTML, after the language picker, which every page has.
    The page says which language it is in, and is worded in it."""
    words, names = context.words, context.names
    # When the page was made, in real time, not the town's.
    updated = f"{to_local(real_clock(context.clock).now()):%H:%M:%S}"
    reload_tag = ""
    if refresh is None:
        footer = words.say("layout.updated", time=updated)
    else:
        reload_tag = f'<meta http-equiv="refresh" content="{refresh}">'
        footer = words.say("layout.updated_reloading", count=refresh, time=updated)
    return context.templates["layout"].substitute(
        lang=context.language,
        name=esc(names.name),
        subtitle=esc(words.say("layout.subtitle", species=names.species)),
        title=esc(words.say("layout.title", name=names.name)),
        reload_tag=reload_tag,
        menu=_menu(words, names.name, path),
        corner=picker(context.language, path, words.say("picker.label")) + corner,
        content=content,
        footer=esc(footer),
    )


def connect_read_only(database: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def _menu(words: Words, name: str, current: str) -> str:
    links = [
        ("/", words.say("menu.town")),
        ("/self", words.say("menu.self", name=name)),
        ("/days", words.say("menu.days", name=name)),
        ("/memories", words.say("menu.memories")),
        ("/details", words.say("menu.details")),
        ("/note", words.say("menu.note")),
    ]
    return "\n".join(
        f'<a href="{path}" aria-current="page">{esc(label)}</a>'
        if path == current
        else f'<a href="{path}">{esc(label)}</a>'
        for path, label in links
    )


def _list(items: list[str], empty: str) -> str:
    return "\n".join(items) if items else f"<li>{esc(empty)}</li>"


def where_words(town: Town, key: str, before: str = "") -> str:
    """`before`, then how being at a place reads ("in the garden"), or nothing if
    the place is no longer in the town."""
    place = town.places.get(key)
    return f"{before}{place.where}" if place is not None else ""


def _day(at: datetime) -> str:
    return esc(f"day {day_number(at)}")


# --- Now --------------------------------------------------------------------------


def _now(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    name = context.resident.name
    world_state, needs = load_state(conn, context.town)
    weather = known_weather(conn, real_clock(context.clock).now())
    if world_state is None or needs is None:
        observation, feelings, gauges = f"{name} is just waking up.", "", ""
    else:
        # Built as the loop builds its own, so what it is told here is what it is
        # told there.
        today = reflection_day(now)
        older_diary = context.diary is not None and context.diary.has_entries_before(
            today
        )
        topic = to_look_up(
            Lookups(conn), Letters(conn), Threads(conn), Interests(conn), now
        )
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
                (
                    what_to_look_up(topic, context.resident.keeper)
                    if topic is not None
                    else None
                ),
            ),
        )
        observation = world.observe().render()
        feelings = needs.describe()
        gauges = need_gauges(needs)
    return context.templates["now"].substitute(
        name=esc(name),
        gauges=gauges or f"<p>{esc(name)} is just waking up.</p>",
        observation=esc(observation),
        weather=weather_line(weather, part_of_day(to_local(now)) != "night"),
        feelings=esc(feelings),
        thoughts=thought_stream(context, conn),
        holding=holding_line(context, conn),
        feed=_list(_feed(conn), "Nothing yet."),
    )


def known_weather(conn: sqlite3.Connection, now: datetime) -> Weather | None:
    """The weather the resident last heard, if it still counts at `now` (real
    time): what the Details page shows and the Town page draws."""
    return still_counts(weather_from_json(load_state_value(conn, "weather")), now)


def weather_line(weather: Weather | None, daylight: bool) -> str:
    """The weather in a few words, kept at the top of the page while it is known."""
    if weather is None:
        return ""
    # Open-Meteo's data is CC BY 4.0, so it is credited wherever it is shown.
    return (
        f'<p class="weather">{esc(weather.brief(daylight))} <span class="status">(weather '
        'from <a href="https://open-meteo.com/">Open-Meteo</a>)</span></p>'
    )


def need_gauges(needs: Needs) -> str:
    """How well each need is met, and the mood, as gauges."""
    gauges = [(label, 1 - needs.levels[need]) for need, label in GAUGES.items()]
    gauges.append(("Mood", needs.mood))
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
    items = [thought_item(thought, context) for thought in latest]
    nothing = context.words.say("thoughts.nothing")
    return f'<ol class="thoughts">\n{_list(items, nothing)}\n</ol>'


def holding_line(context: PageContext, conn: sqlite3.Connection) -> str:
    """What it is holding, if anything, and where it found it."""
    held = Finds(conn, ()).held()
    if held is None:
        return ""
    what = found_words(context, held.name, held.place)
    return (
        f'<p class="holding">{esc(context.words.say("found.holding", what=what))}</p>'
    )


def found_words(context: PageContext, name: str, place: str) -> str:
    """Something it found, by its name, and where it found it, if that place is
    still in the town ("a marble, found in the garden")."""
    where = where_words(context.town, place)
    return context.words.say("found.at", name=name, where=where) if where else name


def thought_item(thought: Thought, context: PageContext) -> str:
    """A thought: when and where, what it considered, then what it chose and why.
    Those autopilot or the scripted mind made are quieter, and labeled."""
    words = context.words
    at = to_local(thought.at)
    place = where_words(context.town, thought.place)
    where = f' <span class="status">{esc(place)}</span>' if place else ""
    made_by, aside = "", ""
    if thought.made_by != "claude":
        made_by = (
            f' <span class="kind">{esc(words.say(f"thoughts.made_by.{thought.made_by}"))}'
            "</span>"
        )
        aside = ' class="aside"'
    chose = words.say("thoughts.chose", moves=_listed(words, thought.moves))
    return (
        f"<li{aside}><time>{at:%H:%M}</time>{made_by}{where} {esc(thought.consider)}"
        f'<p class="chose">{esc(chose)} {esc(thought.because)}</p></li>'
    )


def _listed(words: Words, moves: Sequence[str]) -> str:
    """The moves it chose, listed in the page's language: "a, b, then c"."""
    if len(moves) <= 1:
        return "".join(moves)
    between = words.say("thoughts.separator")
    return between.join(moves[:-1]) + words.say("thoughts.then") + moves[-1]


def _feed(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT at, kind, text FROM feed ORDER BY id DESC LIMIT ?", (FEED_LIMIT,)
    ).fetchall()
    items = []
    for row in rows:
        at = to_local(parse_db_time(row["at"]))
        kind = esc(row["kind"])
        items.append(
            f'<li><time>{at:%H:%M}</time> <span class="kind kind-{kind}">{kind}</span> '
            f"{esc(row['text'])}</li>"
        )
    return items


# --- Who it is --------------------------------------------------------------------


def _self(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    name = context.resident.name
    day = reflection_day(now)
    people = {KEEPER: context.resident.keeper}
    character = Character(conn, context.resident)
    owner, own = context.resident.lines, character.own_lines()
    open_threads = Threads(conn).open_threads()
    interests = Interests(conn)
    active = interests.active(day)
    growth = Growth(conn)
    night = Nights(conn).latest()
    views = Views(conn)
    tiles = [
        _tile(len(owner), "line you wrote", "lines you wrote"),
        _tile(len(own), f"line {name} added", f"lines {name} added"),
        _tile(len(open_threads), "thing on its mind", "things on its mind"),
        _tile(len(active), "thing it is into", "things it is into"),
    ]
    notes = ""
    if night is not None and night.notes:
        notes = "<h3>Notes for tomorrow</h3>\n<ul>\n" + "\n".join(
            f"<li>{esc(note)}</li>" for note in night.notes
        )
        notes += "\n</ul>"
    former = interests.former(FORMER_SHOWN)
    used_to = ""
    if former:
        used_to = '<p class="status">Used to be into: ' + esc(
            ", ".join(
                f"{f.name} (until day {day_number(f.dropped_at)})" for f in former
            )
        )
        used_to += "</p>"
    beliefs = sorted(growth.beliefs(), key=lambda b: b.evidence, reverse=True)
    return context.templates["self"].substitute(
        name=esc(name),
        tiles="\n".join(tiles),
        threads=_list(
            [
                f"<li>{esc(describe(t, people))} "
                f'<span class="status">since {_day(t.opened_at)}</span></li>'
                for t in open_threads
            ],
            "Nothing open just now.",
        ),
        notes=notes,
        sheet_count=esc(f"{len(owner)} written, {len(own)} added by {name}"),
        owner_lines=_list([_owner_line(line) for line in owner], "None written."),
        own_lines=_list(
            [_own_line(line) for line in own],
            f"Nothing yet: {name} is still who you wrote.",
        ),
        changes=_list(_changes(character, growth), "No changes yet."),
        beliefs=_list(
            [
                f"<li>{esc(b.text)} "
                f'<span class="status">borne out {times(b.evidence)}</span></li>'
                for b in beliefs
            ],
            "Nothing decided yet.",
        ),
        said=_list(
            [
                f"<li>{esc(s.text)} "
                f'<span class="status">{esc(s.about)}, since {_day(s.said_at)}</span>'
                "</li>"
                for s in Settled(conn).held()
            ],
            "Nothing settled yet.",
        ),
        views=_list([_view(view, day) for view in views.current()], "No views yet."),
        used_to_think=_used_to_think(views.former(FORMER_VIEWS_SHOWN)),
        interests=_list(
            [_interest(interests, i, day) for i in active], "Nothing in particular yet."
        ),
        former=used_to,
        practice=_list(_practice(conn, context, now), "No practice yet."),
        asking=_asking(conn, context),
        spending=esc(_spending(context, conn)),
    )


def _practice(
    conn: sqlite3.Connection, context: PageContext, now: datetime
) -> list[str]:
    """Each craft it has practiced, and each of its own not yet tried: how many goes,
    its level and whether it is rusty, since when it is its own or set aside, its
    latest note on it, and what it has worked out about it."""
    crafts = Crafts(conn, context.town)
    own = {craft.name: craft for craft in crafts.own()}
    aside = {craft.name: craft for craft in crafts.set_aside()}
    standings = Practice(conn).standings()
    know_how = KnowHow(conn)
    items = []
    for craft in dict.fromkeys([*standings, *own, *aside]):
        standing = standings.get(craft)
        if standing is None:
            status = "not tried yet"
        else:
            goes = count_of(standing.goes, "go", "goes")
            status = f"{goes}, {standing.describe(now)}"
        if craft in own:
            since = own[craft].answered_at or own[craft].asked_at
            status += f", its own since day {day_number(since)}"
        elif craft in aside and aside[craft].set_aside_at is not None:
            status += f", set aside since day {day_number(aside[craft].set_aside_at)}"
        latest = crafts.notes(craft, 1)
        note = f'<p class="entry">{esc(latest[0].text)}</p>' if latest else ""
        items.append(
            f'<li>{esc(craft)} <span class="status">{esc(status)}</span>{note}'
            f"{_tips(know_how.tips(craft))}</li>"
        )
    return items


def _tips(tips: list[Tip]) -> str:
    """What it has worked out about a craft, hazy tips marked."""
    if not tips:
        return ""
    items = "".join(
        f"<li>{esc(tip.text)}"
        f"{' <span class="status">(hazy)</span>' if tip.hazy else ''}</li>"
        for tip in tips
    )
    return f'<ul class="tips">{items}</ul>'


def _asking(conn: sqlite3.Connection, context: PageContext) -> str:
    """Its ask to learn a craft, if one is waiting for an answer."""
    waiting = Crafts(conn, context.town).waiting()
    if waiting is None:
        return ""
    return (
        f'<p class="status">Asking you if it can learn {esc(waiting.name)}: '
        '<a href="/note">answer on the note page</a>.</p>'
    )


def _tile(number: int, one: str, many: str) -> str:
    words = one if number == 1 else many
    return f'<p class="tile"><span class="number">{number}</span> {esc(words)}</p>'


def _owner_line(line: CharacterLine) -> str:
    locked = ' <span class="status">locked</span>' if line.locked else ""
    return f"<li>{esc(line.text)}{locked}</li>"


def _own_line(line: OwnLine) -> str:
    return (
        f"<li>{esc(line.text)}"
        f'<p class="evidence">"{esc(line.evidence)}": borne out on '
        f"{count_of(line.nights, 'night', 'nights')}, since "
        f"{_day(line.formed_at)}</p></li>"
    )


def _changes(character: Character, growth: Growth) -> list[str]:
    """Every change to its own lines and its beliefs, newest first."""
    events: list[tuple[datetime, str, str, str]] = []
    for line in character.history():
        events.append(
            (line.formed_at, "added", line.text, f'borne out by "{line.evidence}"')
        )
        ended = how_it_ended(line)
        if line.dropped_at is not None and ended == "faded":
            detail = f"nothing bore it out for {UNSUPPORTED_FOR.days} nights"
            events.append((line.dropped_at, "faded", line.text, detail))
        elif line.dropped_at is not None and ended == "let go":
            events.append((line.dropped_at, "let go", line.text, ""))
    for belief in growth.belief_history():
        events.append((belief.formed_at, "came to believe", belief.text, ""))
        if belief.dropped_at is not None:
            events.append((belief.dropped_at, "stopped believing", belief.text, ""))
    events.sort(key=lambda event: event[0], reverse=True)
    return [
        f'<li><time>{_day(at)}</time> <span class="kind">{esc(kind)}</span> '
        f"{esc(text)}"
        + (f'<p class="evidence">{esc(detail)}</p>' if detail else "")
        + "</li>"
        for at, kind, text, detail in events[:CHANGES_SHOWN]
    ]


def _view(view: View, day: date) -> str:
    """A view, with what it is of, how firm it is (0 to 1) and since when."""
    status = (
        f"{view.name}, firmness {view.firmness_on(day):.2f}, since day "
        f"{day_number(view.formed_at)}"
    )
    return f'<li>{esc(view.text)} <span class="status">{esc(status)}</span></li>'


def _used_to_think(former: list[FormerView]) -> str:
    """The latest views it gave up, with why, or let lapse."""
    if not former:
        return ""
    items = []
    for view in former:
        day = day_number(view.ended_at)
        how = (
            f"changed on day {day}: {view.why}"
            if view.ended == "changed"
            else f"let go on day {day}"
        )
        items.append(
            f'<li>{esc(view.text)} <span class="status">{esc(view.name)}, '
            f"{esc(how)}</span></li>"
        )
    return "<h3>What it used to think</h3>\n<ul>\n" + "\n".join(items) + "\n</ul>"


def _interest(interests: Interests, interest: Interest, day: date) -> str:
    stage = {"spark": "a spark", "hobby": "a hobby", "fading": "fading"}.get(
        interest.stage, "curious"
    )
    if interest.last_fed is None and interest.given:
        stage = "given to start with"
    if interest.stage == "fading" and interest.faded_on is not None:
        stage = "fading, too tired to keep it up"
    elif interest.unfulfilling:
        stage += ", no longer lifting it"
    first = day - HOBBY_WITHIN + timedelta(days=1)
    fed = interests.nights_fed(interest.id, first, day)
    nights = [first + timedelta(days=n) for n in range(HOBBY_WITHIN.days)]
    strip = "".join(
        f'<span class="night{" fed" if night in fed else ""}" '
        f'title="day {day_of(night)}"></span>'
        for night in nights
    )
    label = f"fed on {len(fed)} of the last {HOBBY_WITHIN.days} nights"
    return (
        f'<li>{esc(interest.name)} <span class="status">{esc(stage)}</span>'
        f'<span class="nights" role="img" aria-label="{esc(label)}">{strip}</span></li>'
    )


def _spending(context: PageContext, conn: sqlite3.Connection) -> str:
    budget = Budget(conn, real_clock(context.clock), context.allowance or 0.0)
    spent = f"${budget.spent_today():.2f}"
    if context.allowance is not None:
        spent += f" of ${context.allowance:.2f}"
    calls = budget.calls_today()
    return f"{spent} so far today, over {count_of(calls, 'call', 'calls')}."


# --- Its days ---------------------------------------------------------------------


def _days(
    context: PageContext,
    conn: sqlite3.Connection,
    now: datetime,
    open_thoughts: bool = False,
) -> str:
    name = context.resident.name
    nights = Nights(conn).recent(NIGHTS_SHOWN + 1)
    last = nights[-1] if nights else None
    if last is not None and last.summary:
        last_night = (
            f"<p><time>Day {day_of(last.day)}</time></p>"
            f'<p class="entry">{esc(last.summary)}</p>'
        )
    else:
        last_night = f"<p>{esc(name)} has not looked back on a day yet.</p>"
    week = [
        f"<li><time>Day {day_of(night.day)}</time> {esc(night.summary)}</li>"
        for night in reversed(nights[:-1])
        if night.summary
    ]
    kept = list(reversed(Finds(conn, ()).kept()))[:FINDS_SHOWN]
    finds = []
    for found in kept:
        where = where_words(context.town, found.place, ", ")
        finds.append(
            f"<li><time>{_day(found.at)}</time> {esc(found.name + where)}</li>"
        )
    closed = [
        f"<li><time>{_day(t.closed_at)}</time> "
        f'<span class="kind">{esc(t.outcome or "")}</span> {esc(t.text)}</li>'
        for t in Threads(conn).closed(CLOSED_SHOWN)
        if t.closed_at is not None
    ]
    return context.templates["days"].substitute(
        last_night=last_night,
        week=_list(week, "Nothing yet."),
        diary=diary_today(context, now) or "<p>Nothing written today yet.</p>",
        thoughts=_day_thoughts(context, conn, now, open_thoughts),
        finds=_list(finds, "Nothing kept yet."),
        closed=_list(closed, "Nothing closed yet."),
        board=_list(_board(conn), "Nothing pinned yet."),
    )


def diary_today(context: PageContext, now: datetime) -> str:
    """Today's diary entries, newest first, each with its time, or nothing."""
    if context.diary is None:
        return ""
    entries = context.diary.entries_on(reflection_day(now))
    return "\n".join(
        f"<article><time>{clock_text(to_local(entry.at))}</time>{_written(entry)}"
        f'<p class="entry">{esc(entry.text)}</p></article>'
        for entry in reversed(entries)
    )


def _day_thoughts(
    context: PageContext, conn: sqlite3.Connection, now: datetime, shown: bool
) -> str:
    """Today's thoughts, newest first, when `shown`; otherwise a link that shows
    them, since there can be a few hundred."""
    start, end = reflection_span(reflection_day(now))
    count = Thoughts(conn).count_between(start, end)
    if not count:
        return "<p>No thoughts yet today.</p>"
    if not shown:
        words = (
            "Show today's thought"
            if count == 1
            else f"Show all {count} of today's thoughts"
        )
        return f'<p><a href="/days?thoughts=1">{esc(words)}</a></p>'
    thoughts = Thoughts(conn).between(start, end)
    items = "\n".join(thought_item(t, context) for t in reversed(thoughts))
    return (
        f'<p><a href="/days">{esc("Hide today's thoughts")}</a></p>\n'
        f'<ol class="thoughts">\n{items}\n</ol>'
    )


def _written(entry: Entry) -> str:
    """When an entry was really written, in local time, if the diary knows."""
    if entry.written is None:
        return ""
    return (
        f' <span class="status">(written '
        f"{esc(f'{to_local(entry.written):%a %d %b, %H:%M}')})</span>"
    )


def _board(conn: sqlite3.Connection) -> list[str]:
    return [
        f'<li><span class="kind kind-{esc(pin.kind)}">{esc(pin.kind)}</span> '
        f"{esc(pin.text)}"
        f"{' <span class="status">answered</span>' if pin.answered_at else ''}</li>"
        for pin in Board(conn).pinned()
    ]


# --- Memories ---------------------------------------------------------------------


def _memories(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    memory = Memory(conn)
    return context.templates["memories"].substitute(
        kept=_list(
            [_memory(m, now) for m in memory.strongest(now, KEPT_SHOWN, kept=True)],
            "Nothing kept for good yet.",
        ),
        recent=_list(
            [_memory(m, now) for m in memory.strongest(now, RECENT_SHOWN)],
            "No memories yet.",
        ),
    )


def _memory(memory: StoredMemory, now: datetime) -> str:
    """A memory at the last time it happened, with how often it has and how it
    felt, if strongly, and the few words it is half remembered as, if it is."""
    notes = [times(memory.times)] if memory.times > 1 else []
    felt = feeling(memory.mood)
    if felt is not None:
        notes.append(felt)
    extra = f' <span class="status">{esc(", ".join(notes))}</span>' if notes else ""
    if memory.gist:
        extra += (
            f' <span class="status">(half remembered as: {esc(memory.gist)})</span>'
        )
    return (
        f'<li><span class="strength">{memory.strength:.2f}</span> '
        f"{esc(when_text(memory.at, now))}: {esc(memory.text)}{extra}</li>"
    )


_CONTENT: dict[str, Callable[[PageContext, sqlite3.Connection, datetime], str]] = {
    "now": _now,
    "self": _self,
    "days": _days,
    "memories": _memories,
}
