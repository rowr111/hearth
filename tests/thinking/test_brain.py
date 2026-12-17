"""Asking the model through a Brain, with a fake provider: these tests never call
the real API. Claude's own side is in providers/test_claude.py."""

import logging
from datetime import datetime

import pytest
from fakes import PRICES, ROUTINE_MODEL, WRITING_MODEL, FakeProvider

from hearth import storage
from hearth.thinking.brain import Brain, Question
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.providers.request import Answer, Picture, Request, Unreachable
from hearth.town.clock import ManualClock

NOW = datetime(2026, 11, 28, 14).astimezone()
REQUEST = Request(ROUTINE_MODEL, "Be brief.", "Say hello.", 100, "low")
USED = Usage(input_tokens=1000, output_tokens=200)


@pytest.fixture
def budget(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Budget(conn, ManualClock(NOW), 3.0, PRICES)
    conn.close()


def test_a_good_answer_is_its_text_and_each_attempt_is_paid_for(budget):
    billed = ((WRITING_MODEL, USED), (ROUTINE_MODEL, USED))
    provider = FakeProvider(Answer("Hello there.", "done", "end"), billed=billed)
    assert Brain(provider, budget).ask(REQUEST, "write") == "Hello there."
    assert provider.requests == [REQUEST]
    assert budget.calls_today() == 2
    assert budget.spent_today() == pytest.approx(
        PRICES.cost(WRITING_MODEL, USED) + PRICES.cost(ROUTINE_MODEL, USED)
    )


def test_a_model_whose_price_is_not_known_is_priced_as_the_one_asked_for(budget):
    answer = Answer("Hello.", "done", "end")
    provider = FakeProvider(answer, billed=(("somewhere-9", USED),))
    Brain(provider, budget).ask(REQUEST, "write")
    assert budget.spent_today() == pytest.approx(PRICES.cost(ROUTINE_MODEL, USED))


def test_translating_is_paid_for_as_translating(budget):
    answer = Answer("Done.", "done", "end")
    provider = FakeProvider(answer, billed=((ROUTINE_MODEL, USED),))
    Brain(provider, budget).ask(REQUEST, "translate", translating=True)
    assert budget.translating_today() == pytest.approx(PRICES.cost(ROUTINE_MODEL, USED))


@pytest.mark.parametrize("stopped", ["refused", "cut short"])
def test_an_answer_that_stopped_early_is_none_but_still_paid_for(
    budget, caplog, stopped
):
    answer = Answer("Half of it", stopped, "its own reason")
    provider = FakeProvider(answer, billed=((ROUTINE_MODEL, USED),))
    with caplog.at_level(logging.WARNING):
        assert Brain(provider, budget).ask(REQUEST, "write") is None
    assert budget.calls_today() == 1
    assert "Could not write: the answer stopped early (its own reason)." in caplog.text


def test_a_whole_answer_comes_back_however_it_stopped(budget):
    answer = Answer("", "cut short", "pause_turn", searches=2)
    brain = Brain(FakeProvider(answer), budget)
    assert brain.call(REQUEST, "look something up") is answer


def test_a_model_that_cannot_be_reached_raises_and_costs_nothing(budget):
    with pytest.raises(Unreachable):
        Brain(FakeProvider(Unreachable()), budget).ask(REQUEST, "write")
    assert budget.calls_today() == 0


def test_a_caller_that_carries_on_without_it_gets_none_instead(budget):
    unreached = Brain(FakeProvider(Unreachable()), budget)
    assert unreached.ask_or_none(REQUEST, "write") is None
    answered = Brain(FakeProvider(Answer("Hello there.", "done", "end")), budget)
    assert answered.ask_or_none(REQUEST, "write") == "Hello there."


def test_writing_uses_the_big_model_then_the_small_one_then_none(budget, caplog):
    brain = Brain(FakeProvider(), budget)
    assert brain.writing_model("write") == WRITING_MODEL
    big_spend = Usage(input_tokens=24_000_000, output_tokens=0)  # $2.40 of $3
    budget.record(ROUTINE_MODEL, big_spend)
    # Past the big share.
    assert brain.writing_model("write") == ROUTINE_MODEL
    assert "Too tired" not in caplog.text
    budget.record(ROUTINE_MODEL, big_spend)
    with caplog.at_level(logging.INFO):
        assert brain.writing_model("write") is None
    assert "Too tired to write: the day's allowance is spent." in caplog.text


def test_a_call_is_allowed_while_the_allowance_allows_its_model(budget, caplog):
    brain = Brain(FakeProvider(), budget)
    assert brain.allowed(WRITING_MODEL, "paint")
    budget.record(ROUTINE_MODEL, Usage(input_tokens=24_000_000, output_tokens=0))
    with caplog.at_level(logging.INFO):
        assert not brain.allowed(WRITING_MODEL, "paint")
        assert brain.allowed(ROUTINE_MODEL, "read")
    assert caplog.messages == ["Too tired to paint: the day's allowance is spent."]


def test_the_big_model_is_asked_at_medium_effort(budget):
    provider = FakeProvider(Answer("{}", "done", "end"))
    question = Question("Be kind.", "Play.", 100, {}, "make up a tune", "play")
    assert Brain(provider, budget).ask_big_model(question) == "{}"
    [request] = provider.requests
    assert (request.model, request.effort, request.max_tokens) == (
        WRITING_MODEL,
        "medium",
        100,
    )


def test_the_big_model_is_not_asked_past_its_share_nor_when_unreachable(budget, caplog):
    question = Question("s", "p", 100, {}, "x", "play")
    assert Brain(FakeProvider(Unreachable()), budget).ask_big_model(question) is None
    while budget.allows(WRITING_MODEL):
        budget.record(ROUTINE_MODEL, Usage(1_000_000, 100_000))
    provider = FakeProvider()
    brain = Brain(provider, budget)
    assert not brain.can_ask_big_model()
    with caplog.at_level(logging.INFO):
        assert brain.ask_big_model(question) is None
    assert provider.requests == []
    assert "Too tired to play: the day's allowance is spent." in caplog.text


def test_the_small_model_is_asked_at_low_effort_with_or_without_a_shape(budget):
    provider = FakeProvider(Answer("A note.", "done", "end"))
    question = Question("s", "p", 50, None, "note", "note it")
    assert Brain(provider, budget).ask_small_model(question) == "A note."
    [request] = provider.requests
    assert (request.model, request.effort, request.schema) == (
        ROUTINE_MODEL,
        "low",
        None,
    )


def test_the_small_model_is_shown_a_picture_to_look_at(budget):
    provider = FakeProvider(Answer("Bright.", "done", "end"))
    picture = Picture(b"a painting", "image/webp")
    question = Question("s", "p", 50, None, "x", "look", image=picture)
    Brain(provider, budget).ask_small_model(question)
    [request] = provider.requests
    assert request.image == picture


def test_the_small_model_is_not_asked_once_the_allowance_is_spent(budget, caplog):
    budget.record(ROUTINE_MODEL, Usage(input_tokens=30_000_000, output_tokens=0))
    provider = FakeProvider()
    question = Question("s", "p", 50, {}, "x", "read")
    with caplog.at_level(logging.INFO):
        assert Brain(provider, budget).ask_small_model(question) is None
    assert provider.requests == []
    assert "Too tired to read: the day's allowance is spent." in caplog.text


@pytest.mark.parametrize("stopped", ["done", "refused"])
def test_a_whole_answer_done_or_refused_comes_back(budget, stopped):
    answer = Answer("", stopped, "end")
    assert Brain(FakeProvider(answer), budget).call_or_none(REQUEST, "check") is answer


def test_an_answer_cut_short_or_no_answer_at_all_is_none(budget, caplog):
    cut = Brain(FakeProvider(Answer("Half", "cut short", "max_tokens")), budget)
    with caplog.at_level(logging.WARNING):
        assert cut.call_or_none(REQUEST, "check a note") is None
    assert "Could not check a note: the answer stopped early (max_tokens)." in (
        caplog.text
    )
    unreached = Brain(FakeProvider(Unreachable()), budget)
    assert unreached.call_or_none(REQUEST, "x") is None
