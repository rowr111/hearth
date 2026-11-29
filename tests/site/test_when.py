from datetime import UTC, datetime, timedelta

import pytest

from hearth.site.when import (
    day_in_sentence,
    day_label,
    part_words,
    real_time_html,
    real_when,
    town_clock,
    town_time,
    town_when,
)
from hearth.site.words import load_words
from hearth.town.clock import (
    ManualClock,
    TownClock,
    day_number,
    to_local,
    year_and_day,
)

WORDS = load_words()
ENGLISH, JAPANESE = WORDS["en"], WORDS["ja"]
# A Sunday afternoon, in this machine's own time zone.
SUNDAY = datetime(2026, 11, 29, 14, 5, 2).astimezone()
# The space Unicode's locale data puts before AM and PM: one that never breaks.
NARROW = chr(0x202F)
# Japanese, as the pages write it: year, month, day, Sunday, and "day" (of the town).
YEAR, MONTH, DATE, SUN = chr(0x5E74), chr(0x6708), chr(0x65E5), chr(0x65E5)
NTH_DAY = chr(0x65E5) + chr(0x76EE)
# And the town's "year", and "of", joining a day to its year in a sentence.
NTH_YEAR = chr(0x5E74) + chr(0x76EE)
OF = chr(0x306E)


def test_a_real_moment_is_written_in_full_as_a_browser_would_in_each_language():
    assert real_when(ENGLISH, SUNDAY) == f"Sun, Nov 29, 2026, 2:05{NARROW}PM"
    assert real_when(JAPANESE, SUNDAY) == f"2026{YEAR}11{MONTH}29{DATE}({SUN}) 14:05"


def test_a_real_moment_can_be_written_to_the_second():
    assert real_when(ENGLISH, SUNDAY, seconds=True) == (
        f"Sun, Nov 29, 2026, 2:05:02{NARROW}PM"
    )
    assert real_when(JAPANESE, SUNDAY, seconds=True).endswith(" 14:05:02")


def test_a_real_moment_is_written_in_this_machine_s_time_zone():
    assert real_when(ENGLISH, SUNDAY.astimezone(UTC)) == real_when(ENGLISH, SUNDAY)


def test_a_real_moment_as_html_says_when_it_was_for_machines_too():
    assert real_time_html(ENGLISH, SUNDAY) == (
        f'<time datetime="{SUNDAY.isoformat()}">Sun, Nov 29, 2026, 2:05{NARROW}PM</time>'
    )


def test_a_town_moment_is_written_in_full_with_the_town_s_year_and_day():
    year, day = year_and_day(day_number(SUNDAY))
    assert town_when(ENGLISH, SUNDAY) == f"Year {year}, Day {day}, 2:05{NARROW}PM"
    assert town_when(JAPANESE, SUNDAY) == f"{year}{NTH_YEAR} {day}{NTH_DAY} 14:05"
    assert town_clock(ENGLISH, SUNDAY) == f"2:05{NARROW}PM"


def test_a_town_moment_carries_the_real_moment_it_was():
    real = ManualClock(datetime(2026, 11, 28, 3, tzinfo=UTC))
    town = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=2))
    moment = town.now()
    shown = town_time(ENGLISH, moment, town)
    real_moment = to_local(real.now())
    assert shown.startswith(f'<time datetime="{real_moment.isoformat()}" ')
    assert f'title="{real_when(ENGLISH, real_moment)} (real time)"' in shown
    assert shown.endswith(f">{town_when(ENGLISH, moment)}</time>")
    # The town ran four times as fast: its moment is not the real one.
    assert town_when(ENGLISH, moment) != town_when(ENGLISH, real_moment)


def test_a_town_moment_can_be_only_its_time_of_day():
    shown = town_time(ENGLISH, SUNDAY, ManualClock(SUNDAY), time_only=True)
    assert shown.endswith(f">2:05{NARROW}PM</time>")


def test_the_town_s_days_are_named_as_labels_and_within_sentences():
    assert day_label(ENGLISH, 3) == "Year 1, Day 3"
    assert day_in_sentence(ENGLISH, 3) == "day 3 of year 1"
    assert day_label(ENGLISH, 400) == "Year 2, Day 35"
    assert day_in_sentence(ENGLISH, 400) == "day 35 of year 2"
    assert day_label(JAPANESE, 3) == f"1{NTH_YEAR} 3{NTH_DAY}"
    assert day_in_sentence(JAPANESE, 3) == f"1{NTH_YEAR}{OF}3{NTH_DAY}"


@pytest.mark.parametrize(
    ("hour", "part"),
    [
        (2, "night"),
        (6, "early morning"),
        (9, "morning"),
        (15, "afternoon"),
        (19, "evening"),
    ],
)
def test_the_part_of_the_day_is_named_as_the_resident_counts_it(hour, part):
    moment = datetime(2026, 11, 29, hour).astimezone()
    assert part_words(ENGLISH, moment) == part
    assert part_words(JAPANESE, moment) == JAPANESE.say(f"time.parts.{part}")
