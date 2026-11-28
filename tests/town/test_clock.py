from datetime import UTC, date, datetime, timedelta

import pytest

from hearth.town.clock import (
    TOWN_FIRST_DAY,
    ManualClock,
    TownClock,
    by_the_hour,
    day_number,
    day_of,
    next_dawn,
    paces_from_json,
    paces_to_json,
    real_clock,
    real_time,
    reflection_day,
    reflection_span,
    to_local,
    town_moment,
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


def test_a_reflection_day_s_span_matches_the_days_its_moments_belong_to():
    start, end = reflection_span(date(2026, 11, 27))
    assert start == datetime(2026, 11, 27, 4).astimezone()
    assert end == datetime(2026, 11, 28, 4).astimezone()
    assert reflection_day(start) == reflection_day(end - timedelta(seconds=1))


def test_the_town_s_dawn_is_at_half_past_seven_its_time():
    assert next_dawn(local(2026, 11, 28, 23)) == local(2026, 11, 29, 7, 30)
    assert next_dawn(local(2026, 11, 29, 2)) == local(2026, 11, 29, 7, 30)
    assert next_dawn(local(2026, 11, 29, 7, 30)) == local(2026, 11, 30, 7, 30)


def test_a_town_moment_reads_as_a_day_and_a_time():
    assert town_moment(local(2000, 1, 12, 9, 40)) == "day 12, 9:40 am"
    assert town_moment(local(2000, 1, 12, 21, 5)) == "day 12, 9:05 pm"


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
