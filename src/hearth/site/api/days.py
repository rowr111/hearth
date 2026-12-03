"""The Its days page: last night's look back, the days before in brief, today's
diary and today's thoughts (only when asked for, since there can be a few hundred),
what it wrote, painted and made up at the keyboard of its own today, what it found
and kept or mended (its collection), the threads it closed, and the noticeboard.

What it wrote shows by title alone, each opening whole on the page (in a popup),
with every part of its serial, for a part of one, to go back and forth through;
what it painted by title too, each opening large in a popup; and what it made up at
the keyboard by title, each with a button that plays it, in the browser, a tune it
reworked with its earlier versions under it, to play too."""

import sqlite3
from datetime import datetime

from hearth.mail.board import Board
from hearth.making.works import Works
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thoughts
from hearth.resident.threads import Threads
from hearth.site.api.shared import (
    Data,
    collection,
    diary_today,
    find_name,
    label_day,
    listed,
    page,
    painted_work,
    played_work,
    thought,
    works_words,
    written,
    written_work,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.site.when import day_label
from hearth.site.words import Words
from hearth.town.clock import day_of, reflection_day, reflection_span

CLOSED_SHOWN = 10
FINDS_SHOWN = 20
NIGHTS_SHOWN = 7


def days(context: PageContext, thoughts: bool = False) -> Data:
    """The Its days page (see the top), with all of today's thoughts if
    `thoughts`, and when this was made."""
    return page(
        context,
        lambda context, conn, said, now: _days(context, conn, said, now, thoughts),
    )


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
        "week": listed(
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
        "diary": listed(
            words.say("days.diary", name=name),
            diary_today(context, said, now),
            words.say("days.nothing_written"),
        ),
        "thoughts": _day_thoughts(context, conn, said, now, thoughts),
        "works": {
            **listed(
                words.say("days.works"),
                _works_today(context, conn, said, now),
                words.say("days.no_works"),
            ),
            **works_words(words),
        },
        "paintings": {
            **listed(
                words.say("days.paintings"),
                _paintings_today(context, conn, said, now),
                words.say("days.no_paintings"),
            ),
            "close": words.say("works.close"),
        },
        "tunes": {
            **listed(
                words.say("days.tunes"),
                _tunes_today(context, conn, said, now),
                words.say("days.no_tunes"),
            ),
            "play": words.say("tunes.play"),
            "stop": words.say("tunes.stop"),
        },
        "finds": listed(
            words.say("days.found", name=name),
            _kept_finds(context, conn, said),
            words.say("days.nothing_kept"),
        ),
        "closed": listed(
            words.say("days.closed", name=name),
            [
                {
                    "day": label_day(words, thread.closed_at),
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
        "board": listed(
            words.say("days.board", name=name),
            _board(words, said, conn),
            words.say("days.nothing_pinned"),
        ),
    }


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
        items = [thought(context, said, chosen) for chosen in between]
    return {
        "heading": words.say("days.thoughts", name=context.names.name),
        "count": count,
        "nothing": words.say("days.no_thoughts"),
        "show": words.say("days.show_thoughts", count=count),
        "hide": words.say("days.hide_thoughts"),
        "items": items,
    }


def _works_today(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> list[object]:
    """What it wrote of its own today, newest first: each by its title and form,
    with when, and, to read it whole, its parts (every part of its serial, for a
    part of one, or itself alone) and which of them it is (see written_work)."""
    works, items = Works(conn), []
    for work in reversed(works.made_on(reflection_day(now))):
        serial = works.serial(work.serial) if work.serial is not None else None
        parts = works.parts(serial.id) if serial is not None else [work]
        items.append(written_work(context, said, serial, parts, shown=work))
    return items


def _paintings_today(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> list[object]:
    """What it painted today, newest first (see painted_work)."""
    return [
        painted_work(context, said, work)
        for work in reversed(Works(conn).painted_on(reflection_day(now)))
    ]


def _tunes_today(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> list[object]:
    """What it made up or reworked at the keyboard today, newest first, each version
    as it was made, with the versions before it (see played_work)."""
    works = Works(conn)
    return [
        played_work(context, said, work, works.versions(work))
        for work in reversed(works.played_on(reflection_day(now)))
    ]


def _kept_finds(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> list[object]:
    """What is in its collection, what went in latest first, with the day it went
    in, where it found each, and whether it mended it."""
    words, items = context.words, []
    for kept in collection(conn)[:FINDS_SHOWN]:
        thing = find_name(context, kept.found, said)
        where = context.town_words.where(kept.found.place)
        if kept.mended:
            key = "days.mended_at" if where else "days.mended"
        else:
            key = "days.found_at" if where else None
        shown = words.say(key, name=thing, where=where) if key else thing
        items.append({"day": label_day(words, kept.at), "text": shown})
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
