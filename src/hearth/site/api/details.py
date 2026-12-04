"""The Details page: what the resident is told (the owner's alone, since it would
help anyone writing a note to steer it), its latest thoughts and what it is holding,
and its feed."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from hearth.languages import ENGLISH
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.making.works import MUSIC, PAINTING, Works
from hearth.reading.books import Shelf
from hearth.remembering.lookups import Lookups, what_to_look_up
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
from hearth.situation import (
    conditions_now,
    had_enough,
    place_notices,
    stale_on,
    to_look_up,
)
from hearth.state import load_state
from hearth.storage import load_state_value, parse_db_time
from hearth.thinking.budget import WRITING_SHARE, Budget
from hearth.town.chores import Chores
from hearth.town.clock import real_clock, real_time, reflection_day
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
        "told": None if context.visitor else _told(context, conn, said, now),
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
                room_to_write=Works(conn).room_today(now),
                has_works=bool(Works(conn).latest(1)),
                room_to_read=(
                    context.books_folder is not None
                    and Shelf(conn, context.books, context.books_folder).room_to_read(
                        now
                    )
                ),
                room_to_paint=(
                    Works(conn).room_to_paint(
                        now, lambda moment: real_time(context.clock, moment)
                    )
                    and _big_model_allowed(conn, context)
                ),
                room_to_play=(
                    Works(conn).room_to_play(
                        now, lambda moment: real_time(context.clock, moment)
                    )
                    and _big_model_allowed(conn, context)
                ),
                paintings_hung=bool(Works(conn).shown(PAINTING)),
                tunes_in_jukebox=bool(Works(conn).shown(MUSIC)),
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
                Mending(conn),
            ),
        )
        observation = world.observe().render()
        feelings = needs.describe()
    told = None if context.language == ENGLISH else load_state_value(conn, TOLD)
    if told is None:
        return Told(observation, feelings)
    return Told(told["observation"], told["feelings"], parse_db_time(told["at"]))


def _big_model_allowed(conn: sqlite3.Connection, context: PageContext) -> bool:
    """Whether the big model, which paints and makes up tunes, is still within the
    day's allowance, as the loop's painter and composer ask (see thinking.painting
    and thinking.composing): always, when the allowance is not known."""
    if context.allowance is None:
        return True
    spent = Budget(conn, real_clock(context.clock), context.allowance).spent_today()
    return spent < context.allowance * WRITING_SHARE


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
