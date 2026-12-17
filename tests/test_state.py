"""The saved state: what is saved reads back as it was."""

import json
from dataclasses import MISSING, fields, replace
from datetime import date, datetime, timedelta

import pytest

import hearth.state
from hearth.resident.growth import Snapshot
from hearth.resident.needs import Needs
from hearth.state import (
    BUDGET,
    HAPPENINGS,
    MEASURING,
    NEEDS,
    ON_THE_BENCH,
    REFLECTION,
    TOLD,
    TOWN_CLOCK,
    TOWN_TIME,
    WEATHER,
    WORLD,
    Happenings,
    OnTheBench,
    Saved,
    Spending,
    Told,
    TownTime,
)
from hearth.town.clock import Pace
from hearth.town.moves import Activity, Go
from hearth.town.weather import Weather
from hearth.town.world import Outcome, Underway, WorldState, load_town

TOWN = load_town()
NOW = datetime(2026, 11, 28, 14).astimezone()
LATER = NOW + timedelta(hours=2, microseconds=7)

# An activity with every field set to something other than its default, so no field
# can be left out of saving without a test failing.
EVERYTHING = Activity(
    label="whittle a spoon",
    doing="whittling a spoon",
    minutes=30.5,
    when=frozenset({"morning", "evening"}),
    satisfies={"expression": 0.4, "quiet": 0.1},
    writes="pin",
    reads="mail",
    only_when="dry",
    removes="pin",
    skill="whittling",
    sleep=True,
    may_find=0.25,
    with_find="keep",
    costs={"rest": 0.05},
    until_dawn=True,
    tends="lamp",
    mends=True,
)


def saved(move):
    state = WorldState(
        location="home",
        underway=Underway(move, NOW, NOW + timedelta(minutes=30)),
        plan=["tidy the den"],
    )
    return json.loads(json.dumps(state.to_json()))


def test_every_field_of_the_activity_below_is_set_to_something_not_its_default():
    for field in fields(Activity):
        value = getattr(EVERYTHING, field.name)
        if field.default is not MISSING:
            assert value != field.default, field.name
        if field.default_factory is not MISSING:
            assert value != field.default_factory(), field.name


def test_an_activity_with_every_field_set_reads_back_as_it_was():
    state = WorldState.from_json(saved(EVERYTHING)).within(TOWN)
    assert state.underway.move == EVERYTHING
    assert state.plan == ["tidy the den"]


def test_a_walk_reads_back_as_it_was():
    walk = Go("go to the garden", "walking to the garden", 2, "garden")
    assert WorldState.from_json(saved(walk)).within(TOWN).underway.move == walk


def test_a_field_missing_from_an_older_save_keeps_its_default():
    data = saved(EVERYTHING)
    del data["underway"]["move"]["tends"]  # saved before activities could tend chores
    assert WorldState.from_json(data).underway.move.tends is None


# One of each piece, each field set, its moments to the second or, where kept in full,
# finer.
EACH = [
    (
        WORLD,
        WorldState(
            "workshop",
            Underway(EVERYTHING, NOW, NOW + timedelta(minutes=30)),
            ["tidy the den"],
            [Outcome("tidy the den", True), Outcome("fly", False, "it cannot")],
        ),
    ),
    (NEEDS, replace(Needs.start(NOW), recent=["whittle a spoon"])),
    (MEASURING, Snapshot("whittle a spoon", NOW, 0.25, {"rest": 0.5})),
    (ON_THE_BENCH, OnTheBench(7, NOW)),
    (WEATHER, Weather(NOW, "rain", 5.5, 12.0, 30.0)),
    (HAPPENINGS, Happenings(LATER, ((NOW, "a robin sang"),))),
    (REFLECTION, date(2026, 11, 27)),
    (TOWN_TIME, TownTime(LATER, NOW)),
    (TOWN_CLOCK, [Pace(NOW, NOW, 4.0), Pace(LATER, LATER, 24.0)]),
    (BUDGET, Spending(date(2026, 11, 28), 0.42, 3, 0.05)),
    (TOLD, Told("It is morning.", "a little tired", NOW)),
]


@pytest.mark.parametrize(("piece", "value"), EACH, ids=[p.name for p, _ in EACH])
def test_each_piece_reads_back_as_saved_until_cleared(conn, piece, value):
    piece.save(conn, value, NOW)
    assert piece.load(conn) == value
    piece.save(conn, None, NOW)
    assert piece.load(conn) is None


def test_every_piece_is_among_those_read_back_above():
    pieces = {v.name for v in vars(hearth.state).values() if isinstance(v, Saved)}
    assert pieces == {piece.name for piece, _ in EACH}
