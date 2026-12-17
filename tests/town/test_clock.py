from datetime import UTC, date, datetime, timedelta

import pytest

from hearth.town.clock import (
    PARTS_OF_DAY,
    TOWN_FIRST_DAY,
    YEAR_DAYS,
    ManualClock,
    Pace,
    TownClock,
    a_year_before,
    birthday_text,
    by_the_hour,
    date_of,
    day_number,
    day_of,
    day_start,
    day_text,
    is_night,
    next_dawn,
    paces_from_json,
    paces_to_json,
    part_of_day,
    real_clock,
    real_day,
    real_time,
    reflection_day,
    reflection_span,
    to_local,
    today_span,
    town_moment,
    year_and_day,
    years_here,
)

REAL = datetime(2026, 11, 28, 12, tzinfo=UTC)


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


def test_a_new_town_begins_at_dawn_on_day_1():
    town = TownClock.carry_on(ManualClock(REAL), 4)
    assert to_local(town.now()) == local(2000, 1, 1, 7, 30)
    assert day_number(town.now()) == 1


def test_the_town_runs_at_its_pace():
    real = ManualClock(REAL)
    town = TownClock.carry_on(real, 4)
    start = town.now()
    real.advance(timedelta(hours=6))
    assert town.now() - start == timedelta(days=1)
    assert day_number(town.now()) == 2


def test_town_and_real_moments_turn_into_each_other():
    real = ManualClock(REAL)
    town = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=3, minutes=7))
    assert town.real_of(town.now()) == real.now()
    assert town.town_of(real.now()) == town.now()


def test_a_change_of_pace_carries_on_from_where_the_town_is():
    real = ManualClock(REAL)
    first = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=6))
    then = first.now()
    second = TownClock.carry_on(real, 1, first.paces)
    assert second.now() == then  # no jump
    real.advance(timedelta(hours=1))
    assert second.now() - then == timedelta(hours=1)
    assert second.real_of(then) == REAL + timedelta(hours=6)
    assert second.real_of(first.paces[0].town) == REAL


def test_each_moment_is_turned_by_the_pace_it_fell_in_among_many():
    town, hour = datetime(2000, 1, 1, 7, 30, tzinfo=UTC), timedelta(hours=1)
    clock = TownClock(
        ManualClock(REAL),
        [
            Pace(REAL, town, 4.0),
            Pace(REAL + hour, town + 4 * hour, 2.0),
            # Stopped from REAL + 2 hours, at town + 6 hours.
            Pace(REAL + 3 * hour, town + 6 * hour, 8.0),
            Pace(REAL + 4 * hour, town + 14 * hour, 1.0),
        ],
    )
    for real_moment, town_time in [
        (REAL - hour, town - 4 * hour),  # before the first
        (REAL + hour / 2, town + 2 * hour),
        (REAL + hour, town + 4 * hour),  # as the second begins
        (REAL + 1.5 * hour, town + 5 * hour),
        (REAL + 3.5 * hour, town + 10 * hour),
        (REAL + 5 * hour, town + 15 * hour),  # after the last began
    ]:
        assert clock.town_of(real_moment) == town_time
        assert clock.real_of(town_time) == real_moment
    # While stopped, the town stood still, at the time it went on from.
    assert clock.town_of(REAL + 2.5 * hour) == town + 6 * hour
    assert clock.real_of(town + 6 * hour) == REAL + 3 * hour


def test_the_town_carries_on_from_where_it_stopped():
    real = ManualClock(REAL)
    first = TownClock.carry_on(real, 8)
    real.advance(timedelta(hours=1))
    stopped = first.now()
    real.advance(timedelta(hours=10))  # hearth is off
    again = TownClock.carry_on(real, 8, first.paces, stopped)
    assert again.now() == stopped  # no town time passed
    restarted = real.now()
    real.advance(timedelta(minutes=30))
    assert again.now() == stopped + timedelta(hours=4)
    # Town moments since the restart are real moments since it, and before the stop,
    # real moments before it.
    assert again.real_of(stopped + timedelta(hours=4)) == restarted + timedelta(
        minutes=30
    )
    assert again.real_of(first.paces[0].town) == REAL


def test_carrying_on_from_a_stop_at_another_pace():
    real = ManualClock(REAL)
    first = TownClock.carry_on(real, 8)
    real.advance(timedelta(hours=1))
    stopped = first.now()
    real.advance(timedelta(hours=3))
    again = TownClock.carry_on(real, 24, first.paces, stopped)
    assert again.now() == stopped
    real.advance(timedelta(hours=1))
    assert again.now() == stopped + timedelta(days=1)


def test_while_hearth_was_stopped_the_town_s_time_stood_still():
    real = ManualClock(REAL)
    first = TownClock.carry_on(real, 8)
    real.advance(timedelta(hours=1))
    stopped, stopped_real = first.now(), real.now()
    real.advance(timedelta(hours=30))  # hearth is off
    again = TownClock.carry_on(real, 8, first.paces, stopped)
    # Any moment it was off, the town was where it stopped, not run on at its pace.
    for into in (timedelta(0), timedelta(hours=1), timedelta(hours=29)):
        assert again.town_of(stopped_real + into) == stopped
    # And before the stop, as it was.
    assert again.town_of(REAL + timedelta(minutes=30)) == first.paces[0].town + (
        timedelta(hours=4)
    )


def test_without_a_saved_stop_the_town_s_time_ran_on_as_before():
    real = ManualClock(REAL)
    first = TownClock.carry_on(real, 8)
    real.advance(timedelta(hours=3))
    ran_on = first.now()
    assert TownClock.carry_on(real, 8, first.paces).now() == ran_on
    # A stop saved later than now (a clock set back) is not gone back to.
    later = ran_on + timedelta(hours=1)
    assert TownClock.carry_on(real, 8, first.paces, later).now() == ran_on


def test_the_same_pace_again_just_carries_on():
    real = ManualClock(REAL)
    first = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=1))
    again = TownClock.carry_on(real, 4, first.paces)
    assert again.paces == first.paces


def test_its_paces_are_saved_and_read_back():
    real = ManualClock(REAL)
    clock = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=2))
    clock = TownClock.carry_on(real, 24, clock.paces)
    assert paces_from_json(paces_to_json(clock)) == list(clock.paces)
    assert paces_from_json(None) == []


def test_a_town_clock_needs_a_pace():
    with pytest.raises(ValueError):
        TownClock(ManualClock(REAL), [])


def test_days_are_numbered_from_the_first_and_begin_at_4_am():
    assert day_of(TOWN_FIRST_DAY) == 1
    assert day_number(local(2000, 1, 1, 9)) == 1
    assert day_number(local(2000, 1, 2, 3)) == 1  # still day 1 until 4 am
    assert day_number(local(2000, 1, 12, 9)) == 12
    assert day_of(date(2000, 1, 12)) == 12
    assert day_of(reflection_day(local(2000, 1, 12, 9))) == 12


def test_a_day_s_number_gives_its_date_back():
    assert date_of(1) == TOWN_FIRST_DAY
    assert date_of(day_of(date(2026, 11, 27))) == date(2026, 11, 27)


def test_a_year_before_is_a_town_year_not_a_calendar_one():
    # 2000 is a leap year, but the town's years are YEAR_DAYS days each.
    assert a_year_before(date_of(366)) == date_of(1) == date(2000, 1, 1)
    assert year_and_day(day_of(a_year_before(date_of(800)))) == (2, 70)


def test_a_reflection_day_s_span_matches_the_days_its_moments_belong_to():
    start, end = reflection_span(date(2026, 11, 27))
    assert start == datetime(2026, 11, 27, 4).astimezone()
    assert end == datetime(2026, 11, 28, 4).astimezone()
    assert reflection_day(start) == reflection_day(end - timedelta(seconds=1))


def test_today_s_span_is_the_span_of_the_day_a_moment_belongs_to():
    evening = local(2026, 11, 27, 21)
    assert today_span(evening) == reflection_span(date(2026, 11, 27))
    # Before 4 am, it is still the day before.
    assert today_span(local(2026, 11, 28, 3)) == today_span(evening)
    assert day_start(evening) == local(2026, 11, 27, 4)


def test_the_part_of_the_day_is_told_in_local_time_whatever_zone_it_is_given_in():
    for hour, part in [(3, "night"), (6, "early morning"), (9, "morning")]:
        moment = local(2026, 11, 27, hour)
        assert part_of_day(moment) == part_of_day(moment.astimezone(UTC)) == part
    assert is_night(local(2026, 11, 27, 22))
    assert not is_night(local(2026, 11, 27, 14))


def test_the_parts_of_the_day_are_every_one_it_names_in_the_day_s_order():
    named = [part_of_day(local(2026, 11, 27, (5 + hour) % 24)) for hour in range(24)]
    assert PARTS_OF_DAY == tuple(dict.fromkeys(named))


def test_the_town_s_dawn_is_at_half_past_seven_its_time():
    assert next_dawn(local(2026, 11, 28, 23)) == local(2026, 11, 29, 7, 30)
    assert next_dawn(local(2026, 11, 29, 2)) == local(2026, 11, 29, 7, 30)
    assert next_dawn(local(2026, 11, 29, 7, 30)) == local(2026, 11, 30, 7, 30)


def test_a_town_moment_reads_as_a_day_of_a_year_and_a_time():
    assert town_moment(local(2000, 1, 12, 9, 40)) == "day 12 of year 1, 9:40 am"
    assert town_moment(local(2000, 1, 12, 21, 5)) == "day 12 of year 1, 9:05 pm"
    # Day 367, a year and two days in (2000 was a leap year: days, not dates).
    assert town_moment(local(2001, 1, 1, 9, 40)) == "day 2 of year 2, 9:40 am"


def test_the_town_s_days_are_told_in_years_of_365_days():
    assert YEAR_DAYS == 365
    assert year_and_day(1) == (1, 1)
    assert year_and_day(365) == (1, 365)
    assert year_and_day(366) == (2, 1)
    assert year_and_day(731) == (3, 1)
    assert day_text(12) == "day 12 of year 1"
    assert day_text(400) == "day 35 of year 2"


def test_the_first_day_of_each_year_after_the_first_is_its_birthday():
    assert [years_here(day) for day in (1, 2, 365)] == [0, 0, 0]
    assert years_here(366) == 1
    assert years_here(367) == 0
    assert years_here(731) == 2
    assert birthday_text(1) == (
        "A year ago today you came to live in the town: it is your birthday here."
    )
    assert birthday_text(2).startswith("2 years ago today you came to live")


def test_time_is_cut_at_each_whole_hour_local_time():
    start = local(2026, 11, 27, 20, 40).astimezone(UTC)
    end = local(2026, 11, 27, 22, 15).astimezone(UTC)
    assert list(by_the_hour(start, end)) == [
        (local(2026, 11, 27, 20, 40), local(2026, 11, 27, 21)),
        (local(2026, 11, 27, 21), local(2026, 11, 27, 22)),
        (local(2026, 11, 27, 22), local(2026, 11, 27, 22, 15)),
    ]
    within = (local(2026, 11, 27, 9), local(2026, 11, 27, 9, 50))
    assert list(by_the_hour(*within)) == [within]


def test_no_time_is_not_cut_at_all():
    moment = local(2026, 11, 27, 9, 10)
    assert list(by_the_hour(moment, moment)) == []
    assert list(by_the_hour(moment, moment - timedelta(minutes=5))) == []


def test_real_time_comes_from_the_clock_behind_a_town_clock():
    real = ManualClock(REAL)
    town = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=1))
    assert real_clock(town) is real
    assert real_time(town, town.now()) == real.now()
    plain = ManualClock(REAL)
    assert real_clock(plain) is plain
    assert real_time(plain, REAL) == REAL


def test_a_real_day_is_the_local_date_every_hour_of_a_year():
    clock = ManualClock(REAL)
    hours = [REAL + timedelta(hours=n) for n in range(366 * 24)]
    assert [real_day(clock, at) for at in hours] == [
        to_local(at).date() for at in hours
    ]
