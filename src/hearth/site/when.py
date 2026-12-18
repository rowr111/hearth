"""How the pages write times and days in the page's language. The resident's world is
told in town time ("Year 1, Day 3, 9:40 AM"); what crosses from the reader's world in
real time, written by Babel as a browser would ("Sun, Nov 29, 2026, 2:05 PM").
"""

import math
from datetime import datetime, timedelta

from babel.dates import format_date, format_skeleton, format_time, get_datetime_format

from hearth.languages import LANGUAGES
from hearth.site.words import Words
from hearth.town.clock import day_number, part_of_day, to_local, year_and_day

# Unicode skeletons: a date in full ("Sun, Nov 29, 2026"), a month of a year
# ("November 2026") and a year ("2026").
DATE_IN_FULL = "yMMMEd"
MONTH_OF_YEAR = "yMMMM"
YEAR = "y"
# A month's name in full, standing alone, as a pattern ("November"): the locale data
# has no pattern by that name to ask for.
MONTH_NAME = "LLLL"


def real_when(words: Words, moment: datetime, seconds: bool = False) -> str:
    """A real moment in full, as a browser writes it, with seconds if `seconds`."""
    local, locale = to_local(moment), _locale(words)
    day = format_skeleton(DATE_IN_FULL, local, locale=locale)
    clock = format_time(local, "medium" if seconds else "short", locale=locale)
    return get_datetime_format("medium", locale=locale).format(clock, day)


def real_month(words: Words, moment: datetime) -> str:
    """The real month and year of `moment` ("November 2026")."""
    return format_skeleton(MONTH_OF_YEAR, to_local(moment), locale=_locale(words))


def real_year(words: Words, moment: datetime) -> str:
    """The real year of `moment` ("2026")."""
    return format_skeleton(YEAR, to_local(moment), locale=_locale(words))


def real_month_name(words: Words, moment: datetime) -> str:
    """The real month of `moment`, by name alone ("November")."""
    return format_date(to_local(moment), MONTH_NAME, locale=_locale(words))


def real_in(words: Words, moment: datetime, now: datetime) -> str:
    """How long until the real `moment`, in hours to the nearest ("in about 4 hours"),
    as the reader may live in another time zone."""
    hours = math.floor((moment - now) / timedelta(hours=1) + 0.5)
    if hours < 1:
        return words.say("time.in_under_an_hour")
    return words.say("time.in_hours", count=hours)


def town_when(words: Words, moment: datetime) -> str:
    """A town moment in full: "Year 1, Day 3, 9:40 AM"."""
    year, day = year_and_day(day_number(moment))
    return words.say("time.town", year=year, day=day, time=town_clock(words, moment))


def town_clock(words: Words, moment: datetime) -> str:
    """A town moment's time alone, where its day goes without saying: "10:00 AM"."""
    return format_time(to_local(moment), "short", locale=_locale(words))


def day_label(words: Words, day: int) -> str:
    """One of the town's days, by its number, as a label: "Year 1, Day 3"."""
    year, in_year = year_and_day(day)
    return words.say("time.day", year=year, day=in_year)


def day_label_of(words: Words, moment: datetime) -> str:
    """The town's day a moment fell on, as a label: "Year 1, Day 3"."""
    return day_label(words, day_number(moment))


def day_in_sentence(words: Words, day: int) -> str:
    """One of the town's days within a sentence: "since day 3 of year 1"."""
    year, in_year = year_and_day(day)
    return words.say("time.day_in_sentence", year=year, day=in_year)


def day_in_sentence_of(words: Words, moment: datetime) -> str:
    """The town's day of `moment` within a sentence: "since day 3 of year 1"."""
    return day_in_sentence(words, day_number(moment))


def part_words(words: Words, moment: datetime) -> str:
    """The part of the day a town moment falls in: "morning"."""
    return words.say(f"time.parts.{part_of_day(moment)}")


def _locale(words: Words) -> str:
    return LANGUAGES[words.language].locale
