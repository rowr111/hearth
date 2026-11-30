"""What every page's data is made with: the page itself, read from the database
with when it was made; a section that lists things; what was written, marked
English while it has no translation; a town moment with the real moment it was,
and a real moment; the label of the day a moment fell on; and what more than one
page shows: a thought (Details, Its days, the Town page), a line of the feed
(Details, the Town page) and today's diary (Its days, the Town page's diary
card)."""

import sqlite3
from collections.abc import Callable
from datetime import datetime

from hearth.remembering.thoughts import Thought
from hearth.site.language import ENGLISH
from hearth.site.pages import (
    PageContext,
    chose_words,
    connect_read_only,
    made_by_words,
)
from hearth.site.translated import Translated
from hearth.site.when import day_label, real_when, town_clock, town_when
from hearth.site.words import Words
from hearth.storage import parse_db_time
from hearth.town.clock import (
    Clock,
    day_number,
    real_clock,
    real_time,
    reflection_day,
    to_local,
)

type Data = dict[str, object]
type Making = Callable[[PageContext, sqlite3.Connection, Translated, datetime], Data]


def page(context: PageContext, make: Making) -> Data:
    """A page made by `make` from the database, read-only, at the town's now, with
    when it was made."""
    conn = connect_read_only(context.database)
    try:
        said = Translated(conn, context.language)
        made = make(context, conn, said, context.clock.now())
    finally:
        conn.close()
    return {"updated": updated(context), **made}


def updated(context: PageContext) -> str:
    """When this was made, in real time, not the town's, for a page's foot."""
    when = real_when(context.words, real_clock(context.clock).now(), seconds=True)
    return context.words.say("layout.updated", time=when)


def listed(heading: str, items: list[object], nothing: str) -> Data:
    """A section that lists things, under its heading, with what it says when there
    is nothing to list."""
    return {"heading": heading, "items": items, "nothing": nothing}


def written(said: Translated, source: str) -> dict[str, str]:
    """What the resident or the owner wrote, in the page's language as far as the
    translations go (`said`): marked English while it shows as it was written."""
    shown = {"text": said.text(source)}
    if said.marking(source):
        shown["lang"] = ENGLISH
    return shown


def town_moment(
    words: Words, moment: datetime, clock: Clock, time_only: bool = False
) -> dict[str, str]:
    """A town moment in full (see town_when), or only its time of day if
    `time_only`, with the real moment it was, for machines and, in its tooltip,
    for the reader, as town_time gives them."""
    real = real_time(clock, moment)
    return {
        "shown": town_clock(words, moment) if time_only else town_when(words, moment),
        "datetime": to_local(real).isoformat(),
        "title": words.say("time.real", when=real_when(words, real)),
    }


def real_moment(words: Words, moment: datetime) -> dict[str, str]:
    """A real moment in full (see real_when), with the moment for machines, as
    real_time_html gives them: what crosses from the reader's world, as a letter
    does."""
    return {"shown": real_when(words, moment), "datetime": to_local(moment).isoformat()}


def label_day(words: Words, at: datetime) -> str:
    """The town's day a moment fell on, as a label: "Year 1, Day 3"."""
    return day_label(words, day_number(at))


def thought(context: PageContext, said: Translated, chosen: Thought) -> Data:
    """A thought: when and where, what it considered, what it chose and why, and
    which of the minds that follow rules made it, if one did (see thought_item)."""
    words = context.words
    return {
        "at": town_moment(words, chosen.at, context.clock),
        "madeBy": made_by_words(words, chosen),
        "where": context.town_words.where(chosen.place) or None,
        "considered": written(said, chosen.consider),
        "chose": chose_words(context, said, chosen),
        "because": written(said, chosen.because),
    }


def feed_line(context: PageContext, said: Translated, row: sqlite3.Row) -> Data:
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


def diary_today(context: PageContext, said: Translated, now: datetime) -> list[object]:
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
