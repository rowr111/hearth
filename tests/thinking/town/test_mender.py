"""Choosing at the workshop's shelf of half-mended things with the small model (see
thinking.town.mending): what the resident is told, and its choices read from its answer.
These tests never call a model."""

import json
from datetime import datetime, timedelta

import pytest
from fakes import RESIDENT as IDENTITY
from fakes import ROUTINE_MODEL, FakeProvider, answered

from hearth.thinking.brain import Brain
from hearth.thinking.town.mending import (
    LookedOver,
    ModelMender,
    ScriptedMender,
    look_over_prompt,
    mending_system_prompt,
    room_in_collection_prompt,
    room_on_shelf_prompt,
)
from hearth.town.finds import COLLECTION_SIZE, Find, Finds
from hearth.town.mending import SHELF_ROOM, Mending

AFTERNOON = datetime(2026, 12, 3, 14).astimezone()


def shelf(conn):
    """The shelf a new town starts with, the umbrella one go along, with a note."""
    mending = Mending(conn)
    _, umbrella = mending.shelf()
    mending.work(umbrella, "Straightened one rib.", AFTERNOON - timedelta(hours=1))
    return mending.shelf()


def brought(conn):
    """Something broken it is holding."""
    finds = Finds(conn, ())
    box = Find("a tin box", "stream", "object", "a tin box", wrong="its lid sticks")
    return finds.record(box, AFTERNOON, made_up=True)


def make(budget, *replies):
    """The mender, answered with each of `replies` in JSON, and its provider."""
    provider = FakeProvider(*(answered(json.dumps(r)) for r in replies))
    return ModelMender(Brain(provider, budget), IDENTITY), provider


def test_looking_over_it_is_told_the_shelf_in_words_with_its_notes(conn):
    prompt = look_over_prompt(AFTERNOON, shelf(conn))
    assert (
        "1. a little brass music box: it plays three notes and stops. Not started "
        "yet." in prompt
    )
    assert (
        "2. an umbrella: two of its ribs are bent. One more go should do it. Your "
        'note after your last go at it: "Straightened one rib."' in prompt
    )
    assert "- next: the number of the one you want to work on next" in prompt
    assert "- give_up: the number of one you give up on" in prompt
    # Never its number of goes.
    assert "goes" not in prompt


def test_the_instructions_say_what_the_shelf_and_the_collection_hold():
    system = mending_system_prompt(IDENTITY)
    assert f"It holds {SHELF_ROOM}." in system
    assert f"on the shelf in your den, which holds {COLLECTION_SIZE}" in system


def test_the_small_model_chooses_what_is_next_and_what_to_give_up_on(conn, budget):
    mender, provider = make(budget, {"next": 2, "give_up": 1})
    assert mender.look_over(AFTERNOON, shelf(conn)) == LookedOver(next=2, give_up=1)
    [request] = provider.requests
    assert request.model == ROUTINE_MODEL
    assert request.schema["required"] == ["next", "give_up"]


@pytest.mark.parametrize(
    "answer",
    [{"next": 0, "give_up": 0}, {"next": 3, "give_up": -1}, {"next": True}, {}],
)
def test_a_number_not_on_the_shelf_is_no_choice(conn, budget, answer):
    mender, _ = make(budget, answer)
    assert mender.look_over(AFTERNOON, shelf(conn)) == LookedOver()


def test_with_the_shelf_full_it_chooses_what_goes_in_storage_or_turns_it_down(
    conn, budget
):
    things = shelf(conn)
    mender, provider = make(budget, {"store": 2}, {"store": 0})
    held = brought(conn)
    assert mender.room_on_shelf(AFTERNOON, things, held) == 2
    assert mender.room_on_shelf(AFTERNOON, things, held) is None
    prompt = provider.requests[0].prompt
    assert (
        "You have brought a tin box to the workshop to mend: its lid sticks. But "
        "your shelf of half-mended things is full:" in prompt
    )
    assert "or 0 to put a tin box back where you found it instead" in prompt


def test_with_its_collection_full_it_chooses_what_to_let_go(conn, budget):
    mending = Mending(conn)
    _, umbrella = mending.shelf()
    finds = Finds(conn, ())
    feather = Find("a feather", "stream", "object", "a feather")
    finds.record(feather, AFTERNOON, made_up=True)
    finds.keep_held(AFTERNOON)
    prompt = room_in_collection_prompt(AFTERNOON, finds.kept(), umbrella.found)
    assert "You have just mended an umbrella, and it goes into your collection." in (
        prompt
    )
    assert "1. a feather" in prompt
    mender, _ = make(budget, {"let_go": 1}, {"let_go": 2})
    assert mender.room_in_collection(AFTERNOON, finds.kept(), umbrella.found) == 1
    assert mender.room_in_collection(AFTERNOON, finds.kept(), umbrella.found) is None


@pytest.mark.allowance(0)
def test_once_the_allowance_is_spent_it_chooses_as_with_simple_rules(conn, budget):
    mender, provider = make(budget)
    things = shelf(conn)
    assert mender.look_over(AFTERNOON, things) == LookedOver()
    assert mender.room_on_shelf(AFTERNOON, things, brought(conn)) is None
    assert provider.requests == []


def test_an_answer_that_is_not_json_is_no_choice(conn, budget):
    provider = FakeProvider(answered("not json"))
    mender = ModelMender(Brain(provider, budget), IDENTITY)
    assert mender.look_over(AFTERNOON, shelf(conn)) == LookedOver()


def test_with_simple_rules_it_never_minds_never_gives_up_and_turns_it_down(conn):
    things = shelf(conn)
    scripted = ScriptedMender()
    assert scripted.look_over(AFTERNOON, things) == LookedOver()
    assert scripted.room_on_shelf(AFTERNOON, things, brought(conn)) is None
    assert scripted.room_in_collection(AFTERNOON, [], things[0].found) is None


def test_the_full_shelf_is_told_as_looking_over_tells_it(conn):
    things = shelf(conn)
    prompt = room_on_shelf_prompt(AFTERNOON, things, brought(conn))
    assert "2. an umbrella: two of its ribs are bent. One more go should do it." in (
        prompt
    )
