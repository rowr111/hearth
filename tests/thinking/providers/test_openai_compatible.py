"""Models behind an OpenAI-style API, with a fake client: these tests never call a
real server."""

import base64
import json
import logging
from datetime import datetime
from types import SimpleNamespace

import httpx2
import openai
import pytest
from fakes import MODELS

from hearth import storage
from hearth.resident.identity import Identity
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.providers.openai_compatible import (
    OpenAICompatibleProvider,
    answer_text,
    openai_request,
    usage_of,
)
from hearth.thinking.providers.request import (
    THINKING_ROOM,
    LookUp,
    Picture,
    Request,
    Unreachable,
)
from hearth.thinking.translator import ModelTranslator
from hearth.town.clock import ManualClock

NOW = datetime(2026, 11, 29, 14).astimezone()
REQUEST = httpx2.Request("POST", "http://localhost:1234/v1/chat/completions")
OPENAI = MODELS.choose("openai")
WRITING, ROUTINE = OPENAI.writing, OPENAI.routine
SCHEMA = {
    "type": "object",
    "properties": {"x": {"type": "string"}},
    "required": ["x"],
    "additionalProperties": False,
}


class FakeOpenAI:
    """An openai client answering with `replies`, in order, raising any that is an
    exception; it keeps every request sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def reply(content="Hello.", finish_reason="stop", model=None, cached=0, **more):
    """An answer as the server gives it: what it said, how it ended, what it used
    (`usage=None` for a server that says nothing of it), and which model made it."""
    used = SimpleNamespace(
        prompt_tokens=1000,
        completion_tokens=200,
        prompt_tokens_details=SimpleNamespace(cached_tokens=cached),
    )
    message = SimpleNamespace(content=content, refusal=more.get("refusal"))
    answer = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
        usage=more.get("usage", used),
    )
    if model is not None:
        answer.model = model
    return answer


def request(model=ROUTINE, **more):
    return Request(model, "Be brief.", "Say hello.", 100, "low", **more)


def provider_of(*replies, **settings):
    client = FakeOpenAI(*replies)
    return OpenAICompatibleProvider(client, WRITING, ROUTINE, **settings), client


def status_error(cls, status):
    return cls("nope", response=httpx2.Response(status, request=REQUEST), body=None)


@pytest.fixture
def budget(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Budget(conn, ManualClock(NOW), 3.0, MODELS.prices(OPENAI))
    conn.close()


# --- The request ------------------------------------------------------------------


def test_a_request_goes_out_as_chat_messages_with_its_length_and_effort():
    sent = openai_request(request(), True, "max_completion_tokens", {})
    assert sent == {
        "model": ROUTINE,
        "messages": [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": "Say hello."},
        ],
        # The answer's room, with room to think first.
        "max_completion_tokens": 100 + THINKING_ROOM,
        "reasoning_effort": "low",
    }


def test_a_picture_goes_before_the_prompt_as_a_data_url_of_its_kind():
    image = Picture(b"RIFF", "image/webp")
    sent = openai_request(request(image=image), True, "max_tokens", {})
    picture = base64.b64encode(b"RIFF").decode()
    assert sent["messages"][1] == {
        "role": "user",
        "content": [
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/webp;base64,{picture}"},
            },
            {"type": "text", "text": "Say hello."},
        ],
    }


def test_a_server_may_call_the_length_otherwise_and_take_no_effort():
    sent = openai_request(request(), False, "max_tokens", {})
    assert sent["max_tokens"] == 100 + THINKING_ROOM
    assert "max_completion_tokens" not in sent
    assert "reasoning_effort" not in sent


def test_a_schema_asks_for_json_in_exactly_that_shape():
    sent = openai_request(request(schema=SCHEMA), True, "max_tokens", {})
    assert sent["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "answer", "schema": SCHEMA, "strict": True},
    }


def test_a_server_s_own_fields_go_with_every_request():
    sent = openai_request(request(), False, "max_tokens", {"think": False})
    assert sent["extra_body"] == {"think": False}
    assert "extra_body" not in openai_request(request(), False, "max_tokens", {})


def test_a_repeated_system_prompt_is_sent_as_it_is():
    # The server keeps a repeated start of a prompt by itself, if it does.
    assert openai_request(request(repeated=True), True, "max_tokens", {}) == (
        openai_request(request(), True, "max_tokens", {})
    )


def test_it_cannot_look_things_up(budget):
    provider, _ = provider_of(reply())
    assert not provider.can_look_up
    with pytest.raises(ValueError, match="cannot look things up"):
        Brain(provider, budget).call(request(look_up=LookUp(5, 3, 20_000)), "look")


# --- Reading the answer -----------------------------------------------------------


def test_a_good_answer_is_its_text_and_is_paid_for(budget):
    provider, client = provider_of(reply("Hello there."), effort=False)
    assert Brain(provider, budget).ask(request(), "write") == "Hello there."
    assert client.calls[0]["model"] == ROUTINE
    assert budget.calls_today() == 1
    assert budget.spent_today() == pytest.approx(
        MODELS.prices(OPENAI).cost(ROUTINE, Usage(1000, 200))
    )


@pytest.mark.parametrize(
    ("finish_reason", "stopped"),
    [
        ("stop", "done"),
        ("length", "cut short"),
        ("content_filter", "refused"),
        ("tool_calls", "cut short"),
        (None, "cut short"),
    ],
)
def test_how_an_answer_ended_is_said_in_plain_terms(budget, finish_reason, stopped):
    provider, _ = provider_of(reply(finish_reason=finish_reason))
    answer = Brain(provider, budget).call(request(), "write")
    assert (answer.stopped, answer.reason) == (stopped, finish_reason or "")
    assert budget.calls_today() == 1


def test_a_refusal_is_refused_and_still_paid_for(budget):
    provider, _ = provider_of(reply(content=None, refusal="I can't help with that."))
    answer = Brain(provider, budget).call(request(), "write")
    assert (answer.stopped, answer.text) == ("refused", "")
    assert budget.calls_today() == 1


@pytest.mark.parametrize(
    "content",
    [
        "<think>The user wants a hello.</think>\n\nHello.",
        "The user wants a hello.\n</think>\nHello.",  # its opening tag left out
        "  Hello.  ",
    ],
)
def test_any_thinking_left_in_the_answer_is_taken_out(content):
    assert answer_text(content) == "Hello."


def test_code_fences_round_json_are_taken_off_only_for_json():
    fenced = '```json\n{"x": "y"}\n```'
    assert answer_text(fenced, json=True) == '{"x": "y"}'
    assert answer_text("<think>hm</think>```\n{}\n```", json=True) == "{}"
    assert answer_text(fenced) == fenced


def test_cached_tokens_are_billed_at_the_cache_price(budget):
    provider, _ = provider_of(reply(cached=800))
    Brain(provider, budget).ask(request(), "write")
    used = Usage(input_tokens=200, output_tokens=200, cache_read_tokens=800)
    assert budget.spent_today() == pytest.approx(
        MODELS.prices(OPENAI).cost(ROUTINE, used)
    )


def test_usage_is_read_with_or_without_cached_tokens():
    plain = SimpleNamespace(prompt_tokens=10, completion_tokens=5)
    assert usage_of(plain) == Usage(10, 5)


def test_a_server_that_says_nothing_of_what_it_used_still_counts_a_call(budget):
    provider, _ = provider_of(reply(usage=None))
    assert Brain(provider, budget).ask(request(), "write") == "Hello."
    assert (budget.calls_today(), budget.spent_today()) == (1, 0.0)


def test_a_model_the_server_names_otherwise_is_priced_as_the_one_asked_for(budget):
    provider, _ = provider_of(reply(model="gpt-6-luna-2026-11-01"))
    Brain(provider, budget).ask(request(), "write")
    assert budget.spent_today() == pytest.approx(
        MODELS.prices(OPENAI).cost(ROUTINE, Usage(1000, 200))
    )


@pytest.mark.parametrize(
    "failure",
    [
        openai.APIConnectionError(request=REQUEST),
        openai.APITimeoutError(request=REQUEST),
        status_error(openai.InternalServerError, 500),
        status_error(openai.RateLimitError, 429),
    ],
)
def test_a_server_that_cannot_be_reached_raises_and_costs_nothing(budget, failure):
    provider, _ = provider_of(failure, failure)
    with pytest.raises(Unreachable):
        Brain(provider, budget).ask(request(), "write")
    assert budget.calls_today() == 0


@pytest.mark.parametrize(
    "failure",
    [
        openai.APIConnectionError(request=REQUEST),
        status_error(openai.InternalServerError, 503),
        status_error(openai.RateLimitError, 429),
    ],
)
def test_what_may_pass_by_itself_is_asked_again_once_and_paid_for_once(budget, failure):
    provider, client = provider_of(failure, reply("Hello there."))
    assert Brain(provider, budget).ask(request(), "write") == "Hello there."
    assert len(client.calls) == 2
    assert budget.calls_today() == 1


@pytest.mark.parametrize(
    "failure",
    [
        openai.APITimeoutError(request=REQUEST),
        status_error(openai.BadRequestError, 400),
        status_error(openai.AuthenticationError, 401),
    ],
)
def test_what_will_not_pass_by_itself_is_not_asked_again(budget, failure):
    provider, client = provider_of(failure, reply())
    with pytest.raises(Unreachable):
        Brain(provider, budget).ask(request(), "write")
    assert len(client.calls) == 1


def test_a_rejected_key_is_logged_as_an_error(budget, caplog):
    provider, _ = provider_of(status_error(openai.AuthenticationError, 401))
    with caplog.at_level(logging.WARNING), pytest.raises(Unreachable):
        Brain(provider, budget).ask(request(), "write")
    [record] = caplog.records
    assert record.levelno == logging.ERROR


# --- With a job ---------------------------------------------------------------------


def test_the_translator_reads_its_json_through_a_local_model_s_thinking(tmp_path):
    answer = {
        "texts": [
            {"number": 1, "language": "en", "en": "", "ja": "mizu o yatta."},
        ]
    }
    content = (
        f"<think>Number one is English.</think>\n```json\n{json.dumps(answer)}\n```"
    )
    local = MODELS.choose("local", "qwen", "qwen", "http://localhost:1234/v1")
    client = FakeOpenAI(reply(content))
    provider = OpenAICompatibleProvider(
        client, local.writing, local.routine, effort=False, length="max_tokens"
    )
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    try:
        budget = Budget(conn, ManualClock(NOW), 3.0, MODELS.prices(local))
        resident = Identity("Juniper", "raccoon")
        translator = ModelTranslator(Brain(provider, budget), resident, {})
        texts = [("I watered the herbs.", "a line in {resident}'s feed")]
        translated = translator.translate(texts)
        assert translated == {
            "I watered the herbs.": {
                "en": "I watered the herbs.",
                "ja": "mizu o yatta.",
            }
        }
        sent = client.calls[0]
        assert sent["model"] == "qwen"
        assert sent["response_format"]["type"] == "json_schema"
        assert (budget.calls_today(), budget.spent_today()) == (1, 0.0)
    finally:
        conn.close()
