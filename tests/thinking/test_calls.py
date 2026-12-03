"""Calling the model through a provider, with a fake one: these tests never call
the real API. Claude's own side is in providers/test_claude.py."""

import logging
from datetime import datetime

import pytest
from fakes import PRICES, ROUTINE_MODEL, WRITING_MODEL, FakeProvider

from hearth import storage
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.calls import allowed, ask, ask_or_none, call, writing_model
from hearth.thinking.providers.request import Answer, Request, Unreachable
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
    assert ask(provider, budget, REQUEST, "write") == "Hello there."
    assert provider.requests == [REQUEST]
    assert budget.calls_today() == 2
    assert budget.spent_today() == pytest.approx(
        PRICES.cost(WRITING_MODEL, USED) + PRICES.cost(ROUTINE_MODEL, USED)
    )


def test_a_model_whose_price_is_not_known_is_priced_as_the_one_asked_for(budget):
    answer = Answer("Hello.", "done", "end")
    provider = FakeProvider(answer, billed=(("somewhere-9", USED),))
    ask(provider, budget, REQUEST, "write")
    assert budget.spent_today() == pytest.approx(PRICES.cost(ROUTINE_MODEL, USED))


def test_translating_is_paid_for_as_translating(budget):
    answer = Answer("Done.", "done", "end")
    provider = FakeProvider(answer, billed=((ROUTINE_MODEL, USED),))
    ask(provider, budget, REQUEST, "translate", translating=True)
    assert budget.translating_today() == pytest.approx(PRICES.cost(ROUTINE_MODEL, USED))


@pytest.mark.parametrize("stopped", ["refused", "cut short"])
def test_an_answer_that_stopped_early_is_none_but_still_paid_for(
    budget, caplog, stopped
):
    answer = Answer("Half of it", stopped, "its own reason")
    provider = FakeProvider(answer, billed=((ROUTINE_MODEL, USED),))
    with caplog.at_level(logging.WARNING):
        assert ask(provider, budget, REQUEST, "write") is None
    assert budget.calls_today() == 1
    assert "Could not write: the answer stopped early (its own reason)." in caplog.text


def test_a_whole_answer_comes_back_however_it_stopped(budget):
    answer = Answer("", "cut short", "pause_turn", searches=2)
    assert call(FakeProvider(answer), budget, REQUEST, "look something up") is answer


def test_a_model_that_cannot_be_reached_raises_and_costs_nothing(budget):
    with pytest.raises(Unreachable):
        ask(FakeProvider(Unreachable()), budget, REQUEST, "write")
    assert budget.calls_today() == 0


def test_a_caller_that_carries_on_without_it_gets_none_instead(budget):
    assert ask_or_none(FakeProvider(Unreachable()), budget, REQUEST, "write") is None
    answer = Answer("Hello there.", "done", "end")
    assert ask_or_none(FakeProvider(answer), budget, REQUEST, "write") == (
        "Hello there."
    )


def test_writing_uses_the_big_model_then_the_small_one_then_none(budget, caplog):
    provider = FakeProvider()
    assert writing_model(provider, budget, "write") == WRITING_MODEL
    big_spend = Usage(input_tokens=24_000_000, output_tokens=0)  # $2.40 of $3
    budget.record(ROUTINE_MODEL, big_spend)
    # Past the big share.
    assert writing_model(provider, budget, "write") == ROUTINE_MODEL
    assert "Too tired" not in caplog.text
    budget.record(ROUTINE_MODEL, big_spend)
    with caplog.at_level(logging.INFO):
        assert writing_model(provider, budget, "write") is None
    assert "Too tired to write: the day's allowance is spent." in caplog.text


def test_a_call_is_allowed_while_the_allowance_allows_its_model(budget, caplog):
    assert allowed(budget, WRITING_MODEL, "paint")
    budget.record(ROUTINE_MODEL, Usage(input_tokens=24_000_000, output_tokens=0))
    with caplog.at_level(logging.INFO):
        assert not allowed(budget, WRITING_MODEL, "paint")
        assert allowed(budget, ROUTINE_MODEL, "read")
    assert caplog.messages == ["Too tired to paint: the day's allowance is spent."]
