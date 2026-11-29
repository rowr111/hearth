"""How the pages write times and days, in the page's language (see words).

There are two clocks. The town keeps its own, faster time, and everything in the
resident's world (what it did, thought, noticed, wrote and kept) is told in it, in
full with the town's year and day: "Year 1, Day 3, 9:40 AM". What crosses from the
reader's world (letters either way and when they were read, when the page was
made, the diary's note of when it was really written) is told in real time, in
full, as a browser would write it in the page's language: "Sun, Nov 29, 2026,
2:05 PM". Nothing is told relative to now. A town time carries the real moment it was, in its tooltip,
so the two can always be lined up.

Dates and times are written with Babel, from the same Unicode locale data browsers
use, in hearth's own time zone. The town's days and the parts of the day are
counted by clock, as the resident counts them, so the pages and the resident
always agree; only their words come from the wording files.
"""

import html
from datetime import datetime

from babel.dates import format_skeleton, format_time, get_datetime_format

from hearth.site.language import LANGUAGES
from hearth.site.words import Words
from hearth.town.clock import (
    Clock,
    day_number,
    part_of_day,
    real_time,
    to_local,
    year_and_day,
)

# A date in full, as Unicode's locale data names the pattern: the year, the month
# shortened, the weekday shortened, and the day ("Sun, Nov 29, 2026").
DATE_IN_FULL = "yMMMEd"


def real_when(words: Words, moment: datetime, seconds: bool = False) -> str:
    """A real moment in full, as a browser would write it in the page's language:
    its weekday, date, month and year, and its time, with its seconds if
    `seconds`."""
    local, locale = to_local(moment), _locale(words)
    day = format_skeleton(DATE_IN_FULL, local, locale=locale)
    clock = format_time(local, "medium" if seconds else "short", locale=locale)
    return get_datetime_format("medium", locale=locale).format(clock, day)


def real_time_html(words: Words, moment: datetime) -> str:
    """A real moment in full (see real_when), as a <time> with the moment in it."""
    shown = html.escape(real_when(words, moment))
    return f'<time datetime="{to_local(moment).isoformat()}">{shown}</time>'


def town_when(words: Words, moment: datetime) -> str:
    """A town moment in full, with the town's year and day: "Year 1, Day 3,
    9:40 AM"."""
    year, day = year_and_day(day_number(moment))
    return words.say("time.town", year=year, day=day, time=town_clock(words, moment))


def town_clock(words: Words, moment: datetime) -> str:
    """Only the time of day of a town moment, where its day goes without saying (as
    when something ends the day it began): "10:00 AM"."""
    return format_time(to_local(moment), "short", locale=_locale(words))


def town_time(
    words: Words, moment: datetime, clock: Clock, time_only: bool = False
) -> str:
    """A town moment in full (see town_when), or only its time of day if
    `time_only`, as a <time> carrying the real moment it was, `clock` being the
    town's: for machines in its datetime, and for the reader in its tooltip."""
    real = real_time(clock, moment)
    tooltip = html.escape(words.say("time.real", when=real_when(words, real)))
    shown = town_clock(words, moment) if time_only else town_when(words, moment)
    return (
        f'<time datetime="{to_local(real).isoformat()}" title="{tooltip}">'
        f"{html.escape(shown)}</time>"
    )


def day_label(words: Words, day: int) -> str:
    """One of the town's days, by its number, as a label: "Year 1, Day 3"."""
    year, in_year = year_and_day(day)
    return words.say("time.day", year=year, day=in_year)


def day_in_sentence(words: Words, day: int) -> str:
    """One of the town's days, by its number, within a sentence: "since day 3 of
    year 1"."""
    year, in_year = year_and_day(day)
    return words.say("time.day_in_sentence", year=year, day=in_year)


def part_words(words: Words, moment: datetime) -> str:
    """The part of the day a town moment falls in: "morning"."""
    return words.say(f"time.parts.{part_of_day(to_local(moment))}")


def _locale(words: Words) -> str:
    return LANGUAGES[words.language].locale
