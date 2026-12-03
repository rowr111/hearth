"""What making something in the workshop shares, at the easel and the keyboard (see
thinking.workshop): its day as it sits down to make something, asking the big
model only, and reading what it would mend."""

import logging
from datetime import datetime, timedelta

import pytest
from fakes import PRICES, ROUTINE_MODEL, WRITING_MODEL, FakeProvider

from hearth.remembering.memory import FeedEntry
from hearth.resident.crafts import PracticeNote
from hearth.thinking.budget import WRITING_SHARE, Budget, Usage
from hearth.thinking.composing import TuneContext
from hearth.thinking.providers.request import Answer, Unreachable
from hearth.thinking.workshop import (
    FEED_LINES,
    MOST_IMPRESSION_CHARS,
    Mending,
    ask_big_model,
    day_lines,
    mending_ask,
    parse_mending,
)
from hearth.town.clock import ManualClock

AFTERNOON = datetime(2026, 12, 3, 15).astimezone()


def test_its_day_is_told_with_its_notes_on_the_craft():
    today = [
        FeedEntry(1, AFTERNOON - timedelta(hours=2), "did", "started a walk"),
        FeedEntry(2, AFTERNOON - timedelta(hours=1), "noticed", "rain on the roof"),
    ]
    note = PracticeNote(AFTERNOON - timedelta(days=1), "music", "Slower is better.")
    context = TuneContext(
        AFTERNOON,
        "You feel content.",
        doing="making up a tune at the old keyboard",
        today=today,
        known=["the workshop is cozy"],
        interests=["rain"],
        threads=["mending the pocket watch"],
        practice_notes=[note],
    )
    lines = day_lines(context, "music")
    assert lines[1] == "You are making up a tune at the old keyboard."
    # What it only started is left out.
    assert "Today so far:" in lines
    assert not [line for line in lines if "started" in line]
    assert [line for line in lines if "rain on the roof" in line]
    assert "You feel content." in lines
    assert "- the workshop is cozy" in lines
    assert "What you are into: rain." in lines
    assert "- mending the pocket watch" in lines
    assert "Your latest notes on music:" in lines
    assert lines[-1].endswith(": Slower is better.")


def test_only_so_much_of_its_day_is_told():
    today = [
        FeedEntry(n, AFTERNOON, "did", f"went on {n}") for n in range(FEED_LINES + 5)
    ]
    lines = day_lines(TuneContext(AFTERNOON, "You feel content.", today=today), "x")
    told = [line for line in lines if "went on" in line]
    assert len(told) == FEED_LINES
    assert told[-1].endswith(f"went on {FEED_LINES + 4}")


@pytest.fixture
def budget(conn):
    return Budget(conn, ManualClock(AFTERNOON), 1.0, PRICES)


def test_the_big_model_is_asked_at_medium_effort(budget):
    provider = FakeProvider(Answer("{}", "done", "end"))
    text = ask_big_model(
        provider, budget, "Be kind.", "Play.", 100, {}, "make up a tune", "play"
    )
    assert text == "{}"
    [request] = provider.requests
    assert (request.model, request.effort, request.max_tokens) == (
        WRITING_MODEL,
        "medium",
        100,
    )


def test_the_big_model_is_not_asked_past_its_share_nor_when_unreachable(budget, caplog):
    provider = FakeProvider(Unreachable())
    assert ask_big_model(provider, budget, "s", "p", 100, {}, "x", "play") is None
    while budget.spent_today() < WRITING_SHARE:
        budget.record(ROUTINE_MODEL, Usage(1_000_000, 100_000))
    provider = FakeProvider()
    with caplog.at_level(logging.INFO):
        assert ask_big_model(provider, budget, "s", "p", 100, {}, "x", "play") is None
    assert provider.requests == []
    assert "Too tired to play: the day's allowance is spent." in caplog.text


def test_what_it_would_mend_is_read_and_its_impression_kept_short():
    data = {
        "impression": " " + "x" * 500,
        "title": " Rain ",
        "changes": [{"line": 2, "becomes": ""}],
        "add": "melody C4:1",
        "more": True,
    }
    assert parse_mending(data) == Mending(
        "x" * MOST_IMPRESSION_CHARS, "Rain", {2: ""}, "melody C4:1"
    )
    with pytest.raises(TypeError):
        parse_mending({**data, "changes": [{"line": "2", "becomes": ""}]})
    with pytest.raises(KeyError):
        parse_mending({"impression": "ok", "title": "Rain", "changes": []})


def test_it_is_asked_where_added_lines_go():
    asked = mending_ask("play after all the rest")
    assert asked.startswith("As changes, any lines to change where they are")
    assert asked.endswith('any lines to play after all the rest ("" for none).')
