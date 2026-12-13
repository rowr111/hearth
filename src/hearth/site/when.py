"""How the pages write times and days, in the page's language (see words).

There are two clocks. The town keeps its own, faster time, and everything in the
resident's world (what it did, thought, noticed, wrote and kept) is told in it, in
full with the town's year and day: "Year 1, Day 3, 9:40 AM". What crosses from the
reader's world (letters either way and when they were read, when the page was
made, the diary's note of when it was really written) is told in real time, in
full, as a browser would write it in the page's language: "Sun, Nov 29, 2026,
2:05 PM". Nothing is told relative to now, but for when a friend can write again,
told to them in hours ("in about 4 hours"), as they may live in another time zone
than hearth's. A town time carries the real moment it was, in its tooltip, so the
two can always be lined up.

Dates and times are written with Babel, from the same Unicode locale data browsers
use, in hearth's own time zone. The town's days and the parts of the day are
counted by clock, as the resident counts them, so the pages and the resident
always agree; only their words come from the wording files.
"""

import math
from datetime import datetime, timedelta

from babel.dates import format_date, format_skeleton, format_time, get_datetime_format

from hearth.languages import LANGUAGES
from hearth.site.words import Words
from hearth.town.clock import day_number, part_of_day, to_local, year_and_day

# A date in full, as Unicode's locale data names the pattern: the year, the month
# shortened, the weekday shortened, and the day ("Sun, Nov 29, 2026"); a month of a
# year, the month in full ("November 2026"); and a year alone ("2026").
DATE_IN_FULL = "yMMMEd"
MONTH_OF_YEAR = "yMMMM"
YEAR = "y"
# A month's name in full, standing alone, as a pattern ("November"): the locale data
# has no pattern by that name to ask for.
MONTH_NAME = "LLLL"


def real_when(words: Words, moment: datetime, seconds: bool = False) -> str:
    """A real moment in full, as a browser would write it in the page's language:
    its weekday, date, month and year, and its time, with its seconds if
    `seconds`."""
    local, locale = to_local(moment), _locale(words)
    day = format_skeleton(DATE_IN_FULL, local, locale=locale)
    clock = format_time(local, "medium" if seconds else "short", locale=locale)
    return get_datetime_format("medium", locale=locale).format(clock, day)


def real_month(words: Words, moment: datetime) -> str:
    """The real month a real moment was in, with its year, as a browser would write
    it in the page's language ("November 2026")."""
    return format_skeleton(MONTH_OF_YEAR, to_local(moment), locale=_locale(words))


def real_year(words: Words, moment: datetime) -> str:
    """The real year a real moment was in, as a browser would write it in the page's
    language ("2026")."""
    return format_skeleton(YEAR, to_local(moment), locale=_locale(words))


def real_month_name(words: Words, moment: datetime) -> str:
    """The real month a real moment was in, by name alone, as a browser would write
    it in the page's language ("November")."""
    return format_date(to_local(moment), MONTH_NAME, locale=_locale(words))


def real_in(words: Words, moment: datetime, now: datetime) -> str:
    """How long from the real `now` until the real `moment`, in hours, for a reader
    who may live in another time zone: "in less than an hour", or "in about 4
    hours", to the nearest hour (a half hour up)."""
    hours = math.floor((moment - now) / timedelta(hours=1) + 0.5)
    if hours < 1:
        return words.say("time.in_under_an_hour")
    return words.say("time.in_hours", count=hours)


def town_when(words: Words, moment: datetime) -> str:
    """A town moment in full, with the town's year and day: "Year 1, Day 3,
    9:40 AM"."""
    year, day = year_and_day(day_number(moment))
    return words.say("time.town", year=year, day=day, time=town_clock(words, moment))


def town_clock(words: Words, moment: datetime) -> str:
    """Only the time of day of a town moment, where its day goes without saying (as
    when something ends the day it began): "10:00 AM"."""
    return format_time(to_local(moment), "short", locale=_locale(words))


def day_label(words: Words, day: int) -> str:
    """One of the town's days, by its number, as a label: "Year 1, Day 3"."""
    year, in_year = year_and_day(day)
    return words.say("time.day", year=year, day=in_year)


def day_label_of(words: Words, moment: datetime) -> str:
    """The town's day a moment fell on, as a label: "Year 1, Day 3"."""
    return day_label(words, day_number(moment))


def day_in_sentence(words: Words, day: int) -> str:
    """One of the town's days, by its number, within a sentence: "since day 3 of
    year 1"."""
    year, in_year = year_and_day(day)
    return words.say("time.day_in_sentence", year=year, day=in_year)


def day_in_sentence_of(words: Words, moment: datetime) -> str:
    """The town's day a moment fell on, within a sentence: "since day 3 of year
    1"."""
    return day_in_sentence(words, day_number(moment))


def part_words(words: Words, moment: datetime) -> str:
    """The part of the day a town moment falls in: "morning"."""
    return words.say(f"time.parts.{part_of_day(moment)}")


def _locale(words: Words) -> str:
    return LANGUAGES[words.language].locale
