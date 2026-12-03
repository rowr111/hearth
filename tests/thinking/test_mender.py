"""Choosing at the workshop's shelf of half-mended things with the small model (see
thinking.mending): what the resident is told, and its choices read from its answer.
These tests never call a model."""

import json
from datetime import datetime, timedelta

import pytest
from fakes import PRICES, ROUTINE_MODEL, FakeClient, claude
from fakes import RESIDENT as IDENTITY
from fakes import reply as fake_reply

from hearth.thinking.budget import Budget
from hearth.thinking.mending import (
    LookedOver,
    ModelMender,
    ScriptedMender,
    look_over_prompt,
    mending_system_prompt,
    room_in_collection_prompt,
    room_on_shelf_prompt,
)
from hearth.town.clock import ManualClock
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


def make(conn, *replies, allowance=3.0):
    client = FakeClient(
        *(fake_reply(json.dumps(r), model=ROUTINE_MODEL) for r in replies)
    )
    budget = Budget(conn, ManualClock(AFTERNOON), allowance, PRICES)
    return ModelMender(claude(client), IDENTITY, budget), client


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
    assert "you put in storage, and it is gone for good" in system


def test_the_small_model_chooses_what_is_next_and_what_to_give_up_on(conn):
    mender, client = make(conn, {"next": 2, "give_up": 1})
    assert mender.look_over(AFTERNOON, shelf(conn)) == LookedOver(next=2, give_up=1)
    [call] = client.messages.calls
    assert call["model"] == ROUTINE_MODEL
    schema = call["output_config"]["format"]["schema"]
    assert schema["required"] == ["next", "give_up"]


@pytest.mark.parametrize(
    "answer",
    [{"next": 0, "give_up": 0}, {"next": 3, "give_up": -1}, {"next": True}, {}],
)
def test_a_number_not_on_the_shelf_is_no_choice(conn, answer):
    mender, _ = make(conn, answer)
    assert mender.look_over(AFTERNOON, shelf(conn)) == LookedOver()


def test_with_the_shelf_full_it_chooses_what_goes_in_storage_or_turns_it_down(conn):
    things = shelf(conn)
    mender, client = make(conn, {"store": 2}, {"store": 0})
    held = brought(conn)
    assert mender.room_on_shelf(AFTERNOON, things, held) == 2
    assert mender.room_on_shelf(AFTERNOON, things, held) is None
    prompt = client.messages.calls[0]["messages"][0]["content"]
    assert (
        "You have brought a tin box to the workshop to mend: its lid sticks. But "
        "your shelf of half-mended things is full:" in prompt
    )
    assert "or 0 to put a tin box back where you found it instead" in prompt


def test_with_its_collection_full_it_chooses_what_to_let_go(conn):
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
    mender, _ = make(conn, {"let_go": 1}, {"let_go": 2})
    assert mender.room_in_collection(AFTERNOON, finds.kept(), umbrella.found) == 1
    assert mender.room_in_collection(AFTERNOON, finds.kept(), umbrella.found) is None


def test_once_the_allowance_is_spent_it_chooses_as_with_simple_rules(conn):
    mender, client = make(conn, allowance=0)
    things = shelf(conn)
    assert mender.look_over(AFTERNOON, things) == LookedOver()
    assert mender.room_on_shelf(AFTERNOON, things, brought(conn)) is None
    assert client.messages.calls == []


def test_an_answer_that_is_not_json_is_no_choice(conn):
    client = FakeClient(fake_reply("not json", model=ROUTINE_MODEL))
    budget = Budget(conn, ManualClock(AFTERNOON), 3.0, PRICES)
    mender = ModelMender(claude(client), IDENTITY, budget)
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
