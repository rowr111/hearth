"""Making up a tune at the workshop's keyboard with the big model (see
thinking.composing): what it is shown, composing, going back over it, and reading
the answers."""

import json
from dataclasses import replace
from datetime import datetime

import pytest
from fakes import PRICES, WRITING_MODEL, FakeClient, claude
from fakes import RESIDENT as IDENTITY
from fakes import reply as fake_reply

from hearth.making.tunes import IN_JUKEBOX, MOST_REWORKINGS, describe, read_tune
from hearth.making.works import MOST_TITLE_CHARS, MUSIC, Work
from hearth.thinking.budget import WRITING_SHARE, Budget, Usage
from hearth.thinking.composing import (
    SCRIPTED,
    Composed,
    ListenContext,
    Listened,
    ModelComposer,
    ScriptedComposer,
    TuneContext,
    compose_prompt,
    compose_system_prompt,
    listen_prompt,
    listen_system_prompt,
    parse_composed,
    parse_listened,
)
from hearth.town.clock import ManualClock

AFTERNOON = datetime(2026, 12, 3, 15).astimezone()
TEXT = "sound bell\ntempo 92\n# rising\nmelody E5:1 G5:1 A5:2\nunder [C3 G3]:4"
COMPOSED = Composed("a lullaby", "Rain", TEXT)
LAST = Work(
    id=7,
    kind=MUSIC,
    form="a lullaby",
    title="Rain on the Roof",
    body="sound piano\ntempo 80\nmelody C4:4",
    made_at=AFTERNOON,
    place="workshop",
)
OLDER = Work(
    id=6,
    kind=MUSIC,
    form="a march",
    title="Steps",
    body="sound organ\ntempo 120\nmelody C4:1",
    made_at=AFTERNOON,
    place="workshop",
)


def context(**more):
    return TuneContext(AFTERNOON, "You feel content.", **more)


def listening():
    tune, unread = read_tune(TEXT + "\nmelody C9:1")
    return ListenContext(COMPOSED, tune, unread, describe(tune))


def make(conn, client, allowance=3.0):
    budget = Budget(conn, ManualClock(AFTERNOON), allowance, PRICES)
    return ModelComposer(claude(client), IDENTITY, budget), budget


def test_it_is_told_how_to_play_and_to_keep_to_a_gentle_town():
    system = compose_system_prompt(IDENTITY)
    assert "You are at the battered old keyboard in your workshop" in system
    assert "anyone, of any age, might listen" in system
    assert "never a tune you know, of anyone else's" in system
    assert f"a title, under {MOST_TITLE_CHARS} characters" in system
    assert "piano, organ, bell, pluck and flute" in system
    assert "melody NOTES..." in system and "under NOTES..." in system
    assert "from 1/8 to 8 beats" in system


def test_it_is_shown_its_last_tune_whole_and_the_ones_before_by_title():
    prompt = compose_prompt(
        context(
            doing="making up a tune at the old keyboard", last=LAST, earlier=[OLDER]
        )
    )
    assert "You are making up a tune at the old keyboard." in prompt
    assert (
        'The last tune you made up:\n"Rain on the Roof", a lullaby:\n'
        "sound piano\ntempo 80\nmelody C4:4"
    ) in prompt
    assert '- "Steps", a march' in prompt
    assert "You have not made up a tune before." not in prompt
    assert "you may rework it" not in prompt
    assert prompt.endswith(
        "Answer with its form, its title and the tune itself, and 0 as rework. "
        'As about, answer "none".'
    )


def test_its_first_tune_says_so():
    assert "You have not made up a tune before." in compose_prompt(context())


def test_it_may_rework_a_tune_it_is_offered_each_whole_by_its_number():
    system = compose_system_prompt(IDENTITY)
    assert "you may rework one of them instead" in system
    assert f"reworked at most {MOST_REWORKINGS} times" in system
    reworked = replace(OLDER, reworked=2)
    prompt = compose_prompt(
        context(last=LAST, earlier=[reworked], to_rework=[LAST, reworked])
    )
    # Its last tune, shown whole already, is offered by its number where it is.
    assert (
        'The last tune you made up:\n1. "Rain on the Roof", a lullaby '
        "(you may rework it):\nsound piano"
    ) in prompt
    assert (
        "Tunes of yours you may go back to and rework, by number:\n\n"
        '2. "Steps", a march (you may rework it, reworked 2 times already):\n'
        "sound organ\ntempo 120\nmelody C4:1"
    ) in prompt
    assert prompt.endswith(
        "and as rework, the number of the tune you went back to, or 0 for a new one. "
        'As about, answer "none".'
    )


def test_going_back_over_a_reworking_says_what_it_reworked():
    look = replace(listening(), reworks=LAST)
    assert listen_prompt(look).startswith(
        'Your tune, "Rain", a lullaby, reworked from your tune "Rain on the Roof", '
        "read back:"
    )


@pytest.mark.parametrize(("rework", "read"), [(2, 2), (0, 0), ("2", 0), (True, 0)])
def test_which_tune_it_reworked_is_read_and_anything_else_is_a_new_one(rework, read):
    answer = {"form": "a lullaby", "title": "Rain", "tune": TEXT, "rework": rework}
    assert parse_composed(json.dumps(answer)) == replace(COMPOSED, rework=read)


def test_it_says_which_of_what_it_is_into_a_tune_is_about():
    asked = compose_prompt(context(interests=["rain (a hobby)"]))
    assert asked.endswith('or "none" if it is about none of them.')
    answer = {
        "form": "a lullaby",
        "title": "Rain",
        "tune": TEXT,
        "rework": 0,
        "about": "rain",
    }
    assert parse_composed(json.dumps(answer)) == replace(COMPOSED, about="rain")


def test_going_back_over_it_shows_its_lines_numbered_and_how_it_goes():
    system = listen_system_prompt(IDENTITY)
    assert "You cannot hear it" in system
    look = listening()
    prompt = listen_prompt(look)
    assert prompt.startswith('Your tune, "Rain", a lullaby, read back:')
    assert (
        "sound bell\ntempo 92\n1: # rising\n2: melody E5:1 G5:1 A5:2\n"
        "3: under [C3 G3]:4"
    ) in prompt
    assert '- "melody C9:1": C9 is above C7' in prompt
    assert "How it goes:\n" + "\n".join(f"- {d}" for d in look.description) in prompt
    assert 'any lines to play after all the rest ("" for none).' in prompt


def test_going_back_over_it_shows_the_jukebox_and_asks_whether_to_put_it_in():
    look = replace(listening(), jukebox={2: LAST})
    prompt = listen_prompt(look)
    assert f"The {IN_JUKEBOX} places in your gallery's jukebox:" in prompt
    assert '1: empty\n2: "Rain on the Roof", a lullaby\n3: empty' in prompt
    assert prompt.endswith(
        "As jukebox, whether to put it in your gallery's jukebox, for anyone who "
        "visits to play; whatever is not in it is kept in the record crate beside "
        "it. As take_out, 0, as there is a place free."
    )
    full = listen_prompt(
        replace(look, jukebox=dict.fromkeys(range(1, IN_JUKEBOX + 1), LAST))
    )
    assert full.endswith(
        "As take_out, as every place is full, the number of the place whose tune "
        "goes to the record crate to make room for this one, if you put it in "
        "(0 if you do not)."
    )


def test_a_reworking_of_a_tune_in_the_jukebox_is_told_it_takes_its_place():
    shown = replace(LAST, slot=5)
    prompt = listen_prompt(replace(listening(), reworks=shown, jukebox={5: shown}))
    assert prompt.endswith(
        'Your tune "Rain on the Roof" is in place 5 of your jukebox, so this '
        "version takes its place there: as jukebox, true; as take_out, 0."
    )


def test_the_big_model_composes_then_goes_back_over_it(conn):
    made = json.dumps({"form": "a lullaby", "title": "Rain", "tune": TEXT, "rework": 0})
    listened = json.dumps(
        {
            "impression": "Too short.",
            "title": "Rain on the Roof",
            "changes": [{"line": 1, "becomes": ""}],
            "add": "melody G4:4",
            "jukebox": True,
            "take_out": 3,
        }
    )
    client = FakeClient(
        fake_reply(made, model=WRITING_MODEL),
        fake_reply(listened, model=WRITING_MODEL),
    )
    composer, budget = make(conn, client)
    assert composer.compose(context()) == COMPOSED
    assert composer.listen(listening()) == Listened(
        "Too short.", "Rain on the Roof", {1: ""}, "melody G4:4", True, 3
    )
    compose_call, listen_call = client.beta.messages.calls
    for call in (compose_call, listen_call):
        assert call["model"] == WRITING_MODEL
        assert call["output_config"]["effort"] == "medium"
    assert compose_call["output_config"]["format"]["schema"]["required"] == [
        "form",
        "title",
        "tune",
        "rework",
        "about",
    ]
    assert listen_call["output_config"]["format"]["schema"]["required"] == [
        "impression",
        "title",
        "changes",
        "add",
        "jukebox",
        "take_out",
    ]
    assert budget.calls_today() == 2


def test_it_does_not_play_once_the_big_model_is_past_its_share(conn):
    client = FakeClient()
    composer, budget = make(conn, client, allowance=1.0)
    assert composer.can_play()
    while budget.spent_today() < WRITING_SHARE:
        budget.record(WRITING_MODEL, Usage(100_000, 10_000))
    assert not composer.can_play()
    assert composer.compose(context()) is None
    assert client.messages.calls == client.beta.messages.calls == []


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        '{"form": "a lullaby", "title": "Rain"}',
        '{"form": "a lullaby", "title": " ", "tune": "melody C4:1"}',
        '{"form": 3, "title": "Rain", "tune": "melody C4:1"}',
    ],
)
def test_a_tune_it_did_not_answer_as_asked_is_not_read(answer):
    assert parse_composed(answer) is None


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        '{"impression": "ok", "title": "Rain", "changes": "1", "add": ""}',
        '{"impression": "ok", "title": "Rain", "changes": []}',
        '{"impression": "ok", "title": "Rain", "changes": [], "add": ""}',
        (
            '{"impression": "ok", "title": "Rain", "changes": [], "add": "", '
            '"jukebox": "yes", "take_out": 0}'
        ),
        (
            '{"impression": "ok", "title": "Rain", "changes": [], "add": "", '
            '"jukebox": true, "take_out": true}'
        ),
    ],
)
def test_going_over_it_not_answered_as_asked_is_not_read(answer):
    assert parse_listened(answer) is None


def test_the_scripted_composer_plays_a_plain_tune_under_a_new_title():
    composer = ScriptedComposer()
    first = composer.compose(context())
    assert first == Composed("a little tune", "A little tune, 1", SCRIPTED)
    tune, unread = read_tune(SCRIPTED)
    assert unread == [] and tune.text() == SCRIPTED
    played = Work(8, MUSIC, "a little tune", first.title, SCRIPTED, AFTERNOON, "home")
    second = composer.compose(context(last=played))
    assert second is not None and second.title == "A little tune, 2"
    assert composer.listen(listening()) is None
