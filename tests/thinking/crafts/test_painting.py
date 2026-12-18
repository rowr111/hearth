"""Painting at the workshop's easel with the big model (see thinking.crafts.painting):
what it is shown, painting, stepping back to look at it, and reading the answers."""

import base64
import json
from dataclasses import replace
from datetime import datetime

import pytest
from fakes import PRICES, WRITING_MODEL, FakeClient, claude
from fakes import RESIDENT as IDENTITY
from fakes import reply as fake_reply

from hearth.making.paintings import MOST_SUBJECT_CHARS, Unread, painted, read_painting
from hearth.making.works import MOST_TITLE_CHARS, PAINTING, Work
from hearth.thinking.brain import Brain
from hearth.thinking.budget import WRITING_SHARE, Budget, Usage
from hearth.thinking.crafts.painting import (
    HANGING,
    SCRIPTED,
    LookContext,
    ModelPainter,
    Painted,
    PaintingContext,
    ScriptedPainter,
    look_prompt,
    paint_prompt,
    paint_system_prompt,
    parse_painted,
)
from hearth.thinking.crafts.workshop import MOST_IMPRESSION_CHARS, LookedBack
from hearth.thinking.prompts import AtWork
from hearth.town.clock import ManualClock

AFTERNOON = datetime(2026, 12, 2, 15).astimezone()
TEXT = "background #e9eef2\n# the sun\ncircle 760 220 80 fill #f2c14e"
PAINTED = Painted("a sketch", "Noon", "the sun over the hill", TEXT)
LAST = Work(
    id=7,
    kind=PAINTING,
    form="a sketch",
    title="The Pond",
    body="background #000000\nellipse 500 500 200 100 fill #5f8a99",
    made_at=AFTERNOON,
    place="workshop",
    subject="the pond at dusk",
)
OLDER = Work(
    id=6,
    kind=PAINTING,
    form="a study",
    title="Moss",
    body="circle 1 1 1 fill #000",
    made_at=AFTERNOON,
    place="workshop",
    subject="moss on a stone",
)


def context(doing="", interests=(), **more):
    at_work = AtWork(
        AFTERNOON, PAINTING, "You feel content.", doing=doing, interests=interests
    )
    return PaintingContext(at_work, **more)


def looking():
    painting, unread = read_painting(TEXT + "\ntriangle 1 2 3")
    return LookContext(PAINTED, painting, unread, painted(painting))


def make(conn, client, allowance=3.0):
    budget = Budget(conn, ManualClock(AFTERNOON), allowance, PRICES)
    return ModelPainter(Brain(claude(client), budget), IDENTITY), budget


def test_it_is_told_to_keep_to_a_gentle_town():
    system = paint_system_prompt(IDENTITY)
    assert "anyone, of any age, might look" in system


def test_it_is_told_how_long_a_title_and_a_subject_may_be():
    system = paint_system_prompt(IDENTITY)
    assert f"a title, under {MOST_TITLE_CHARS} characters" in system
    assert f"under {MOST_SUBJECT_CHARS} characters" in system


def test_it_is_shown_its_last_painting_whole_and_the_ones_before_by_title():
    prompt = paint_prompt(
        context(
            doing="painting at the easel",
            interests=["ponds"],
            last=LAST,
            earlier=[OLDER],
            resting=frozenset({"pond", "dusk"}),
        )
    )
    assert "You are painting at the easel." in prompt
    assert (
        'The last thing you painted:\n"The Pond", a sketch of the pond at dusk:'
        in prompt
    )
    assert "ellipse 500 500 200 100 fill #5f8a99" in prompt
    assert '- "Moss", of moss on a stone' in prompt
    assert "Resting for now" in prompt and "dusk and pond" in prompt
    assert "You have not painted anything before." not in prompt
    assert prompt.endswith('or "none" if it is about none of them.')


def test_it_says_which_of_what_it_is_into_a_painting_is_about():
    answer = {
        "form": "a sketch",
        "title": "Noon",
        "subject": "the sun over the hill",
        "painting": TEXT,
        "about": "ponds",
    }
    assert parse_painted(json.dumps(answer)) == replace(PAINTED, about="ponds")
    answer["about"] = "none"
    assert parse_painted(json.dumps(answer)) == PAINTED


def test_its_first_painting_says_so():
    assert "You have not painted anything before." in paint_prompt(context())
    assert "Resting" not in paint_prompt(context())


def test_looking_shows_its_lines_numbered_and_those_that_could_not_be_painted():
    prompt = look_prompt(looking())
    assert '"Noon", a sketch of the sun over the hill' in prompt
    assert (
        "background #e9eef2\n1: # the sun\n2: circle 760 220 80 fill #f2c14e" in prompt
    )
    assert '- "triangle 1 2 3": "triangle" is not a shape' in prompt


def test_the_big_model_paints_then_looks_at_the_picture(conn):
    made = json.dumps(
        {"form": "a sketch", "title": "Noon", "subject": "the sun", "painting": TEXT}
    )
    looked = json.dumps(
        {
            "impression": "Too plain.",
            "title": "Noon Sun",
            "changes": [{"line": 1, "becomes": ""}],
            "add": "",
            "hang": True,
            "take_down": 0,
        }
    )
    client = FakeClient(
        fake_reply(made, model=WRITING_MODEL), fake_reply(looked, model=WRITING_MODEL)
    )
    painter, budget = make(conn, client)
    assert painter.paint(context()) == Painted("a sketch", "Noon", "the sun", TEXT)
    look = looking()
    assert painter.look(look) == LookedBack(
        "Too plain.", "Noon Sun", {1: ""}, "", show=True
    )
    paint_call, look_call = client.beta.messages.calls
    for call in (paint_call, look_call):
        assert call["model"] == WRITING_MODEL
        assert call["output_config"]["effort"] == "medium"
    assert paint_call["output_config"]["format"]["schema"]["required"] == [
        "form",
        "title",
        "subject",
        "painting",
        "about",
    ]
    # It sees the picture, before what it is told of it.
    picture, said = look_call["messages"][0]["content"]
    assert picture["type"] == "image"
    assert picture["source"]["media_type"] == "image/webp"
    assert base64.b64decode(picture["source"]["data"]) == look.picture
    assert said["text"].startswith("The picture is your painting")
    assert budget.calls_today() == 2


def test_it_does_not_paint_once_the_big_model_is_past_its_share(conn):
    client = FakeClient()
    painter, budget = make(conn, client, allowance=1.0)
    assert painter.can_paint()
    # Spending most of the day on the big model leaves the small one room, but not
    # for painting.
    while budget.spent_today() < WRITING_SHARE:
        budget.record(WRITING_MODEL, Usage(100_000, 10_000))
    assert not painter.can_paint()
    assert painter.paint(context()) is None
    assert client.messages.calls == client.beta.messages.calls == []


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        '{"form": "a sketch", "title": "Noon", "subject": "the sun"}',
        '{"form": "a sketch", "title": " ", "subject": "the sun", "painting": "x"}',
        '{"form": 3, "title": "Noon", "subject": "the sun", "painting": "x"}',
    ],
)
def test_a_painting_it_did_not_answer_as_asked_is_not_read(answer):
    assert parse_painted(answer) is None


def test_what_it_made_of_its_painting_is_read_and_kept_short():
    answer = json.dumps(
        {
            "impression": " " + "x" * 500,
            "title": " Noon ",
            "changes": [
                {"line": 2, "becomes": ""},
                {"line": 3, "becomes": "circle 1 1 1 fill #fff"},
            ],
            "add": "a",
            "hang": True,
            "take_down": 4,
        }
    )
    assert HANGING.look_back(answer) == LookedBack(
        "x" * MOST_IMPRESSION_CHARS,
        "Noon",
        {2: "", 3: "circle 1 1 1 fill #fff"},
        "a",
        show=True,
        take_down=4,
    )


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        '{"impression": "ok", "title": "Noon", "changes": "1", "add": ""}',
        '{"impression": "ok", "title": "Noon", "changes": [1], "add": ""}',
        (
            '{"impression": "ok", "title": "Noon", '
            '"changes": [{"line": true, "becomes": ""}], "add": ""}'
        ),
        (
            '{"impression": "ok", "title": "Noon", '
            '"changes": [{"line": 1, "becomes": 2}], "add": ""}'
        ),
        '{"impression": "ok", "title": "Noon", "changes": []}',
        # Never asked for its thoughts, which Anthropic's filter refuses.
        '{"thoughts": "ok", "title": "Noon", "changes": [], "add": ""}',
    ],
)
def test_a_look_it_did_not_answer_as_asked_is_not_read(answer):
    assert HANGING.look_back(answer) is None


def test_the_scripted_painter_paints_a_subject_not_resting_under_a_new_title():
    painter = ScriptedPainter()
    first = painter.paint(context())
    assert first is not None and first.subject == SCRIPTED[0][0]
    read_painting(first.text)
    taken = Work(
        1,
        PAINTING,
        "a sketch",
        first.title,
        first.text,
        AFTERNOON,
        "workshop",
        subject=first.subject,
    )
    second = painter.paint(context(last=taken, resting=frozenset({"hill"})))
    assert second is not None
    assert second.subject == SCRIPTED[1][0]
    assert second.title != first.title or second.subject != first.subject
    assert painter.look(LookContext(first, *read_painting(first.text), b"")) is None


def test_lines_it_could_not_paint_are_shown_by_what_they_said():
    look = LookContext(
        PAINTED, read_painting(TEXT)[0], [Unread(4, "star 1 2", "no")], b""
    )
    assert '- "star 1 2": no' in look_prompt(look)


def test_looking_shows_the_gallery_s_walls_and_asks_whether_to_hang_it():
    look = looking()
    prompt = look_prompt(replace(look, hanging={2: LAST}))
    assert "The 6 frames on your gallery's wall, left to right:" in prompt
    assert '1: empty\n2: "The Pond", of the pond at dusk\n3: empty' in prompt
    assert (
        "As hang, whether to hang it in your gallery, for anyone who visits to see; "
        "whatever does not hang is kept in the gallery's art storage. "
        "As take_down, 0, as there is a frame free."
    ) in prompt
    full = look_prompt(replace(look, hanging=dict.fromkeys(range(1, 7), LAST)))
    assert (
        "As take_down, as every frame is full, the number of the frame whose "
        "painting goes to art storage to make room for this one, if you hang it "
        "(0 if you do not)."
    ) in full
