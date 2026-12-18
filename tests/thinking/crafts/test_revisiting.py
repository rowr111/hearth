"""Revisiting its own work from the gallery's bench with the small model (see
thinking.crafts.revisiting): what it is told as it chooses and as it takes one in, and
its answers read."""

import json
import random
from datetime import datetime, timedelta

import pytest
from fakes import PRICES, ROUTINE_MODEL, FakeClient, claude
from fakes import RESIDENT as IDENTITY
from fakes import reply as fake_reply

from hearth.making.tunes import read_tune
from hearth.making.works import MUSIC, PAINTING, Work
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget
from hearth.thinking.crafts.composing import HOW_TO_PLAY, read_back
from hearth.thinking.crafts.revisiting import (
    PAINTINGS,
    TUNES,
    ChoosingContext,
    ModelRevisiter,
    ScriptedRevisiter,
    TakingInContext,
    choice_prompt,
    choice_system_prompt,
    parse_choice,
    parse_taking_in,
    taking_in_prompt,
    taking_in_system_prompt,
)
from hearth.thinking.crafts.workshop import MOST_IMPRESSION_CHARS
from hearth.thinking.providers.request import Picture
from hearth.town.clock import ManualClock

AFTERNOON = datetime(2026, 12, 3, 14).astimezone()
RAIN_TUNE = "sound bell\ntempo 92\nmelody E5:1 G5:1 A5:2"
NOON = Work(
    1,
    PAINTING,
    "a sketch",
    "Noon",
    "circle 1 1 1",
    AFTERNOON - timedelta(days=2),
    "workshop",
    subject="the sun",
    slot=4,
)
RAIN = Work(
    2,
    MUSIC,
    "a lullaby",
    "Rain",
    RAIN_TUNE,
    AFTERNOON - timedelta(days=3),
    "workshop",
    slot=2,
    reworked=1,
)
HUSH = Work(3, MUSIC, "a march", "Hush", "melody C4:4", AFTERNOON, "workshop", slot=1)
FEELINGS = "You feel calm."


def choosing(on_show=TUNES, works=(HUSH, RAIN)):
    return ChoosingContext(AFTERNOON, FEELINGS, ["rain"], on_show, works)


def taking_in(work=RAIN):
    if work.kind == PAINTING:
        picture = Picture(b"the picture", "image/webp")
        return TakingInContext(
            AFTERNOON, FEELINGS, (), PAINTINGS, work, picture=picture
        )
    tune, _ = read_tune(work.body)
    return TakingInContext(
        AFTERNOON,
        FEELINGS,
        (),
        TUNES,
        work,
        read_back=read_back(tune),
        how_it_goes=tune.describe(),
    )


def test_choosing_it_is_told_each_work_shown_by_its_number():
    prompt = choice_prompt(choosing())
    assert "Your tunes in the jukebox:\n" in prompt
    assert '1. "Hush", a march, made up earlier today\n' in prompt
    assert '2. "Rain", a lullaby, made up 3 days ago, reworked once' in prompt
    assert prompt.endswith("Answer with the number of the tune you choose as number.")
    painting = choice_prompt(choosing(PAINTINGS, (NOON,)))
    assert '1. "Noon", a sketch of the sun, painted 2 days ago' in painting
    system = choice_system_prompt(IDENTITY, PAINTINGS)
    assert "long velvet bench in your gallery" in system
    assert "choosing one to look at" in system


def test_taking_in_a_tune_it_is_read_back_with_how_it_goes():
    context = taking_in()
    prompt = taking_in_prompt(context)
    assert 'Your tune "Rain", a lullaby, made up 3 days ago, read back:' in prompt
    assert "\n".join(context.read_back) in prompt
    assert f"How it goes:\n- {context.how_it_goes[0]}" in prompt
    # It is told how the keyboard plays, to make sense of what is read back.
    assert HOW_TO_PLAY in taking_in_system_prompt(IDENTITY, TUNES)
    assert HOW_TO_PLAY not in taking_in_system_prompt(IDENTITY, PAINTINGS)


def test_taking_in_a_painting_it_is_shown_its_picture():
    prompt = taking_in_prompt(taking_in(NOON))
    assert (
        'The picture is your painting "Noon", a sketch of the sun, painted 2 days '
        "ago." in prompt
    )
    assert "read back" not in prompt


def test_its_choice_is_read_from_its_answer():
    works = (HUSH, RAIN)
    assert parse_choice(json.dumps({"number": 2}), works) == RAIN
    for number in (0, 3, True, "1"):
        assert parse_choice(json.dumps({"number": number}), works) is None
    assert parse_choice("not json", works) is None


def test_its_impression_is_read_from_its_answer_on_one_line_and_cut():
    said = json.dumps({"impression": "The ending\nlifts. "})
    assert parse_taking_in(said) == "The ending lifts."
    # Running long, it keeps the sentences that fit, never one cut partway.
    first = "The sun waits. "
    sentences = first + "The hill is a soft green slab. " * 20
    kept = parse_taking_in(json.dumps({"impression": sentences}))
    assert kept is not None and kept.startswith(first)
    assert kept.endswith("slab.") and len(kept) <= MOST_IMPRESSION_CHARS
    # One sentence too long on its own is cut at a word.
    long = parse_taking_in(json.dumps({"impression": "la " * 400}))
    assert long is not None and long.endswith("...")
    assert len(long.removesuffix("...")) <= MOST_IMPRESSION_CHARS


@pytest.mark.parametrize("text", ["", "not json", '{"impression": " "}', "{}"])
def test_an_impression_that_cannot_be_read_is_none(text):
    assert parse_taking_in(text) is None


def make(conn, client, allowance=3.0):
    budget = Budget(conn, ManualClock(AFTERNOON), allowance, PRICES)
    revisiter = ModelRevisiter(
        Brain(claude(client), budget), IDENTITY, rng=random.Random(1)
    )
    return revisiter, budget


def test_the_small_model_chooses_from_the_works_in_a_new_order(conn):
    client = FakeClient(fake_reply(json.dumps({"number": 1}), model=ROUTINE_MODEL))
    revisiter, budget = make(conn, client)
    chosen = revisiter.choose(choosing(works=(HUSH, RAIN, NOON)))
    [call] = client.messages.calls
    assert call["model"] == ROUTINE_MODEL
    assert call["output_config"]["format"]["schema"]["required"] == ["number"]
    # Its answer is read against the works in the order it was shown them.
    prompt = call["messages"][0]["content"]
    prompt = prompt if isinstance(prompt, str) else prompt[-1]["text"]
    first = next(line for line in prompt.splitlines() if line.startswith("1. "))
    assert first.startswith(f'1. "{chosen.title}"')
    assert budget.calls_today() == 1


def test_the_small_model_takes_a_painting_in_as_its_picture(conn):
    said = json.dumps({"impression": "Too bright."})
    client = FakeClient(fake_reply(said, model=ROUTINE_MODEL))
    revisiter, _ = make(conn, client)
    assert revisiter.take_in(taking_in(NOON)) == "Too bright."
    [call] = client.messages.calls
    [image, _] = call["messages"][0]["content"]
    assert image["type"] == "image"


def test_nothing_is_chosen_once_the_allowance_is_spent(conn):
    client = FakeClient()
    revisiter, _ = make(conn, client, allowance=0)
    assert revisiter.choose(choosing()) is None
    assert revisiter.take_in(taking_in()) is None
    assert client.messages.calls == []


def test_the_scripted_revisiter_takes_the_first_and_sits_with_it():
    scripted = ScriptedRevisiter()
    assert scripted.choose(choosing()) == HUSH
    assert scripted.choose(choosing(works=())) is None
    assert scripted.take_in(taking_in()) == 'It sat with "Rain" a while.'
