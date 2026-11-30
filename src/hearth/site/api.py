"""hearth's data for the app (see web): what every page has around it, the frame,
and each page the app shows, as values ready to send as JSON.

Each is made as hearth's own pages are, from the same code (see pages), reading the
database read-only, in the language a request is answered in, and for the view it
is answered in: the public view (see PageContext.visitor) leaves out what is the
owner's alone, as the pages do. Everything is plain text, already worded, never
HTML: the app escapes all it shows. Times come written out as the pages write them
(see when), with the moments themselves for machines. What the resident or the
owner wrote comes as text, marked English where a page in another language shows it
as it was written (see Translated). A sentence with a time in it comes in parts
(see Words.parts), as does one with a link, or with something the resident wrote.

- Details: what it is told (the owner's alone, since it would help anyone writing a
  note to steer it); its latest thoughts and what it is holding; the feed.
- Who it is: what is on its mind; its character sheet, the owner's lines beside its
  own; how its lines and beliefs have changed; what it has decided; what it has said
  about itself; what it thinks, and used to think; what it is into; its practice,
  with its latest note on each craft and any ask to learn a new one; what today has
  cost (the owner's alone).
- Its days: last night's look back, the days before in brief, today's diary and
  today's thoughts (only when asked for, since there can be a few hundred), what it
  found and kept, the threads it closed, and the noticeboard.
- Memories: what it keeps for good, and what it remembers most just now, each with
  how strong it is in a word ("vivid"), and for the owner as a number too.
"""

import html
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.remembering.lookups import Lookups, what_to_look_up
from hearth.remembering.memory import Memory, StoredMemory, feeling
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.character import (
    UNSUPPORTED_FOR,
    Character,
    how_it_ended,
)
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.interests import HOBBY_WITHIN, FormerInterest, Interest, Interests
from hearth.resident.knowhow import KnowHow
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.resident.threads import Thread, Threads
from hearth.resident.views import FormerView, View, Views
from hearth.site.language import ENGLISH, LANGUAGES
from hearth.site.pages import (
    PageContext,
    chose_words,
    connect_read_only,
    feed_rows,
    find_name,
    found_words,
    held_count,
    known_weather,
    made_by_words,
    menu_links,
    subtitle,
)
from hearth.site.translated import Translated
from hearth.site.when import day_in_sentence, day_label, real_when, town_when
from hearth.site.words import Words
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
    real_time,
    reflection_day,
    reflection_span,
    to_local,
)
from hearth.town.finds import Finds
from hearth.town.world import World
from hearth.translations import TOLD

THOUGHTS_SHOWN = 10
KEPT_SHOWN = 20
RECENT_SHOWN = 10
CHANGES_SHOWN = 30
CLOSED_SHOWN = 10
FINDS_SHOWN = 20
NIGHTS_SHOWN = 7
FORMER_SHOWN = 10
FORMER_VIEWS_SHOWN = 5
# How strong a memory is, in a word: vivid from VIVID, clear from CLEAR, faint below.
VIVID = 0.7
CLEAR = 0.4

type Data = dict[str, object]


def frame(context: PageContext) -> Data:
    """What every page has around it: the language it is in, its title, the
    resident's name and what it is, the menu for this view (see menu_links), and
    the language picker's label and choices."""
    words, names = context.words, context.names
    held = held_count(context)
    return {
        "lang": context.language,
        "title": words.say("layout.title", name=names.name),
        "name": names.name,
        "subtitle": subtitle(context),
        "menu": [
            {"path": path, "label": label}
            for path, label in menu_links(words, names.name, held, context.visitor)
        ],
        "languages": {
            "label": words.say("picker.label"),
            # Their labels and names are HTML, for the pages; here, as text.
            "choices": [
                {
                    "code": language.code,
                    "label": html.unescape(language.label),
                    "name": html.unescape(language.name),
                }
                for language in LANGUAGES.values()
            ],
        },
    }


def details(context: PageContext) -> Data:
    """The Details page: what the resident is told (the owner's alone, so None in
    the public view), its latest thoughts and what it is holding, its feed, and
    when this was made."""
    return _page(context, _details)


def who_it_is(context: PageContext) -> Data:
    """The Who it is page (see the top), and when this was made."""
    return _page(context, _who_it_is)


def days(context: PageContext, thoughts: bool = False) -> Data:
    """The Its days page (see the top), with all of today's thoughts if
    `thoughts`, and when this was made."""
    return _page(
        context,
        lambda context, conn, said, now: _days(context, conn, said, now, thoughts),
    )


def memories(context: PageContext) -> Data:
    """The Memories page (see the top), and when this was made. Looking does not
    count as recalling."""
    return _page(context, _memories)


def updated(context: PageContext) -> str:
    """When this was made, in real time, not the town's, for a page's foot."""
    when = real_when(context.words, real_clock(context.clock).now(), seconds=True)
    return context.words.say("layout.updated", time=when)


def written(said: Translated, source: str) -> dict[str, str]:
    """What the resident or the owner wrote, in the page's language as far as the
    translations go (`said`): marked English while it shows as it was written."""
    shown = {"text": said.text(source)}
    if said.marking(source):
        shown["lang"] = ENGLISH
    return shown


def town_moment(words: Words, moment: datetime, clock: Clock) -> dict[str, str]:
    """A town moment in full (see town_when), with the real moment it was, for
    machines and, in its tooltip, for the reader, as town_time gives them."""
    real = real_time(clock, moment)
    return {
        "shown": town_when(words, moment),
        "datetime": to_local(real).isoformat(),
        "title": words.say("time.real", when=real_when(words, real)),
    }


def vividness(memory: StoredMemory) -> str:
    """How strong a memory is, in a word: "vivid", "clear" or "faint"."""
    if memory.strength >= VIVID:
        return "vivid"
    if memory.strength >= CLEAR:
        return "clear"
    return "faint"


type Making = Callable[[PageContext, sqlite3.Connection, Translated, datetime], Data]


def _page(context: PageContext, make: Making) -> Data:
    """A page made by `make` from the database, read-only, at the town's now, with
    when it was made."""
    conn = connect_read_only(context.database)
    try:
        said = Translated(conn, context.language)
        page = make(context, conn, said, context.clock.now())
    finally:
        conn.close()
    return {"updated": updated(context), **page}


def _listed(heading: str, items: list[object], nothing: str) -> Data:
    """A section that lists things, under its heading, with what it says when there
    is nothing to list."""
    return {"heading": heading, "items": items, "nothing": nothing}


def _day(words: Words, at: datetime) -> str:
    """The town's day a moment fell on, within a sentence: "since day 3 of year
    1"."""
    return day_in_sentence(words, day_number(at))


def _day_label(words: Words, at: datetime) -> str:
    """The town's day a moment fell on, as a label: "Year 1, Day 3"."""
    return day_label(words, day_number(at))


# --- Details --------------------------------------------------------------------


def _details(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    words = context.words
    thoughts = Thoughts(conn).latest(THOUGHTS_SHOWN)
    return {
        "told": None if context.visitor else _told(context, conn, said, now),
        "thinking": {
            "heading": words.say("details.thinking"),
            "thoughts": [_thought(context, said, t) for t in thoughts],
            "nothing": words.say("thoughts.nothing"),
            "holding": holding_words(context, conn),
        },
        "feed": {
            "heading": words.say("details.feed"),
            "lines": [_feed_line(context, said, row) for row in feed_rows(conn)],
            "nothing": words.say("details.nothing"),
        },
    }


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


def holding_words(context: PageContext, conn: sqlite3.Connection) -> str | None:
    """What it is holding, and where it found it, in a sentence; or None if it is
    holding nothing."""
    held = Finds(conn, ()).held()
    if held is None:
        return None
    what = found_words(context, held, Translated(conn, context.language))
    return context.words.say("found.holding", what=what)


def _told(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    """What the resident is told, word for word (see Told): in another language
    than English, line by line, with when it was told it."""
    words = context.words
    told = what_it_is_told(context, conn, now)
    heading = words.say("details.told", name=context.names.name)
    if told.at is None:
        return {
            "heading": heading,
            "at": None,
            "observation": [{"text": told.observation}],
            "feelings": told.feelings,
        }
    # In another language, what it was told at its latest turn, translated line by
    # line: what it is told live is only ever English.
    when = {"time": town_moment(words, told.at, context.clock)}
    return {
        "heading": heading,
        "at": words.parts("details.told_at", when=when),
        "observation": [
            written(said, line) if line.strip() else {"text": ""}
            for line in told.observation.splitlines()
        ],
        "feelings": said.text(told.feelings) if told.feelings else "",
    }


def _thought(context: PageContext, said: Translated, thought: Thought) -> Data:
    """A thought: when and where, what it considered, what it chose and why, and
    which of the minds that follow rules made it, if one did (see thought_item)."""
    words = context.words
    return {
        "at": town_moment(words, thought.at, context.clock),
        "madeBy": made_by_words(words, thought),
        "where": context.town_words.where(thought.place) or None,
        "considered": written(said, thought.consider),
        "chose": chose_words(context, said, thought),
        "because": written(said, thought.because),
    }


def _feed_line(context: PageContext, said: Translated, row: sqlite3.Row) -> Data:
    """A line of its feed: its town time and kind, and what happened (see
    feed_items)."""
    words = context.words
    return {
        "id": row["id"],
        "at": town_moment(words, parse_db_time(row["at"]), context.clock),
        "kind": row["kind"],
        "kindShown": words.say(f"details.kinds.{row['kind']}"),
        "what": written(said, row["text"]),
    }


# --- Who it is ------------------------------------------------------------------


def _who_it_is(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    words, names = context.words, context.names
    name, keeper = names.name, names.keeper
    day = reflection_day(now)
    character = Character(conn, context.resident)
    owner, own = context.resident.lines, character.own_lines()
    open_threads = Threads(conn).open_threads()
    interests = Interests(conn)
    active = interests.active(day)
    growth = Growth(conn)
    views = Views(conn)
    people = People(conn).known(keeper)
    beliefs = sorted(growth.beliefs(), key=lambda b: b.evidence, reverse=True)
    if context.visitor:
        wrote = _tile(words, "written_by", len(owner), name, keeper=keeper)
        still_wrote = words.say("self.still_keeper_wrote", name=name, keeper=keeper)
    else:
        wrote = _tile(words, "written", len(owner), name)
        still_wrote = words.say("self.still_you_wrote", name=name)
    return {
        "tiles": [
            wrote,
            _tile(words, "added", len(own), name),
            _tile(words, "on_mind", len(open_threads), name),
            _tile(words, "into", len(active), name),
        ],
        "mind": {
            **_listed(
                words.say("self.on_mind", name=name),
                [
                    {
                        "text": _thread(words, said, thread, people),
                        "since": words.say(
                            "self.threads.since", day=_day(words, thread.opened_at)
                        ),
                    }
                    for thread in open_threads
                ],
                words.say("self.nothing_open"),
            ),
            "notes": _notes_for_tomorrow(words, conn, said),
        },
        "sheet": {
            "heading": words.say("self.sheet"),
            "count": words.say(
                "self.sheet_count", written=len(owner), added=len(own), name=name
            ),
            "written": _listed(
                words.say("self.written_for", name=name),
                [
                    {
                        "said": written(said, line.text),
                        "locked": words.say("self.locked") if line.locked else None,
                    }
                    for line in owner
                ],
                words.say("self.none_written"),
            ),
            "own": _listed(
                words.say("self.added_by", name=name),
                [
                    {
                        "said": written(said, line.text),
                        "evidence": words.say(
                            "self.borne_out_on",
                            count=line.nights,
                            evidence=said.text(line.evidence),
                            day=_day(words, line.formed_at),
                        ),
                    }
                    for line in own
                ],
                still_wrote,
            ),
        },
        "changes": _listed(
            words.say("self.changed"),
            _changes(words, said, character, growth),
            words.say("self.no_changes"),
        ),
        "decided": _listed(
            words.say("self.decided", name=name),
            [
                {
                    "said": written(said, belief.text),
                    "status": words.say("self.borne_out", count=belief.evidence),
                }
                for belief in beliefs
            ],
            words.say("self.nothing_decided"),
        ),
        "settled": _listed(
            words.say("self.said", name=name),
            [
                {
                    "said": written(said, statement.text),
                    "status": words.say(
                        "self.said_status",
                        about=said.text(statement.about),
                        day=_day(words, statement.said_at),
                    ),
                }
                for statement in Settled(conn).held()
            ],
            words.say("self.nothing_settled"),
        ),
        "thinks": {
            **_listed(
                words.say("self.thinks", name=name),
                [_view(words, said, view, day) for view in views.current()],
                words.say("self.no_views"),
            ),
            "usedTo": _used_to_think(words, said, views.former(FORMER_VIEWS_SHOWN)),
        },
        "into": {
            **_listed(
                words.say("self.into", name=name),
                [_interest(words, said, interests, i, day) for i in active],
                words.say("self.nothing_in_particular"),
            ),
            "former": _used_to_be_into(words, said, interests.former(FORMER_SHOWN)),
        },
        "practice": {
            **_listed(
                words.say("self.practices", name=name),
                _practice(conn, context, said, now),
                words.say("self.no_practice"),
            ),
            "asking": _asking(conn, context, said),
        },
        # What the day costs is the owner's alone.
        "spending": None if context.visitor else _spending(context, conn),
    }


def _tile(words: Words, key: str, number: int, name: str, **more: object) -> Data:
    """A count at the top of the page, and what it counts."""
    said = words.say(f"self.tiles.{key}", count=number, name=name, **more)
    return {"number": number, "label": said}


def _notes_for_tomorrow(
    words: Words, conn: sqlite3.Connection, said: Translated
) -> Data | None:
    """The notes it left itself for tomorrow, last night, if it left any."""
    night = Nights(conn).latest()
    if night is None or not night.notes:
        return None
    return {
        "heading": words.say("self.notes_for_tomorrow"),
        "items": [written(said, note) for note in night.notes],
    }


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
) -> list[object]:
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
        {
            "day": _day_label(words, at),
            "kind": words.say(f"self.changes.{kind}"),
            "said": written(said, text),
            "detail": detail or None,
        }
        for at, kind, text, detail in events[:CHANGES_SHOWN]
    ]


def _view(words: Words, said: Translated, view: View, day: date) -> Data:
    """A view, with what it is of, how firm it is (0 to 1) and since when."""
    status = words.say(
        "self.view_status",
        name=said.text(view.name),
        firmness=f"{view.firmness_on(day):.2f}",
        day=_day(words, view.formed_at),
    )
    return {"said": written(said, view.text), "status": status}


def _used_to_think(
    words: Words, said: Translated, former: list[FormerView]
) -> Data | None:
    """The latest views it gave up, with why, or let lapse, if it has any."""
    if not former:
        return None
    items = []
    for view in former:
        day = _day(words, view.ended_at)
        if view.ended == "changed":
            how = words.say("self.changed_on", day=day, why=said.text(view.why or ""))
        else:
            how = words.say("self.let_go_on", day=day)
        status = words.say("self.view_ended", name=said.text(view.name), how=how)
        items.append({"said": written(said, view.text), "status": status})
    return {"heading": words.say("self.used_to_think"), "items": items}


def _interest(
    words: Words,
    said: Translated,
    interests: Interests,
    interest: Interest,
    day: date,
) -> Data:
    """An interest, with its stage, and the nights of the last few that fed it."""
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
    return {
        "said": written(said, interest.name),
        "stage": stage,
        "nights": [
            {"fed": night in fed, "day": day_label(words, day_of(night))}
            for night in nights
        ],
        "label": words.say("self.fed_on", fed=len(fed), nights=HOBBY_WITHIN.days),
    }


def _used_to_be_into(
    words: Words, said: Translated, former: list[FormerInterest]
) -> str | None:
    """What it used to be into, and until when, if anything."""
    if not former:
        return None
    listed = words.say("self.used_to_separator").join(
        words.say(
            "self.used_to_item",
            name=said.text(interest.name),
            day=_day(words, interest.dropped_at),
        )
        for interest in former
    )
    return words.say("self.used_to_be_into", interests=listed)


def _practice(
    conn: sqlite3.Connection, context: PageContext, said: Translated, now: datetime
) -> list[object]:
    """Each craft it has practiced, and each of its own not yet tried: how many goes,
    its level and whether it is rusty, since when it is its own or set aside, its
    latest note on it, and what it has worked out about it, hazy tips marked."""
    words = context.words
    crafts = Crafts(conn, context.town)
    own = {craft.name: craft for craft in crafts.own()}
    aside = {craft.name: craft for craft in crafts.set_aside()}
    standings = Practice(conn).standings()
    know_how = KnowHow(conn)
    hazy = words.say("self.practice.hazy")
    items: list[object] = []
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
        items.append(
            {
                "said": written(said, craft),
                "status": status,
                "note": written(said, latest[0].text) if latest else None,
                "tips": [
                    {
                        "said": written(said, tip.text),
                        "hazy": hazy if tip.hazy else None,
                    }
                    for tip in know_how.tips(craft)
                ],
            }
        )
    return items


def _asking(
    conn: sqlite3.Connection, context: PageContext, said: Translated
) -> list[object] | None:
    """Its ask to learn a craft, if one is waiting for an answer, in parts: with a
    link to answer it, for the owner; asking the owner, by name, for a visitor."""
    waiting = Crafts(conn, context.town).waiting()
    if waiting is None:
        return None
    words = context.words
    craft = {"said": written(said, waiting.name)}
    if context.visitor:
        keeper = context.names.keeper
        return words.parts("self.asking_keeper", craft=craft, keeper=keeper)
    link = {"link": {"href": "/note", "text": words.say("self.asking_link")}}
    return words.parts("self.asking", craft=craft, link=link)


def _spending(context: PageContext, conn: sqlite3.Connection) -> Data:
    """What the real day has cost so far, and translating's share of it, of the
    most it may, when the allowance is known (see budget)."""
    words = context.words
    budget = Budget(conn, real_clock(context.clock), context.allowance or 0.0)
    spent = f"${budget.spent_today():.2f}"
    translating = None
    if context.allowance is not None:
        spent = words.say(
            "self.spent_of", spent=spent, allowance=f"${context.allowance:.2f}"
        )
        translating = words.say(
            "self.translating",
            spent=f"${budget.translating_today():.2f}",
            ceiling=f"${budget.translating_ceiling():.2f}",
        )
    return {
        "heading": words.say("self.spending"),
        "spent": words.say("self.spent", count=budget.calls_today(), spent=spent),
        "translating": translating,
    }


# --- Its days -------------------------------------------------------------------


def _days(
    context: PageContext,
    conn: sqlite3.Connection,
    said: Translated,
    now: datetime,
    thoughts: bool,
) -> Data:
    words, name = context.words, context.names.name
    nights = Nights(conn).recent(NIGHTS_SHOWN + 1)
    last = nights[-1] if nights else None
    looked_back = last is not None and bool(last.summary)
    return {
        "lastNight": {
            "heading": words.say("days.last_night", name=name),
            "day": day_label(words, day_of(last.day)) if looked_back else None,
            "said": written(said, last.summary) if looked_back else None,
            "nothing": words.say("days.not_looked_back", name=name),
        },
        "week": _listed(
            words.say("days.days_before", name=name),
            [
                {
                    "day": day_label(words, day_of(night.day)),
                    "said": written(said, night.summary),
                }
                for night in reversed(nights[:-1])
                if night.summary
            ],
            words.say("days.nothing"),
        ),
        "diary": _listed(
            words.say("days.diary", name=name),
            _diary_today(context, said, now),
            words.say("days.nothing_written"),
        ),
        "thoughts": _day_thoughts(context, conn, said, now, thoughts),
        "finds": _listed(
            words.say("days.found", name=name),
            _kept_finds(context, conn, said),
            words.say("days.nothing_kept"),
        ),
        "closed": _listed(
            words.say("days.closed", name=name),
            [
                {
                    "day": _day_label(words, thread.closed_at),
                    "outcome": (
                        words.say(f"days.outcomes.{thread.outcome}")
                        if thread.outcome
                        else ""
                    ),
                    "said": written(said, thread.text),
                }
                for thread in Threads(conn).closed(CLOSED_SHOWN)
                if thread.closed_at is not None
            ],
            words.say("days.nothing_closed"),
        ),
        "board": _listed(
            words.say("days.board", name=name),
            _board(words, said, conn),
            words.say("days.nothing_pinned"),
        ),
    }


def _diary_today(context: PageContext, said: Translated, now: datetime) -> list[object]:
    """Today's diary entries, newest first, each with its town time, and when it was
    really written, if the diary knows."""
    if context.diary is None:
        return []
    words = context.words
    return [
        {
            "at": town_moment(words, entry.at, context.clock),
            "written": (
                None
                if entry.written is None
                else words.say("days.written", when=real_when(words, entry.written))
            ),
            "said": written(said, entry.text),
        }
        for entry in reversed(context.diary.entries_on(reflection_day(now)))
    ]


def _day_thoughts(
    context: PageContext,
    conn: sqlite3.Connection,
    said: Translated,
    now: datetime,
    shown: bool,
) -> Data:
    """How many thoughts it has had today, and, when `shown`, all of them, newest
    first: there can be a few hundred, so they are only sent when asked for."""
    words = context.words
    start, end = reflection_span(reflection_day(now))
    thoughts = Thoughts(conn)
    count = thoughts.count_between(start, end)
    items = None
    if shown:
        between = reversed(thoughts.between(start, end))
        items = [_thought(context, said, thought) for thought in between]
    return {
        "heading": words.say("days.thoughts", name=context.names.name),
        "count": count,
        "nothing": words.say("days.no_thoughts"),
        "show": words.say("days.show_thoughts", count=count),
        "hide": words.say("days.hide_thoughts"),
        "items": items,
    }


def _kept_finds(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> list[object]:
    """What it found and kept, newest first, and where it found each."""
    words, items = context.words, []
    for found in list(reversed(Finds(conn, ()).kept()))[:FINDS_SHOWN]:
        thing = find_name(context, found, said)
        where = context.town_words.where(found.place)
        shown = words.say("days.found_at", name=thing, where=where) if where else thing
        items.append({"day": _day_label(words, found.at), "text": shown})
    return items


def _board(words: Words, said: Translated, conn: sqlite3.Connection) -> list[object]:
    """What is pinned on the noticeboard, each with its kind, and whether a note
    answered it."""
    answered = words.say("cards.board.answered")
    return [
        {
            "kind": pin.kind,
            "kindShown": words.say(f"cards.board.kinds.{pin.kind}"),
            "said": written(said, pin.text),
            "answered": answered if pin.answered_at else None,
        }
        for pin in Board(conn).pinned()
    ]


# --- Memories -------------------------------------------------------------------


def _memories(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    words, memory = context.words, Memory(conn)
    kept = memory.strongest(now, KEPT_SHOWN, kept=True)
    recent = memory.strongest(now, RECENT_SHOWN)
    return {
        "kept": _listed(
            words.say("memories.kept"),
            [_memory(context, said, m) for m in kept],
            words.say("memories.nothing_kept"),
        ),
        "strongest": _listed(
            words.say("memories.strongest"),
            [_memory(context, said, m) for m in recent],
            words.say("memories.no_memories"),
        ),
    }


def _memory(context: PageContext, said: Translated, memory: StoredMemory) -> Data:
    """A memory at the last time it happened, how strong it is, with how often it
    has happened and how it felt, if strongly, and the few words it is half
    remembered as, if it is."""
    words = context.words
    notes = (
        [words.say("memories.times", count=memory.times)] if memory.times > 1 else []
    )
    felt = feeling(memory.mood)
    if felt is not None:
        notes.append(words.say(f"memories.felt.{felt}"))
    when = {"time": town_moment(words, memory.at, context.clock)}
    return {
        # How strong it is, as a soft hint; the number itself is the owner's alone.
        "hint": words.say(f"memories.{vividness(memory)}"),
        "strength": None if context.visitor else f"{memory.strength:.2f}",
        "parts": words.parts(
            "memories.item", when=when, text={"said": written(said, memory.text)}
        ),
        "notes": words.say("memories.separator").join(notes) or None,
        "gist": (
            words.say("memories.half_remembered", gist=said.text(memory.gist))
            if memory.gist
            else None
        ),
    }
