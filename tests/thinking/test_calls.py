"""Calling the model, with a fake client: these tests never call the real API."""

import logging
from datetime import datetime
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from hearth import storage
from hearth.thinking.budget import Budget, Usage, cost
from hearth.thinking.calls import (
    FALLBACK_BETA,
    ROUTINE_MODEL,
    WRITING_MODEL,
    Unreachable,
    ask,
    call,
    writing_model,
)
from hearth.town.clock import ManualClock

NOW = datetime(2026, 11, 28, 14).astimezone()
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


class FakeMessages:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class FakeClient:
    def __init__(self, reply):
        self.messages = FakeMessages(reply)
        self.beta = SimpleNamespace(messages=self.messages)


def tokens(model=None, kind="message", input_tokens=1000, output_tokens=200):
    return SimpleNamespace(
        type=kind,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
    )


def reply(text="Hello.", model=ROUTINE_MODEL, stop_reason="end_turn", iterations=None):
    usage = tokens()
    usage.iterations = iterations
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        model=model,
        stop_reason=stop_reason,
        usage=usage,
    )


def request(model=ROUTINE_MODEL):
    return {"model": model, "max_tokens": 100, "messages": []}


def status_error(cls, status):
    return cls("nope", response=httpx2.Response(status, request=REQUEST), body=None)


@pytest.fixture
def budget(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Budget(conn, ManualClock(NOW), 3.0)
    conn.close()


def test_a_good_answer_is_its_text_and_is_paid_for(budget):
    client = FakeClient(reply("Hello there."))
    assert ask(client, budget, request(), "write") == "Hello there."
    assert budget.calls_today() == 1
    assert budget.spent_today() == pytest.approx(
        cost(ROUTINE_MODEL, Usage(input_tokens=1000, output_tokens=200))
    )
    assert "betas" not in client.messages.calls[0]


def test_the_big_model_falls_back_within_the_call_if_it_refuses(budget):
    client = FakeClient(reply(model=WRITING_MODEL))
    ask(client, budget, request(WRITING_MODEL), "write")
    [call] = client.messages.calls
    assert (call["betas"], call["fallbacks"]) == ([FALLBACK_BETA], "default")


def test_each_attempt_is_paid_at_its_own_model_s_rates(budget):
    declined = tokens(WRITING_MODEL, output_tokens=50)
    rescued = tokens("claude-opus-4-8", kind="fallback_message", output_tokens=300)
    client = FakeClient(reply(model="claude-opus-4-8", iterations=[declined, rescued]))
    ask(client, budget, request(WRITING_MODEL), "write")
    assert budget.calls_today() == 2
    assert budget.spent_today() == pytest.approx(
        cost(WRITING_MODEL, Usage(input_tokens=1000, output_tokens=50))
        + cost("claude-opus-4-8", Usage(input_tokens=1000, output_tokens=300))
    )


def test_a_model_whose_rates_are_not_known_is_priced_as_the_one_asked_for(budget):
    client = FakeClient(reply(model="claude-somewhere-9"))
    ask(client, budget, request(WRITING_MODEL), "write")
    assert budget.spent_today() == pytest.approx(
        cost(WRITING_MODEL, Usage(input_tokens=1000, output_tokens=200))
    )


def test_web_searches_are_paid_for_once_however_many_attempts_list_them(budget):
    declined = tokens(WRITING_MODEL, output_tokens=50)
    rescued = tokens("claude-opus-4-8", kind="fallback_message", output_tokens=300)
    searched = SimpleNamespace(web_search_requests=2)
    declined.server_tool_use = rescued.server_tool_use = searched
    answer = reply(model="claude-opus-4-8", iterations=[declined, rescued])
    answer.usage.server_tool_use = searched
    ask(FakeClient(answer), budget, request(WRITING_MODEL), "write")
    assert budget.spent_today() == pytest.approx(
        cost(WRITING_MODEL, Usage(input_tokens=1000, output_tokens=50))
        + cost(
            "claude-opus-4-8",
            Usage(input_tokens=1000, output_tokens=300, web_searches=2),
        )
    )


def test_a_whole_response_comes_back_however_it_stopped_and_is_paid_for(budget):
    paused = reply(stop_reason="pause_turn")
    assert call(FakeClient(paused), budget, request(), "look something up") is paused
    assert budget.calls_today() == 1


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_an_answer_that_stopped_early_is_none_but_still_paid_for(budget, stop_reason):
    client = FakeClient(reply(stop_reason=stop_reason))
    assert ask(client, budget, request(), "write") is None
    assert budget.calls_today() == 1


@pytest.mark.parametrize(
    "failure",
    [
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.APITimeoutError(request=REQUEST),
        status_error(anthropic.InternalServerError, 500),
        status_error(anthropic.RateLimitError, 429),
    ],
)
def test_a_model_that_cannot_be_reached_raises_and_costs_nothing(budget, failure):
    with pytest.raises(Unreachable):
        ask(FakeClient(failure), budget, request(), "write")
    assert budget.calls_today() == 0


def test_a_rejected_key_is_logged_as_an_error(budget, caplog):
    failure = status_error(anthropic.AuthenticationError, 401)
    with caplog.at_level(logging.WARNING), pytest.raises(Unreachable):
        ask(FakeClient(failure), budget, request(), "write")
    [record] = caplog.records
    assert record.levelno == logging.ERROR
    assert "API key was not accepted" in record.getMessage()


def test_writing_uses_the_big_model_then_the_small_one_then_none(budget):
    assert writing_model(budget) == WRITING_MODEL
    big_spend = Usage(input_tokens=24_000_000, output_tokens=0)  # $2.40 of $3
    budget.record(ROUTINE_MODEL, big_spend)
    assert writing_model(budget) == ROUTINE_MODEL  # past the big model's share
    budget.record(ROUTINE_MODEL, big_spend)
    assert writing_model(budget) is None
