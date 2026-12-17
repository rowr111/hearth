"""The Details page: what the resident is told (the owner's alone, since it would
help anyone writing a note to steer it), its latest thoughts and what it is holding,
and its feed."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from hearth.languages import ENGLISH
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.making.works import Works
from hearth.reading.books import Shelf
from hearth.records import Records
from hearth.remembering.lookups import Lookups
from hearth.remembering.thoughts import Thoughts
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.threads import Threads
from hearth.site.api.shared import (
    Data,
    feed_line,
    found_words,
    known_weather,
    newest_feed,
    page,
    thought,
    town_moment,
    written,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.situation import Situation
from hearth.state import load_state
from hearth.storage import load_state_value, parse_db_time
from hearth.town.chores import Chores
from hearth.town.clock import real_clock
from hearth.town.finds import Finds
from hearth.town.mending import Mending
from hearth.town.world import World
from hearth.translations import TOLD

THOUGHTS_SHOWN = 10


def details(context: PageContext) -> Data:
    """The Details page: what the resident is told (the owner's alone, so None in
    the public view), its latest thoughts and what it is holding, its feed, and
    when this was made."""
    return page(context, _details)


def _details(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    words = context.words
    thoughts = Thoughts(conn).latest(THOUGHTS_SHOWN)
    return {
        "told": None if context.visitor else _told(context, conn, said),
        "thinking": {
            "heading": words.say("details.thinking"),
            "thoughts": [thought(context, said, t) for t in thoughts],
            "nothing": words.say("thoughts.nothing"),
            "holding": holding_words(context, conn),
        },
        "feed": {
            "heading": words.say("details.feed"),
            "lines": [feed_line(context, said, e) for e in newest_feed(conn)],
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


def what_it_is_told(context: PageContext, conn: sqlite3.Connection) -> Told:
    """What the resident is told (see Told), in the page's language."""
    told = None if context.language == ENGLISH else load_state_value(conn, TOLD)
    if told is not None:
        return Told(told["observation"], told["feelings"], parse_db_time(told["at"]))
    world_state, needs = load_state(conn, context.town)
    if world_state is None or needs is None:
        return Told(context.words.say("panels.waking", name=context.names.name), "")
    weather = known_weather(conn, real_clock(context.clock).now())
    # Built as the loop builds its own, so it is told the same here.
    town = context.town
    books = context.books_folder
    situation = Situation(
        town,
        context.clock,
        Records(
            letters=Letters(conn),
            board=Board(conn),
            finds=Finds(conn, ()),
            works=Works(conn),
            mending=Mending(conn),
            crafts=Crafts(conn, town),
            chores=Chores(conn, town),
            shelf=Shelf(conn, context.books, books) if books is not None else None,
            lookups=Lookups(conn),
            threads=Threads(conn),
            interests=Interests(conn),
            growth=Growth(conn),
            diary=context.diary,
        ),
        able=context.able,
        weather=lambda: weather,
        needs=needs,
    )
    world = World(town, context.clock, world_state, situation)
    return Told(world.observe().render(), needs.describe())


def holding_words(context: PageContext, conn: sqlite3.Connection) -> str | None:
    """What it is holding, and where it found it, or who gave it, in a sentence;
    or None if it is holding nothing."""
    held = Finds(conn, ()).held()
    if held is None:
        return None
    known = People(conn).known(context.names.keeper)
    what = found_words(context, held, Translated(conn, context.language), known)
    return context.words.say("found.holding", what=what)


def _told(context: PageContext, conn: sqlite3.Connection, said: Translated) -> Data:
    """What the resident is told, word for word (see Told): in another language
    than English, line by line, with when it was told it."""
    words = context.words
    told = what_it_is_told(context, conn)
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
