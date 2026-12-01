"""The Its days page: last night's look back, the days before in brief, today's
diary and today's thoughts (only when asked for, since there can be a few hundred),
what it wrote of its own today, what it found and kept, the threads it closed, and
the noticeboard.

What it wrote shows by title alone, each opening whole on the page (in a popup),
with every part of its serial, for a part of one, to go back and forth through."""

import sqlite3
from datetime import datetime

from hearth.mail.board import Board
from hearth.making.works import Serial, Work, Works
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thoughts
from hearth.resident.threads import Threads
from hearth.site.api.shared import (
    Data,
    diary_today,
    find_name,
    label_day,
    listed,
    page,
    thought,
    town_moment,
    written,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.site.when import day_label
from hearth.site.words import Words
from hearth.town.clock import day_of, reflection_day, reflection_span
from hearth.town.finds import Finds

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
            "close": words.say("works.close"),
            "before": words.say("works.before"),
            "after": words.say("works.after"),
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
    part of one, or itself alone) and which of them it is."""
    works, items = Works(conn), []
    for work in reversed(works.made_on(reflection_day(now))):
        serial = works.serial(work.serial) if work.serial is not None else None
        parts = works.parts(serial.id) if serial is not None else [work]
        items.append(
            {
                "title": written(said, work.title),
                "form": written(said, work.form),
                "at": town_moment(context.words, work.made_at, context.clock),
                "serial": written(said, serial.title) if serial else None,
                "parts": [_part(context.words, said, part, serial) for part in parts],
                "shown": [part.id for part in parts].index(work.id),
            }
        )
    return items


def _part(words: Words, said: Translated, work: Work, serial: Serial | None) -> Data:
    """Something it wrote, whole: its title, which part of its serial it is, if it
    is one, and its text."""
    return {
        "title": written(said, work.title),
        "part": (
            words.say("works.part", part=work.part, serial=said.text(serial.title))
            if serial is not None and work.part is not None
            else None
        ),
        "said": written(said, work.body),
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
        items.append({"day": label_day(words, found.at), "text": shown})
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
