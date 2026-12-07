"""Making up what it comes across, with a fake provider: these tests never call a
model."""

import json
import random
from dataclasses import replace
from datetime import datetime

import pytest
from fakes import PRICES, ROUTINE_MODEL, FakeProvider

from hearth import storage
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.finder import (
    BROKEN_FIND_SCHEMA,
    FIND_SCHEMA,
    MAX_NAME_WORDS,
    MAX_REST_WORDS,
    MAX_WORDS,
    MAX_WRONG_WORDS,
    FindContext,
    ModelFinder,
    ScriptedFinder,
    find_prompt,
    finder_system_prompt,
    made_up_thing,
    parse_find,
)
from hearth.thinking.prompts import Surroundings
from hearth.thinking.providers.request import Answer, Unreachable
from hearth.town.clock import ManualClock
from hearth.town.finds import Find, Finds

NOW = datetime(2026, 11, 29, 14).astimezone()
PEBBLE = Find("a smooth pebble", "stream", "object", "a smooth pebble by the water")
STREAM = Surroundings(
    place="stream",
    place_name="the path by the stream",
    description="Reeds and stepping stones.",
    things=("stepping stones", "reeds"),
    part="afternoon",
    time="2:20 pm",
    weather="Outside it is cloudy and mild (15 degrees Celsius).",
    doing="walking along the stream",
)
CONTEXT = FindContext(
    around=STREAM,
    at=NOW,
    kind="object",
    avoid=("a brass button", "a smooth pebble"),
)


def made(name="a blue feather", rest="caught in the reeds"):
    return json.dumps({"name": name, "rest": rest})


def answer(text, stopped="done"):
    return Answer(text, stopped, "end")


@pytest.fixture
def conn(tmp_path):
    connection = storage.connect(tmp_path / "hearth.sqlite3")
    yield connection
    connection.close()


def finder(conn, *answers, allowance=3.0):
    budget = Budget(conn, ManualClock(NOW), allowance, PRICES)
    provider = FakeProvider(*answers, billed=((ROUTINE_MODEL, Usage(500, 50)),))
    return ModelFinder(provider, "raccoon", budget, Finds(conn, [PEBBLE])), provider


# --- What it is asked ---------------------------------------------------------------


def test_it_asks_the_small_model_for_the_kind_chosen_where_it_is(conn):
    finding, provider = finder(conn, answer(made()))
    finding.find(CONTEXT, random.Random(1))
    [request] = provider.requests
    assert request.model == ROUTINE_MODEL
    assert request.schema == FIND_SCHEMA
    assert FIND_SCHEMA["required"] == ["name", "rest"]
    assert request.repeated
    assert request.system == finder_system_prompt("raccoon")
    prompt = request.prompt
    assert "Where it is: the path by the stream. Reeds and stepping stones." in prompt
    assert "It was walking along the stream." in prompt
    assert "not to be repeated:\n- a brass button\n- a smooth pebble" in prompt
    assert prompt.endswith(
        'Make up something to pick up: it will read "found ..." in its log.'
    )
    assert find_prompt(replace(CONTEXT, kind="sight")).endswith(
        'Make up a sight: it will read "saw ..." in its log.'
    )


def test_a_named_town_is_named_in_the_instructions():
    named = finder_system_prompt("raccoon", "Scrapwood")
    assert "comes across in Scrapwood, a quiet little town" in named
    assert "comes across in a quiet little town" in finder_system_prompt("raccoon")


def test_the_instructions_keep_finds_small_ordinary_and_of_the_place():
    system = finder_system_prompt("raccoon")
    assert "small enough for a raccoon to carry" in system
    assert "Nothing alive, valuable, sharp or dangerous" in system
    assert "nothing that belongs to anyone" in system
    assert "It belongs to the place" in system
    assert "right for anyone of any age" in system
    assert f"at most {MAX_WORDS} words" in system
    # The rest is told its own share, so a full name and rest still fit.
    assert f"at most {MAX_REST_WORDS} words with no full stop" in system
    assert MAX_NAME_WORDS + MAX_REST_WORDS == MAX_WORDS
    assert "the rest of its line: the lowercase words that follow its name" in system
    assert '("caught in the reeds")' in system
    assert "call it the raccoon" in system
    # It reads after "found" or "saw", so it describes the thing.
    assert 'read in its log after "found"' in system
    assert '"saw a heron standing on one leg"' in system
    assert 'never "a heron stands on one leg"' in system


# --- What comes back ----------------------------------------------------------------


def test_a_good_answer_is_a_made_up_find_of_the_kind_and_place(conn):
    finding, _ = finder(conn, answer(made()))
    found = finding.find(CONTEXT, random.Random(1))
    assert found == (
        Find(
            "a blue feather", "stream", "object", "a blue feather caught in the reeds"
        ),
        True,
    )


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        made(name="blue feather"),  # no "a", "an" or "some"
        made(name="a very long name for a little blue feather"),
        # The line, once joined, too long, on two lines, or calling it its kind.
        made(rest="and more " * MAX_WORDS),
        made(rest="caught\nin the reeds"),
        made(rest="by the raccoon's paw"),
        made(name="a brass button", rest="in the mud"),  # it has one
        json.dumps({"name": "a blue feather", "text": "a blue feather in the reeds"}),
    ],
)
def test_an_answer_that_does_not_hold_up_is_not_used(reply):
    assert parse_find(reply, CONTEXT, "raccoon") is None


def test_the_full_stop_and_spare_space_are_taken_off():
    found = parse_find(made(rest=" caught in the reeds. "), CONTEXT)
    assert found.text == "a blue feather caught in the reeds"


@pytest.mark.parametrize(
    ("rest", "line"),
    [
        ("caught in the reeds", "a blue feather caught in the reeds"),
        # The name again, as a whole line would begin, is said once.
        ("a blue feather caught in the reeds", "a blue feather caught in the reeds"),
        ("A Blue Feather caught in the reeds", "a blue feather caught in the reeds"),
        ("a blue feather", "a blue feather"),
        # Or as its log reads it.
        (
            "saw a blue feather caught in the reeds",
            "a blue feather caught in the reeds",
        ),
        ("found a blue feather", "a blue feather"),
        ("", "a blue feather"),
        (", bent and grey", "a blue feather, bent and grey"),
        # Only the whole name: "a blue featherweight" is not it.
        ("a blue featherweight", "a blue feather a blue featherweight"),
    ],
)
def test_the_name_and_the_rest_are_joined_into_one_line(rest, line):
    assert parse_find(made(rest=rest), CONTEXT).text == line


def test_the_checks_are_shared_and_logged_as_what_was_made_up(caplog):
    good = {"name": "a fig roll", "rest": " in a paper twist. "}
    assert made_up_thing(good, False, (), "raccoon", "gift made up") == (
        "a fig roll",
        "a fig roll in a paper twist",
        None,
    )
    nameless = {"name": "fig roll", "rest": ""}
    assert made_up_thing(nameless, False, (), "raccoon", "gift made up") is None
    assert "The gift made up had no proper name: 'fig roll'" in caplog.text


@pytest.mark.parametrize(
    "reply",
    [answer(made(name="feather")), answer("", "refused"), Unreachable()],
)
def test_when_the_model_gives_nothing_usable_a_listed_one_is_found(conn, reply):
    finding, _ = finder(conn, reply)
    assert finding.find(CONTEXT, random.Random(1)) == (PEBBLE, False)


def test_with_the_allowance_spent_a_listed_one_is_found_without_asking(conn):
    finding, provider = finder(conn, allowance=0.0)
    assert finding.find(CONTEXT, random.Random(1)) == (PEBBLE, False)
    assert provider.requests == []


def test_with_simple_rules_a_listed_one_is_found_or_nothing(conn):
    assert ScriptedFinder(Finds(conn, [PEBBLE])).find(CONTEXT, random.Random(1)) == (
        PEBBLE,
        False,
    )
    garden = replace(CONTEXT, around=replace(STREAM, place="garden"))
    assert ScriptedFinder(Finds(conn, [PEBBLE])).find(garden, random.Random(1)) is None


# --- Something broken ---------------------------------------------------------------

BROKEN = replace(CONTEXT, broken=True)


def made_broken(wrong="its hinge is loose", rest="in the reeds"):
    return json.dumps({"name": "a tin box", "rest": rest, "wrong": wrong})


def test_asked_for_something_broken_it_is_told_to_say_what_is_wrong(conn):
    finding, provider = finder(conn, answer(made_broken()))
    finding.find(BROKEN, random.Random(1))
    [request] = provider.requests
    assert request.schema == BROKEN_FIND_SCHEMA
    assert BROKEN_FIND_SCHEMA["required"] == ["name", "rest", "wrong"]
    assert request.prompt.endswith(
        'Make up something broken to pick up: it will read "found ..." in its '
        "log. Say what is wrong with it too."
    )
    system = finder_system_prompt("raccoon")
    assert "patient paws and simple tools could mend at a workbench" in system
    assert "Never anything sharp, jagged or dangerous" in system
    assert f"at most {MAX_WRONG_WORDS} words" in system
    assert "Its name only says what it is, and the rest of its line only" in system
    assert "every fault is told in what is wrong, never in its line" in system


def test_a_broken_find_comes_back_with_what_is_wrong_with_it(conn):
    finding, _ = finder(conn, answer(made_broken(" its hinge is loose. ")))
    found, made_up = finding.find(BROKEN, random.Random(1))
    assert (found.name, found.wrong, made_up) == (
        "a tin box",
        "its hinge is loose",
        True,
    )
    # Not asked for something broken, it is whole, whatever it says.
    assert parse_find(made_broken(), CONTEXT).wrong is None


@pytest.mark.parametrize(
    "reply",
    [
        made(),  # nothing said of what is wrong
        made_broken(""),
        made_broken("it " + "wobbles and " * MAX_WRONG_WORDS + "squeaks"),
        made_broken("the raccoon dropped it"),
    ],
)
def test_a_broken_find_that_does_not_say_what_is_wrong_is_not_used(reply):
    assert parse_find(reply, BROKEN, "raccoon") is None


@pytest.mark.parametrize(
    ("rest", "wrong", "said"),
    [
        # Two of the main words of what is wrong, or all when there is one.
        ("with a bent lid", "its lid is bent out of line", True),
        ("with a hinge that wobbles", "its hinge wobbles loose", True),
        ("that rattles", "it rattles", True),
        # A part named, but not what is wrong with it.
        ("with a red lid", "its lid is loose", False),
        ("with a tiny door", "its door hinge has come loose", False),
        ("in the reeds", "its hinge is loose", False),
        ("", "its hinge is loose", False),
    ],
)
def test_a_broken_find_whose_line_says_what_is_wrong_is_not_used(
    rest, wrong, said, caplog
):
    found = parse_find(made_broken(wrong, rest), BROKEN)
    assert (found is None) == said
    assert (
        "The find made up said what is wrong with it in its line" in caplog.text
    ) == said


def test_with_simple_rules_something_broken_is_never_found(conn):
    found, _ = ScriptedFinder(Finds(conn, [PEBBLE])).find(BROKEN, random.Random(1))
    assert found.wrong is None
