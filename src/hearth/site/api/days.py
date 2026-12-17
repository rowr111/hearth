"""The Its days page: last night's look back, the days before in brief, today's
diary and thoughts, what it made today, its collection, the threads it closed, and
the noticeboard. What it made is listed by title; writing's text and a tune's
notes are asked for when opened or played."""

import sqlite3
from datetime import datetime

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.making.works import Works
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thoughts
from hearth.resident.threads import Threads
from hearth.site.api.shared import (
    Data,
    collection,
    diary_today,
    found_words,
    listed,
    page,
    painted_work,
    pin_item,
    played_work,
    thought,
    tune_words,
    works_words,
    written,
    written_work,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.site.when import day_label, day_label_of
from hearth.site.words import Words
from hearth.town.clock import day_of, reflection_day, today_span

CLOSED_SHOWN = 10
FINDS_SHOWN = 20
NIGHTS_SHOWN = 7


def days(context: PageContext, thoughts: bool = False) -> Data:
    """The Its days page, with all of today's thoughts if `thoughts`."""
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
            **tune_words(words),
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
                    "day": day_label_of(words, thread.closed_at),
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
    """How many thoughts it had today, and all of them if `shown`: there can be a
    few hundred, so they are sent only when asked for."""
    words = context.words
    start, end = today_span(now)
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
    """What it wrote today, newest first."""
    works = Works(conn)
    return [
        written_work(
            context,
            said,
            work,
            works.serial(work.serial) if work.serial is not None else None,
        )
        for work in reversed(works.made_on(reflection_day(now)))
    ]


def _paintings_today(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> list[object]:
    """What it painted today, newest first."""
    return [
        painted_work(context, said, work)
        for work in reversed(Works(conn).painted_on(reflection_day(now)))
    ]


def _tunes_today(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> list[object]:
    """What it made up or reworked today, newest first, with earlier versions."""
    works = Works(conn)
    return [
        played_work(context, said, work, works.versions(work))
        for work in reversed(works.played_on(reflection_day(now)))
    ]


def _kept_finds(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> list[object]:
    """What is in its collection, latest in first, with the day each went in."""
    known = People(conn).known(context.names.keeper)
    return [
        {
            "day": day_label_of(context.words, kept.at),
            "text": found_words(context, kept.found, said, known, kept.mended, "days"),
        }
        for kept in collection(conn)[:FINDS_SHOWN]
    ]


def _board(words: Words, said: Translated, conn: sqlite3.Connection) -> list[object]:
    """What is pinned on the noticeboard."""
    answered = Letters(conn).answered_pins()
    return [pin_item(words, said, pin, answered) for pin in Board(conn).pinned()]
