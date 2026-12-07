"""Thinking up the day's gift ideas, with a fake provider: these tests never call a
model."""

import json
from datetime import date, datetime

import pytest
from fakes import PRICES, WRITING_MODEL, FakeProvider

from hearth.thinking.budget import Budget, Usage
from hearth.thinking.gift_ideas import (
    IDEAS_SCHEMA,
    MAX_THEME_WORDS,
    ModelIdeaMaker,
    ideas_prompt,
    ideas_system_prompt,
    parse_ideas,
)
from hearth.thinking.offering import gift_kinds
from hearth.thinking.providers.request import Answer, Unreachable
from hearth.town.clock import ManualClock
from hearth.town.gifts import (
    EXAMPLES_SHOWN,
    GIFT_KINDS,
    IDEA_THEMES,
    IDEAS_EACH_KIND,
    THEMES_SHOWN,
    GiftIdeas,
)

NOW = datetime(2026, 12, 7, 9).astimezone()
TODAY = NOW.date()
FOOD = (
    "a fig roll",
    "some cherries",
    "a pear tart",
    "a plum",
    "some walnuts",
    "a crust of rye bread",
    "a bowl of porridge",
    "some blueberries",
    "an apple",
    "a slice of melon",
)
TRINKETS = (
    "a blue button",
    "a cork boat",
    "a glass bead",
    "a tin whistle",
    "a pine cone",
    "a painted pebble",
    "a silk ribbon",
    "a copper key",
    "a paper crane",
    "an acorn cap",
)
MENDS = (
    "a music box",
    "a toy drum",
    "a wind-up frog",
    "a pocket watch",
    "a kite",
    "an umbrella",
    "a teapot",
    "a lantern",
    "a wooden puppet",
    "a spinning top",
)
THEMES = (
    "the seaside",
    "wool",
    "something round",
    "autumn",
    "a bakery",
    "the color green",
    "rainy days",
    "clockwork",
    "a garden",
    "moonlight",
    "a lighthouse",
    "copper",
    "winter mornings",
    "a market",
    "birds",
    "paper",
    "stripes",
    "a harbor",
    "honey",
    "old maps",
)
# The ideas of a day last week, which none of today's may be like.
LAST_WEEK = GiftIdeas(
    day=date(2026, 12, 3),
    examples={
        "food": ("a honey cake", "a jar of quince jam"),
        "trinket": ("a brass bell",),
        "mend": ("a cuckoo clock",),
    },
    themes=("the mountains", "velvet"),
)


def thought_up(food=FOOD, trinket=TRINKETS, mend=MENDS, themes=THEMES):
    """An answer with the ideas given, or good ones of each."""
    return json.dumps(
        {"food": food, "trinket": trinket, "mend": mend, "themes": themes}
    )


def answer(text, stopped="done"):
    return Answer(text, stopped, "end")


def idea_maker(conn, *answers, allowance=3.0):
    budget = Budget(conn, ManualClock(NOW), allowance, PRICES)
    provider = FakeProvider(*answers, billed=((WRITING_MODEL, Usage(3000, 1500)),))
    return ModelIdeaMaker(provider, "raccoon", budget, "Scrapwood"), provider


# --- What it is asked ---------------------------------------------------------------


def test_it_asks_the_big_model_once_with_the_ideas_of_the_days_before(conn):
    making, provider = idea_maker(conn, answer(thought_up()))
    making.ideas(TODAY, [LAST_WEEK])
    [request] = provider.requests
    assert request.model == WRITING_MODEL
    assert request.schema == IDEAS_SCHEMA
    assert IDEAS_SCHEMA["required"] == ["food", "trinket", "mend", "themes"]
    assert request.system == ideas_system_prompt("raccoon", "Scrapwood")
    assert request.prompt == (
        "Examples thought up lately, not to be repeated:\n- a honey cake\n"
        "- a jar of quince jam\n- a brass bell\n- a cuckoo clock\n\n"
        "Themes thought up lately, not to be repeated:\n- the mountains\n- velvet\n\n"
        "Think up today's ideas: 10 examples of each kind (food, trinkets, things to "
        "mend) and 20 themes."
    )
    assert ideas_prompt([]).startswith("Think up today's ideas")


def test_the_instructions_carry_the_kinds_and_ask_for_varied_ideas():
    system = ideas_system_prompt("raccoon", "Scrapwood")
    assert "lives on its own in Scrapwood, a quiet little town" in system
    assert gift_kinds("raccoon") in system
    assert "it never offers them" in system
    assert "as varied as you can" in system
    assert "name the thing alone, never what is wrong with it" in system
    assert f"At most {MAX_THEME_WORDS} words each" in system
    assert "nor like any you are told were thought up lately" in system
    assert "Never name the raccoon or call it the raccoon" in system


# --- What it keeps ------------------------------------------------------------------


def test_a_good_answer_is_kept_as_the_day_s_ideas(conn):
    making, _ = idea_maker(conn, answer(thought_up()))
    ideas = making.ideas(TODAY, [LAST_WEEK])
    assert ideas == GiftIdeas(
        day=TODAY,
        examples={"food": FOOD, "trinket": TRINKETS, "mend": MENDS},
        themes=THEMES,
    )
    assert all(len(ideas.examples[kind]) == IDEAS_EACH_KIND for kind in GIFT_KINDS)
    assert len(ideas.themes) == IDEA_THEMES


def test_ideas_are_tidied_and_no_more_than_asked_for_are_kept():
    text = thought_up(
        food=[" A Fig Roll. ", *FOOD[1:], "a cup of cocoa"],
        themes=[*THEMES, "lavender"],
    )
    ideas = parse_ideas(text, TODAY, [])
    assert ideas is not None
    assert ideas.examples["food"] == ("A Fig Roll", *FOOD[1:])
    assert ideas.themes == THEMES


@pytest.mark.parametrize(
    "bad",
    [
        "toffee without an article",
        "a toffee wrapped in a paper twist tied up with string",
        "a toffee from https://example.com",
        "a honey cake",
        "a slice of honey cake",
        "a pear tart",
        7,
    ],
)
def test_an_example_that_does_not_hold_up_is_left_out(bad):
    # The last food is the one that does not hold up, in place of a good one.
    ideas = parse_ideas(thought_up(food=[*FOOD[:9], bad]), TODAY, [LAST_WEEK])
    assert ideas is not None
    assert ideas.examples["food"] == FOOD[:9]


@pytest.mark.parametrize(
    "bad",
    [
        "a long walk by the river at dusk",
        "www.example.com",
        "",
        "the mountains",
        "the seaside town",
    ],
)
def test_a_theme_that_does_not_hold_up_is_left_out(bad):
    ideas = parse_ideas(thought_up(themes=[*THEMES[:19], bad]), TODAY, [LAST_WEEK])
    assert ideas is not None
    assert ideas.themes == THEMES[:19]


def test_a_theme_may_share_its_words_with_an_example():
    ideas = parse_ideas(thought_up(themes=[*THEMES[:19], "brass"]), TODAY, [LAST_WEEK])
    assert ideas is not None
    assert ideas.themes[-1] == "brass"


# --- When there are none ------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        thought_up(mend=MENDS[: EXAMPLES_SHOWN - 1]),
        thought_up(themes=THEMES[: THEMES_SHOWN - 1]),
        json.dumps({"food": FOOD, "trinket": TRINKETS, "themes": THEMES}),
        "not json",
    ],
)
def test_with_too_few_ideas_the_day_has_none(text):
    assert parse_ideas(text, TODAY, []) is None


@pytest.mark.parametrize(
    "reply", [answer("not json"), answer("", "refused"), Unreachable()]
)
def test_when_the_model_gives_nothing_usable_there_are_none(conn, reply):
    making, _ = idea_maker(conn, reply)
    assert making.ideas(TODAY, []) is None


def test_with_the_allowance_spent_it_is_not_asked(conn):
    making, provider = idea_maker(conn, allowance=0.0)
    assert making.ideas(TODAY, []) is None
    assert provider.requests == []
