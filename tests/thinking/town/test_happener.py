"""Making up what happens, with a fake provider: these tests never call a model."""

import json
import random
from dataclasses import replace
from datetime import datetime

import pytest
from fakes import PRICES, RESIDENT, ROUTINE_MODEL, FakeProvider

from hearth import storage
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.prompts import Surroundings
from hearth.thinking.providers.request import Answer, Unreachable
from hearth.thinking.town.happener import (
    HAPPENING_SCHEMA,
    HappeningContext,
    ModelHappener,
    ScriptedHappener,
    happener_system_prompt,
    happening_prompt,
    parse_happening,
)
from hearth.thinking.town.made_up import MAX_WORDS
from hearth.town.clock import ManualClock
from hearth.town.happenings import MEMORY, SIZES, Happening
from hearth.town.moves import NEEDS

NOW = datetime(2026, 11, 29, 14).astimezone()
LISTED = (Happening("a robin sang on the mossy wall", {"quiet": -0.1}),)
CONTEXT = HappeningContext(
    around=Surroundings(
        place="garden",
        place_name="the garden",
        description="Herbs grow in raised beds.",
        things=("a bench", "a mossy wall"),
        part="afternoon",
        time="2:20 pm",
        weather="Outside it is raining and cool (9 degrees Celsius).",
        doing="watering the herbs",
    ),
    asleep=False,
    recent=("a bee bumbled past, heavy with pollen",),
)
# Asleep at home in the night, with nothing around it and nothing lately.
ASLEEP = HappeningContext(
    Surroundings("home", "home", "A snug den.", (), "night", "2:00 am", "", ""),
    asleep=True,
    recent=(),
)


def made(text="a fox ran past the shed", needs=None, size="small", memorable=False):
    needs = needs if needs is not None else [{"need": "curiosity", "stronger": False}]
    return json.dumps(
        {"text": text, "needs": needs, "size": size, "memorable": memorable}
    )


def answer(text, stopped="done"):
    return Answer(text, stopped, "end")


@pytest.fixture
def budget(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Budget(conn, ManualClock(NOW), 3.0, PRICES)
    conn.close()


def happener(budget, *answers):
    provider = FakeProvider(*answers, billed=((ROUTINE_MODEL, Usage(500, 50)),))
    return ModelHappener(Brain(provider, budget), RESIDENT, LISTED), provider


# --- What it is asked ---------------------------------------------------------------


def test_it_asks_the_small_model_with_where_it_is_and_how_things_stand(budget):
    making, provider = happener(budget, answer(made()))
    making.happen(CONTEXT, random.Random(1))
    [request] = provider.requests
    assert request.model == ROUTINE_MODEL
    assert request.schema == HAPPENING_SCHEMA
    assert request.repeated  # the instructions are the same every time
    assert request.system == happener_system_prompt(RESIDENT)
    prompt = request.prompt
    assert "Where it is: the garden. Herbs grow in raised beds." in prompt
    assert "Around it: a bench and a mossy wall." in prompt
    assert "The time: afternoon, 2:20 pm." in prompt
    assert "raining" in prompt
    assert "It is watering the herbs." in prompt
    assert "not to be repeated or echoed:\n- a bee bumbled past" in prompt


def test_asleep_it_is_said_to_be_asleep_and_nothing_else_is_needed():
    prompt = happening_prompt(ASLEEP)
    assert "It is asleep." in prompt
    assert "The weather" not in prompt
    assert "Around it" not in prompt
    assert "lately" not in prompt


def test_a_named_town_is_named_in_the_instructions():
    named = happener_system_prompt(replace(RESIDENT, town="Scrapwood"))
    assert named.startswith(
        "You make up the small things that happen in Scrapwood, a quiet little town"
    )
    assert "in a quiet little town" in happener_system_prompt(RESIDENT)


def test_the_instructions_keep_it_passing_gentle_and_one_short_line():
    system = happener_system_prompt(RESIDENT)
    assert "a raccoon lives on its own" in system
    assert "no one who speaks to it or stays" in system
    assert "right for anyone of any age" in system
    assert f"at most {MAX_WORDS} words" in system
    assert "Never name it or call it the raccoon" in system


# --- What comes back ----------------------------------------------------------------


def test_a_good_answer_is_the_happening_and_is_paid_for(budget):
    reply = made(
        "a fox ran past the shed",
        [
            {"need": "curiosity", "stronger": False},
            {"need": "quiet", "stronger": True},
        ],
        "noticeable",
        True,
    )
    making, _ = happener(budget, answer(reply))
    happening = making.happen(CONTEXT, random.Random(1))
    size = SIZES["noticeable"]
    assert happening == Happening(
        "a fox ran past the shed", {"curiosity": -size, "quiet": size}, MEMORY
    )
    assert budget.calls_today() == 1


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("not json", "JSON"),
        (made(needs=[]), "needs"),
        (made(needs=[{"need": n, "stronger": True} for n in NEEDS[:3]]), "needs"),
        (made(needs=[{"need": "rest", "stronger": True}] * 2), "twice"),
        (made(size="huge"), "size"),
        (made(text=" ".join(["word"] * (MAX_WORDS + 1))), "long"),
        (made(text="a fox ran past\nand came back"), "line"),
        (made(text="a bee bumbled past, heavy with pollen"), "recent"),
        (made(text=5), "not text"),
    ],
)
def test_an_answer_that_does_not_hold_up_is_not_used(text, problem):
    assert parse_happening(text, CONTEXT.recent) is None


def test_one_that_calls_it_by_its_kind_is_not_used():
    drip = made(text="a drip fell from the eaves onto the raccoon's ear")
    assert parse_happening(drip, (), "raccoon") is None
    its = made(text="a drip fell from the eaves onto its ear")
    assert parse_happening(its, (), "raccoon").text == (
        "a drip fell from the eaves onto its ear"
    )
    # Another creature of its kind passing by is not it.
    assert parse_happening(made(text="a raccoon padded past the gate"), (), "raccoon")


def test_the_full_stop_and_spare_space_are_taken_off():
    happening = parse_happening(made(text="  a leaf fell.  "), ())
    assert happening.text == "a leaf fell"


@pytest.mark.parametrize(
    "reply",
    [
        answer(made(needs=[])),  # does not hold up
        answer("", "refused"),
        answer("", "cut short"),
        Unreachable(),
    ],
)
def test_when_the_model_gives_nothing_usable_a_listed_one_happens(budget, reply):
    making, _ = happener(budget, reply)
    assert making.happen(CONTEXT, random.Random(1)) == LISTED[0]


def test_with_the_allowance_spent_a_listed_one_happens_without_asking(budget):
    budget.allowance_usd = 0.0
    making, provider = happener(budget)
    assert making.happen(CONTEXT, random.Random(1)) == LISTED[0]
    assert provider.requests == []


# --- With simple rules --------------------------------------------------------------


def test_with_simple_rules_a_listed_one_happens():
    scripted = ScriptedHappener(LISTED)
    assert scripted.happen(CONTEXT, random.Random(1)) == LISTED[0]
    assert ScriptedHappener(()).happen(ASLEEP, random.Random(1)) is None
