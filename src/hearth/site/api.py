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
(see Words.parts).
"""

import html
import sqlite3
from datetime import datetime

from hearth.remembering.thoughts import Thought, Thoughts
from hearth.site.language import ENGLISH, LANGUAGES
from hearth.site.pages import (
    THOUGHTS_SHOWN,
    PageContext,
    chose_words,
    connect_read_only,
    feed_rows,
    held_count,
    holding_words,
    made_by_words,
    menu_links,
    subtitle,
    what_it_is_told,
)
from hearth.site.translated import Translated
from hearth.site.when import real_when, town_when
from hearth.site.words import Words
from hearth.storage import parse_db_time
from hearth.town.clock import Clock, real_clock, real_time, to_local


def frame(context: PageContext) -> dict[str, object]:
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


def details(context: PageContext) -> dict[str, object]:
    """The Details page: what the resident is told (the owner's alone, so None in
    the public view), its latest thoughts and what it is holding, its feed, and
    when this was made."""
    words, now = context.words, context.clock.now()
    conn = connect_read_only(context.database)
    try:
        said = Translated(conn, context.language)
        thoughts = Thoughts(conn).latest(THOUGHTS_SHOWN)
        return {
            "updated": updated(context),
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
    finally:
        conn.close()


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


def _told(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> dict[str, object]:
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


def _thought(
    context: PageContext, said: Translated, thought: Thought
) -> dict[str, object]:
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


def _feed_line(
    context: PageContext, said: Translated, row: sqlite3.Row
) -> dict[str, object]:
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
