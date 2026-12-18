"""Writing something of its own at the desk (see thinking.crafts.pieces): what the
resident is given, what it answers, and the writers that ask for it; with a fake
client, so these never call the real API."""

import json
from datetime import datetime, timedelta

import pytest
from fakes import PRICES, WRITING_MODEL, FakeClient, claude
from fakes import RESIDENT as IDENTITY
from fakes import reply as fake_reply

from hearth.making.works import MOST_OPEN, WRITING, Serial, Work
from hearth.remembering.memory import FeedEntry
from hearth.resident.crafts import PracticeNote
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget
from hearth.thinking.crafts.pieces import (
    PIECE_SCHEMA,
    OpenSerial,
    PieceContext,
    PieceText,
    parse_piece,
    piece_prompt,
    piece_system_prompt,
)
from hearth.thinking.prompts import AtWork
from hearth.thinking.writer import ModelWriter, ScriptedWriter
from hearth.town.clock import ManualClock

EVENING = datetime(2026, 11, 27, 21).astimezone()


def work(title, body, minutes_ago=60, form="a poem", serial=None, part=None):
    at = EVENING - timedelta(minutes=minutes_ago)
    return Work(1, "writing", form, title, body, at, "home", serial, part)


LANTERN = Serial(
    id=4,
    title="The Lantern Keeper",
    form="a little fiction",
    summary="A lamp is lit, and a bridge is crossed.",
    started_at=EVENING - timedelta(days=2),
    written_at=EVENING - timedelta(days=1),
    parts=2,
)


def context(interests=(), practice_notes=(), **more):
    at_work = AtWork(
        now=EVENING,
        craft=WRITING,
        today=[
            FeedEntry(1, EVENING - timedelta(hours=2), "noticed", "saw a heron"),
            FeedEntry(2, EVENING - timedelta(hours=1), "did", "started writing"),
        ],
        feelings="You feel calm.",
        doing="writing at the desk",
        interests=interests,
        practice_notes=practice_notes,
    )
    return PieceContext(at_work, **more)


def answer(**more):
    answered = {
        "form": "a poem",
        "title": "Heron",
        "text": "Grey and still.",
        "serial": "none",
        "serial_title": "",
        "so_far": "",
        "finished": False,
        "put_down": "none",
        "about": "none",
    }
    return json.dumps({**answered, **more})


# --- The prompts ------------------------------------------------------------------


def test_the_prompt_holds_its_day_and_its_own_writing():
    text = piece_prompt(
        context(
            interests=["herons"],
            practice_notes=[PracticeNote(EVENING, "writing", "Shorter lines work.")],
            last=work("Moss", "Moss on the stones."),
            older=work("The Lamp", "The lamp hums low.", minutes_ago=3000),
            titles=["Rain", "Spoons"],
        )
    )
    assert "You are writing at the desk." in text
    assert "saw a heron" in text
    assert "started writing" not in text
    assert "herons" in text
    assert "Shorter lines work." in text
    assert "The last thing you wrote:" in text
    assert "Moss on the stones." in text
    assert "Something you wrote before that:" in text
    assert "The lamp hums low." in text
    assert "- Rain" in text
    assert "You have not written anything of your own before." not in text
    assert text.endswith('or "none" if it is about none of them.')


def test_the_prompt_shows_each_open_serial_by_its_summary_and_last_part():
    last = work("The Bridge", "Then the bridge.", serial=4, part=2)
    text = piece_prompt(context(serials=[OpenSerial(LANTERN, last)], may_begin=False))
    assert 'Number 4: "The Lantern Keeper" (a little fiction), 2 parts so far.' in text
    assert "So far: A lamp is lit, and a bridge is crossed." in text
    assert "Then the bridge." in text
    assert f"You have {MOST_OPEN} serials open" in text


def test_the_first_time_it_is_told_it_has_written_nothing_yet():
    assert "You have not written anything of your own before." in piece_prompt(
        context()
    )


def test_the_system_prompt_sets_limits():
    text = piece_system_prompt(IDENTITY)
    assert "up to 600 words" in text
    assert "Never write links" in text
    for word in ("assistant", "user"):
        assert word not in text.lower()


# --- Reading the answer -----------------------------------------------------------


def test_a_piece_on_its_own():
    assert parse_piece(answer(text="  Grey and still.\n"), {4}) == PieceText(
        "a poem", "Heron", "Grey and still."
    )


def test_beginning_a_serial():
    piece = parse_piece(
        answer(serial="new", serial_title="Heron Days", so_far="A heron came."), {4}
    )
    assert piece is not None
    assert (piece.new_serial, piece.serial, piece.so_far) == (
        "Heron Days",
        None,
        "A heron came.",
    )


def test_going_on_with_a_serial_and_putting_another_down():
    piece = parse_piece(
        answer(serial="#4", so_far="All of it.", finished=True, put_down="7"), {4, 7}
    )
    assert piece is not None
    assert (piece.serial, piece.finished, piece.put_down) == (4, True, 7)


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        answer(title=""),
        answer(text=" "),
        answer(finished="yes"),
        answer(serial="9", so_far="On."),
        answer(serial="4", so_far=""),
        answer(serial="new", serial_title="", so_far="On."),
        answer(serial="new", serial_title="Heron Days", so_far=""),
        answer(put_down="9"),
        answer(serial="4", so_far="On.", put_down="4"),
    ],
)
def test_an_answer_that_cannot_be_read_is_refused(text):
    assert parse_piece(text, {4}) is None


@pytest.mark.parametrize(
    ("about", "read"),
    [("herons", "herons"), ("herons (a hobby)", "herons"), ("none", None)],
)
def test_it_says_which_of_what_it_is_into_a_piece_is_about(about, read):
    piece = parse_piece(answer(about=about), {4})
    assert piece is not None
    assert piece.about == read


def test_a_piece_on_its_own_finishes_nothing_and_keeps_no_summary():
    piece = parse_piece(answer(finished=True, so_far="Stray."), {4})
    assert piece is not None
    assert (piece.finished, piece.so_far) == (False, "")


# --- The writers ------------------------------------------------------------------


def test_the_scripted_writer_writes_something_not_written_lately():
    first = ScriptedWriter().write_piece(context())
    assert first is not None
    second = ScriptedWriter().write_piece(context(last=work(first.title, first.text)))
    assert second is not None
    assert second.title != first.title


def test_the_big_model_writes_with_a_fixed_answer_shape(conn):
    client = FakeClient(
        fake_reply(
            answer(serial="4", so_far="On it goes."),
            WRITING_MODEL,
            "end_turn",
            input_tokens=2000,
            output_tokens=600,
        )
    )
    budget = Budget(conn, ManualClock(EVENING), 3.0, PRICES)
    writer = ModelWriter(Brain(claude(client), budget), IDENTITY)
    piece = writer.write_piece(context(serials=[OpenSerial(LANTERN, None)]))
    assert piece is not None
    assert (piece.serial, piece.so_far) == (4, "On it goes.")
    # The big model, as it writes, through the beta endpoint (see providers.claude).
    [call] = client.beta.messages.calls
    assert call["model"] == WRITING_MODEL
    assert call["output_config"]["format"]["schema"] == PIECE_SCHEMA


def test_nothing_is_written_when_the_allowance_is_spent(conn):
    client = FakeClient()
    budget = Budget(conn, ManualClock(EVENING), 0, PRICES)
    writer = ModelWriter(Brain(claude(client), budget), IDENTITY)
    assert writer.write_piece(context()) is None
    assert client.messages.calls == client.beta.messages.calls == []
