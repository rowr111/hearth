"""Making up the day's gifts, with a fake provider: these tests never call a model."""

import json
import random
from datetime import datetime
from random import Random

import pytest
from fakes import PRICES, ROUTINE_MODEL, FakeProvider
from gifting import ideas

from hearth.thinking.budget import Budget, Usage
from hearth.thinking.finder import MAX_WORDS, MAX_WRONG_WORDS
from hearth.thinking.offering import (
    OFFERINGS_SCHEMA,
    WRITTEN,
    ModelOfferer,
    ScriptedOfferer,
    drawn,
    offer_prompt,
    offerer_system_prompt,
    parse_offerings,
)
from hearth.thinking.providers.request import Answer, Unreachable
from hearth.town.clock import ManualClock
from hearth.town.gifts import (
    EACH_KIND,
    EXAMPLES_SHOWN,
    GIFT_KINDS,
    GIFTS_FILE,
    THEMES_SHOWN,
    Gift,
    GiftIdeas,
    load_gifts,
)

NOW = datetime(2026, 12, 5, 9).astimezone()
LISTED = load_gifts(GIFTS_FILE)
LATELY = ("a honey cake", "a brass bell")
# The day's ideas, as many of each as a set is shown, so every one of them is.
SHOWN = ideas(NOW.date())
# And a day's with more than a set is shown, to draw from.
MANY = GiftIdeas(
    day=NOW.date(),
    examples={
        kind: tuple(f"a {kind} idea {number}" for number in range(10))
        for kind in GIFT_KINDS
    },
    themes=tuple(f"theme {number}" for number in range(20)),
)


def made(food=None, trinket=None, mend=None):
    """An answer with two good gifts of each kind, or the ones given."""
    return json.dumps(
        {
            "food": food
            or [
                {"name": "a fig roll", "text": "a fig roll in a paper twist"},
                {"name": "some cherries", "text": "some cherries on a leaf"},
            ],
            "trinket": trinket
            or [
                {"name": "a blue button", "text": "a blue button on a thread"},
                {"name": "a cork boat", "text": "a cork boat with a leaf sail"},
            ],
            "mend": mend
            or [
                {
                    "name": "a music tin",
                    "text": "a music tin",
                    "wrong": "its crank sticks",
                },
                {
                    "name": "a toy drum",
                    "text": "a toy drum",
                    "wrong": "its skin is loose",
                },
            ],
        }
    )


def answer(text, stopped="done"):
    return Answer(text, stopped, "end")


def offerer(conn, *answers, allowance=3.0):
    budget = Budget(conn, ManualClock(NOW), allowance, PRICES)
    provider = FakeProvider(*answers, billed=((ROUTINE_MODEL, Usage(1500, 400)),))
    return ModelOfferer(provider, "raccoon", budget, LISTED), provider


def kinds(offered):
    return [gift.kind for gift, _ in offered]


EVERY_KIND = [kind for kind in GIFT_KINDS for _ in range(EACH_KIND)]


# --- What it is asked ---------------------------------------------------------------


def test_it_asks_the_small_model_once_for_two_of_each_kind(conn):
    offering, provider = offerer(conn, answer(made()))
    offering.offer(LATELY, random.Random(1), SHOWN)
    [request] = provider.requests
    assert request.model == ROUTINE_MODEL
    assert request.schema == OFFERINGS_SCHEMA
    assert OFFERINGS_SCHEMA["required"] == ["food", "trinket", "mend"]
    assert request.system == offerer_system_prompt("raccoon")
    assert request.prompt == offer_prompt(LATELY, *drawn(SHOWN, LISTED, Random(1)))
    assert offer_prompt([]).startswith("Make up today's gifts")


def test_it_is_told_the_examples_never_to_offer_and_the_themes_to_lean_toward():
    examples, themes = drawn(SHOWN, LISTED, Random(1))
    assert sorted(themes) == sorted(SHOWN.themes)
    assert offer_prompt(LATELY, {"food": ["a wedge of cheese"]}, ["wool"]) == (
        "Offered lately, not to be repeated:\n- a honey cake\n- a brass bell\n\n"
        "Examples of food, never to be offered:\n- a wedge of cheese\n\n"
        "Themes to lean toward:\n- wool\n\n"
        "Make up today's gifts: 2 of each kind, food, trinkets and things to mend."
    )
    prompt = offer_prompt([], examples, themes)
    assert "Examples of trinkets, never to be offered:" in prompt
    assert "Examples of things to mend, never to be offered:" in prompt
    assert all(f"- {name}" in prompt for names in examples.values() for name in names)


def test_a_few_of_the_day_s_ideas_are_drawn_at_random_for_each_set():
    draws = [drawn(MANY, LISTED, Random(seed)) for seed in range(3)]
    for examples, themes in draws:
        for kind in GIFT_KINDS:
            assert len(examples[kind]) == EXAMPLES_SHOWN
            assert set(examples[kind]) <= set(MANY.examples[kind])
        assert len(themes) == THEMES_SHOWN and set(themes) <= set(MANY.themes)
    # Not the same for every set.
    assert len({tuple(themes) for _, themes in draws}) > 1


def test_with_no_ideas_the_examples_are_listed_ones_and_there_are_no_themes():
    examples, themes = drawn(None, LISTED, Random(1))
    listed = {(gift.kind, gift.name) for gift in LISTED}
    for kind in GIFT_KINDS:
        assert len(examples[kind]) == EXAMPLES_SHOWN
        assert all((kind, name) in listed for name in examples[kind])
    assert themes == []


def test_the_instructions_keep_gifts_gentle_and_safe():
    system = offerer_system_prompt("raccoon", "Scrapwood")
    assert "lives on its own in Scrapwood, a quiet little town" in system
    assert "each visitor has 2 of each kind of their own" in system
    assert "like any you are told this visitor was offered lately" in system
    assert "never offer one of them, nor anything much like one" in system
    assert "let the gifts lean toward them" in system
    assert "each gift is still a real, ordinary thing" in system
    assert "its name and line never say what is wrong with it" in system
    assert "one short, plain lowercase line of at most 16 words" in system
    assert "A honey cake only shows how a gift is written, and is never offered" in (
        system
    )
    # No gift of its own to copy, but the one showing how one is written.
    for example in ("a handful of blackberries", "a glass marble", "a brass bell"):
        assert example not in system
    assert "hollow of an old willow by the stream" in system
    assert "wash in the stream before eating" in system
    assert "Nothing that would harm an animal, such as chocolate" in system
    assert "Nothing alive, valuable, sharp or dangerous" in system
    assert "patient paws and simple tools could mend at a workbench" in system
    assert "funny or a bit odd is fine, but never mean" in system
    assert "right for anyone of any age" in system
    assert f"at most {MAX_WORDS} words" in system
    assert f"at most {MAX_WRONG_WORDS} words" in system
    assert "never says where the thing is" in system
    assert "No links or web addresses" in system
    assert "call it the raccoon" in system


# --- What comes back ----------------------------------------------------------------


def test_a_good_answer_is_two_made_up_gifts_of_each_kind(conn):
    offering, _ = offerer(conn, answer(made()))
    offered = offering.offer(LATELY, random.Random(1))
    assert kinds(offered) == EVERY_KIND
    assert all(made_up for _, made_up in offered)
    assert offered[0] == (
        Gift("food", "a fig roll", "a fig roll in a paper twist"),
        True,
    )
    assert offered[4][0].wrong == "its crank sticks"
    assert offered[2][0].wrong is None


@pytest.mark.parametrize(
    "bad",
    [
        {"name": "fig roll", "text": "fig roll in a paper twist"},  # no "a"
        {"name": "a fig roll", "text": "a fig roll from www.figs.com"},
        {"name": "a fig roll", "text": "a fig roll for the raccoon"},
        {"name": "a honey cake", "text": "a honey cake on a leaf"},  # offered lately
        {"name": "some cherries", "text": "some cherries again"},  # the other one
        {"name": "a fig roll", "text": "a fig roll " + "and more " * MAX_WORDS},
        "a fig roll",
    ],
)
def test_a_gift_that_does_not_hold_up_is_left_out_and_one_listed_given(conn, bad):
    good = {"name": "some cherries", "text": "some cherries on a leaf"}
    offering, _ = offerer(conn, answer(made(food=[good, bad])))
    offered = offering.offer(LATELY, random.Random(1))
    assert kinds(offered) == EVERY_KIND
    (cherries, made_up), (listed, listed_made_up) = offered[:2]
    assert (cherries.name, made_up, listed_made_up) == ("some cherries", True, False)
    assert listed in LISTED and listed.name not in LATELY


@pytest.mark.parametrize(
    "copied",
    [
        {"name": "a wedge of cheese", "text": "a wedge of cheese in wax paper"},
        {"name": "a wedge of blue cheese", "text": "a wedge of blue cheese"},
        {"name": WRITTEN, "text": f"{WRITTEN} wrapped in a fig leaf"},
    ],
)
def test_a_gift_like_an_example_shown_is_left_out_and_one_listed_given(conn, copied):
    good = {"name": "some cherries", "text": "some cherries on a leaf"}
    offering, _ = offerer(conn, answer(made(food=[good, copied])))
    offered = offering.offer(LATELY, random.Random(1), SHOWN)
    (cherries, made_up), (listed, listed_made_up) = offered[:2]
    assert (cherries.name, made_up, listed_made_up) == ("some cherries", True, False)
    assert listed in LISTED and listed.name != WRITTEN


def test_listed_ones_given_in_place_are_unlike_the_examples_shown(conn):
    examples, _ = drawn(None, LISTED, Random(1))
    shown = {name for names in examples.values() for name in names}
    offering, _ = offerer(conn, Unreachable())
    offered = offering.offer([], random.Random(1))
    assert kinds(offered) == EVERY_KIND
    names = {gift.name for gift, _ in offered}
    assert not names & (shown | {WRITTEN})


def test_something_to_mend_must_say_what_is_wrong(conn):
    whole = [{"name": "a music tin", "text": "a music tin", "wrong": ""}]
    offering, _ = offerer(conn, answer(made(mend=whole)))
    offered = offering.offer(LATELY, random.Random(1))
    assert [made_up for gift, made_up in offered if gift.kind == "mend"] == [
        False,
        False,
    ]
    assert all(gift.wrong for gift, _ in offered if gift.kind == "mend")


def test_more_than_two_of_a_kind_are_cut_to_two():
    three = [
        {"name": f"a {color} pebble", "text": f"a {color} pebble"}
        for color in ("red", "green", "grey")
    ]
    gifts = parse_offerings(made(trinket=three), [])
    assert [gift.name for gift in gifts if gift.kind == "trinket"] == [
        "a red pebble",
        "a green pebble",
    ]


@pytest.mark.parametrize(
    "reply",
    [answer("not json"), answer("", "refused"), answer("[]"), Unreachable()],
)
def test_when_the_model_gives_nothing_usable_listed_ones_are_given(conn, reply):
    offering, _ = offerer(conn, reply)
    offered = offering.offer(LATELY, random.Random(1))
    assert kinds(offered) == EVERY_KIND
    assert not any(made_up for _, made_up in offered)


def test_with_the_allowance_spent_listed_ones_are_given_without_asking(conn):
    offering, provider = offerer(conn, allowance=0.0)
    offered = offering.offer(LATELY, random.Random(1))
    assert kinds(offered) == EVERY_KIND
    assert provider.requests == []


def test_with_simple_rules_listed_ones_unlike_what_was_offered_lately(conn):
    offered = ScriptedOfferer(LISTED).offer(LATELY, random.Random(1))
    assert kinds(offered) == EVERY_KIND
    names = [gift.name for gift, _ in offered]
    assert len(set(names)) == len(names)
    assert not set(names) & set(LATELY)
    assert not any(made_up for _, made_up in offered)


@pytest.mark.parametrize("seed", range(5))
def test_no_two_of_the_day_s_gifts_share_a_name(seed):
    # A made-up cake named as a listed one, with the only other listed food much
    # like one offered lately: the listed cake is never offered beside it.
    listed = [
        Gift("food", "a honey cake", "a honey cake on a leaf"),
        Gift("food", "a plum", "a plum, still cold"),
        Gift("trinket", "a glass marble", "a glass marble, green"),
        Gift("trinket", "a paper crane", "a paper crane, folded small"),
        Gift("mend", "a tin locket", "a tin locket, dented", "its clasp is bent"),
        Gift("mend", "a music box", "a music box, quiet", "its key will not turn"),
    ]
    made = [Gift("food", "a honey cake", "a honey cake in a twist of paper")]
    offered = ScriptedOfferer(listed).fill(made, ["a plum"], random.Random(seed))
    names = [gift.name for gift, _ in offered]
    assert len(set(names)) == len(names)
    assert names[:2] == ["a honey cake", "a plum"]
