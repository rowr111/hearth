"""The saved state: what is saved reads back as it was."""

import json
from dataclasses import MISSING, fields
from datetime import datetime, timedelta

from hearth.config import PROJECT_ROOT
from hearth.state import world_from_json, world_to_json
from hearth.town.moves import Activity, Go
from hearth.town.world import Underway, WorldState, load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
NOW = datetime(2026, 11, 28, 14).astimezone()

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
    return json.loads(json.dumps(world_to_json(state)))


def test_every_field_of_the_activity_below_is_set_to_something_not_its_default():
    for field in fields(Activity):
        value = getattr(EVERYTHING, field.name)
        if field.default is not MISSING:
            assert value != field.default, field.name
        if field.default_factory is not MISSING:
            assert value != field.default_factory(), field.name


def test_an_activity_with_every_field_set_reads_back_as_it_was():
    state = world_from_json(saved(EVERYTHING), TOWN)
    assert state.underway.move == EVERYTHING
    assert state.plan == ["tidy the den"]


def test_a_walk_reads_back_as_it_was():
    walk = Go("go to the garden", "walking to the garden", 2, "garden")
    assert world_from_json(saved(walk), TOWN).underway.move == walk


def test_a_field_missing_from_an_older_save_keeps_its_default():
    data = saved(EVERYTHING)
    del data["underway"]["move"]["tends"]  # saved before activities could tend chores
    assert world_from_json(data, TOWN).underway.move.tends is None
