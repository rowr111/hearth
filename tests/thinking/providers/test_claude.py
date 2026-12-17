"""Claude through Anthropic's API, with a fake client: these tests never call the
real API."""

import base64
import logging
from datetime import datetime
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fakes import PRICES, ROUTINE_MODEL, WRITING_MODEL, FakeClient, usage
from fakes import reply as fake_reply

from hearth import storage
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.providers.claude import (
    CACHED,
    FALLBACK_BETA,
    ClaudeProvider,
    answer_text,
    anthropic_request,
    fetch_tool,
    pages_in,
    search_tool,
    usage_of,
)
from hearth.thinking.providers.request import (
    THINKING_ROOM,
    LookUp,
    Page,
    Picture,
    Request,
    Unreachable,
)
from hearth.town.clock import ManualClock

NOW = datetime(2026, 11, 28, 14).astimezone()
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
LOOK_UP = LookUp(searches=5, pages=3, page_tokens=20_000)


def tokens(model=None, kind="message", input_tokens=1000, output_tokens=200):
    """One attempt a response was billed for, as its usage lists them."""
    return usage(input_tokens, output_tokens, type=kind, model=model)


def reply(text="Hello.", model=ROUTINE_MODEL, stop_reason="end_turn", iterations=None):
    return fake_reply(text, model, stop_reason, iterations=iterations)


def request(model=ROUTINE_MODEL, **more):
    return Request(model, "Be brief.", "Say hello.", 100, "low", **more)


def claude(*replies):
    client = FakeClient(*replies)
    return ClaudeProvider(client, WRITING_MODEL, ROUTINE_MODEL), client


def status_error(cls, status):
    return cls("nope", response=httpx2.Response(status, request=REQUEST), body=None)


def text(words, citations=None):
    return SimpleNamespace(type="text", text=words, citations=citations)


def searched(*results):
    found = [
        SimpleNamespace(type="web_search_result", title=title, url=url)
        for title, url in results
    ]
    return SimpleNamespace(type="web_search_tool_result", content=found)


@pytest.fixture
def budget(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Budget(conn, ManualClock(NOW), 3.0, PRICES)
    conn.close()


# --- The request, as Anthropic takes it -------------------------------------------


def test_a_request_goes_out_as_anthropic_s_own():
    # The answer's room, with room to think first.
    assert THINKING_ROOM == 4096
    assert anthropic_request(request()) == {
        "model": ROUTINE_MODEL,
        "max_tokens": 100 + THINKING_ROOM,
        "system": "Be brief.",
        "messages": [{"role": "user", "content": "Say hello."}],
        "output_config": {"effort": "low"},
    }


def test_a_repeated_system_prompt_is_cached_for_an_hour():
    sent = anthropic_request(request(repeated=True))
    assert CACHED == {"type": "ephemeral", "ttl": "1h"}
    assert sent["system"] == [
        {"type": "text", "text": "Be brief.", "cache_control": CACHED}
    ]


def test_a_picture_goes_before_the_prompt_as_an_image_of_its_kind():
    sent = anthropic_request(request(image=Picture(b"RIFF picture", "image/webp")))
    assert sent["messages"] == [
        {
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/webp",
                        "data": base64.b64encode(b"RIFF picture").decode(),
                    },
                },
                {"type": "text", "text": "Say hello."},
            ],
        }
    ]


def test_a_schema_goes_in_the_output_settings_with_the_effort():
    schema = {"type": "object", "properties": {"x": {"type": "string"}}}
    sent = anthropic_request(request(schema=schema))
    assert sent["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": schema},
    }


def test_a_look_up_gets_the_basic_search_and_fetch_tools_within_its_limits():
    sent = anthropic_request(request(look_up=LOOK_UP))
    assert sent["tools"] == [search_tool(LOOK_UP), fetch_tool(LOOK_UP)]
    assert search_tool(LOOK_UP) == {
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": 5,
    }
    assert fetch_tool(LOOK_UP) == {
        "type": "web_fetch_20250910",
        "name": "web_fetch",
        "max_uses": 3,
        "max_content_tokens": 20_000,
    }
    assert "tools" not in anthropic_request(request())


# --- Sending it, and paying for it ------------------------------------------------


def test_a_good_answer_is_its_text_and_is_paid_for(budget):
    provider, client = claude(reply("Hello there."))
    assert Brain(provider, budget).ask(request(), "write") == "Hello there."
    assert budget.calls_today() == 1
    assert budget.spent_today() == pytest.approx(
        PRICES.cost(ROUTINE_MODEL, Usage(input_tokens=1000, output_tokens=200))
    )
    assert "betas" not in client.messages.calls[0]


def test_its_models_are_the_ones_it_is_given():
    provider = ClaudeProvider(FakeClient(), "big-model", "small-model")
    assert (provider.writing_model, provider.routine_model) == (
        "big-model",
        "small-model",
    )


def test_only_its_writing_model_falls_back_if_it_refuses(budget):
    provider = ClaudeProvider(FakeClient(reply(), reply()), ROUTINE_MODEL, "other")
    brain = Brain(provider, budget)
    brain.ask(request(ROUTINE_MODEL), "write")  # its writing model now
    brain.ask(request(WRITING_MODEL), "write")  # not one of its own
    client = provider.client
    assert len(client.beta.messages.calls) == len(client.messages.calls) == 1
    assert client.beta.messages.calls[0]["model"] == ROUTINE_MODEL


def test_the_big_model_falls_back_within_the_call_if_it_refuses(budget):
    provider, client = claude(reply(model=WRITING_MODEL))
    Brain(provider, budget).ask(request(WRITING_MODEL), "write")
    [sent] = client.beta.messages.calls
    assert (sent["betas"], sent["fallbacks"]) == ([FALLBACK_BETA], "default")


def test_each_attempt_is_paid_at_its_own_model_s_rates(budget):
    declined = tokens(WRITING_MODEL, output_tokens=50)
    rescued = tokens("claude-opus-4-8", kind="fallback_message", output_tokens=300)
    provider, _ = claude(reply(model="claude-opus-4-8", iterations=[declined, rescued]))
    Brain(provider, budget).ask(request(WRITING_MODEL), "write")
    assert budget.calls_today() == 2
    assert budget.spent_today() == pytest.approx(
        PRICES.cost(WRITING_MODEL, Usage(input_tokens=1000, output_tokens=50))
        + PRICES.cost("claude-opus-4-8", Usage(input_tokens=1000, output_tokens=300))
    )


def test_a_model_whose_rates_are_not_known_is_priced_as_the_one_asked_for(budget):
    provider, _ = claude(reply(model="claude-somewhere-9"))
    Brain(provider, budget).ask(request(WRITING_MODEL), "write")
    assert budget.spent_today() == pytest.approx(
        PRICES.cost(WRITING_MODEL, Usage(input_tokens=1000, output_tokens=200))
    )


def test_web_searches_are_paid_for_once_however_many_attempts_list_them(budget):
    declined = tokens(WRITING_MODEL, output_tokens=50)
    rescued = tokens("claude-opus-4-8", kind="fallback_message", output_tokens=300)
    searched_twice = SimpleNamespace(web_search_requests=2)
    declined.server_tool_use = rescued.server_tool_use = searched_twice
    answer = reply(model="claude-opus-4-8", iterations=[declined, rescued])
    answer.usage.server_tool_use = searched_twice
    provider, _ = claude(answer)
    Brain(provider, budget).ask(request(WRITING_MODEL), "write")
    assert budget.spent_today() == pytest.approx(
        PRICES.cost(WRITING_MODEL, Usage(input_tokens=1000, output_tokens=50))
        + PRICES.cost(
            "claude-opus-4-8",
            Usage(input_tokens=1000, output_tokens=300, web_searches=2),
        )
    )


@pytest.mark.parametrize(
    ("stop_reason", "stopped"),
    [
        ("end_turn", "done"),
        ("refusal", "refused"),
        ("max_tokens", "cut short"),
        ("pause_turn", "cut short"),  # not carried on without a look-up
    ],
)
def test_how_an_answer_ended_is_said_in_plain_terms(budget, stop_reason, stopped):
    provider, client = claude(reply(stop_reason=stop_reason))
    answer = Brain(provider, budget).call(request(), "write")
    assert (answer.stopped, answer.reason) == (stopped, stop_reason)
    assert len(client.messages.calls) == 1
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
    provider, _ = claude(failure, failure)
    with pytest.raises(Unreachable):
        Brain(provider, budget).ask(request(), "write")
    assert budget.calls_today() == 0


@pytest.mark.parametrize(
    "failure",
    [
        anthropic.APIConnectionError(request=REQUEST),
        status_error(anthropic.InternalServerError, 500),
        status_error(anthropic.InternalServerError, 529),  # overloaded
        status_error(anthropic.RateLimitError, 429),
    ],
)
def test_what_may_pass_by_itself_is_asked_again_once_and_paid_for_once(budget, failure):
    provider, client = claude(failure, reply("Hello there."))
    assert Brain(provider, budget).ask(request(), "write") == "Hello there."
    assert len(client.messages.calls) == 2
    assert budget.calls_today() == 1


@pytest.mark.parametrize(
    "failure",
    [
        anthropic.APITimeoutError(request=REQUEST),
        status_error(anthropic.BadRequestError, 400),
        status_error(anthropic.AuthenticationError, 401),
    ],
)
def test_what_will_not_pass_by_itself_is_not_asked_again(budget, failure):
    provider, client = claude(failure, reply())
    with pytest.raises(Unreachable):
        Brain(provider, budget).ask(request(), "write")
    assert len(client.messages.calls) == 1


def test_the_big_model_is_asked_again_with_its_fallback_too(budget):
    connection = anthropic.APIConnectionError(request=REQUEST)
    provider, client = claude(connection, reply(model=WRITING_MODEL))
    Brain(provider, budget).ask(request(WRITING_MODEL), "write")
    [first, second] = client.beta.messages.calls
    assert first == second
    assert second["betas"] == [FALLBACK_BETA]


def test_a_rejected_key_is_logged_as_an_error(budget, caplog):
    provider, _ = claude(status_error(anthropic.AuthenticationError, 401))
    with caplog.at_level(logging.WARNING), pytest.raises(Unreachable):
        Brain(provider, budget).ask(request(), "write")
    [record] = caplog.records
    assert record.levelno == logging.ERROR


# --- Reading it back --------------------------------------------------------------


def test_usage_is_read_from_an_api_response():
    api = SimpleNamespace(
        input_tokens=1200,
        output_tokens=300,
        cache_read_input_tokens=900,
        cache_creation_input_tokens=None,
    )
    assert usage_of(api) == Usage(1200, 300, 900, 0)
    assert usage_of(SimpleNamespace(input_tokens=5, output_tokens=7)) == Usage(5, 7)


def test_web_searches_are_read_from_a_response():
    api = SimpleNamespace(
        input_tokens=1200,
        output_tokens=300,
        server_tool_use=SimpleNamespace(web_search_requests=3, web_fetch_requests=1),
    )
    assert usage_of(api).web_searches == 3


def test_an_answer_without_any_searching_is_all_its_text():
    assert answer_text([text("Moss "), text("likes shade.")]) == "Moss likes shade."


def test_the_answer_is_what_it_said_after_its_last_search():
    content = [text("Let me look. "), searched(("Moss", "https://a")), text("Shade.")]
    assert answer_text(content) == "Shade."


def test_the_pages_it_read_and_what_its_searches_found_are_kept_apart():
    cited = SimpleNamespace(
        type="web_search_result_location", title="Moss", url="https://a"
    )
    fetched = SimpleNamespace(
        type="web_fetch_tool_result",
        content=SimpleNamespace(
            type="web_fetch_result",
            url="https://b",
            content=SimpleNamespace(title=None),
        ),
    )
    error = SimpleNamespace(type="web_search_tool_result", content=SimpleNamespace())
    content = [
        searched(("Moss", "https://a"), ("Lichen", "https://c")),
        error,
        fetched,
        text("Moss likes shade.", citations=[cited]),
    ]
    read, found = pages_in(content)
    assert read == (Page(None, "https://b"), Page("Moss", "https://a"))
    assert found == (Page("Moss", "https://a"), Page("Lichen", "https://c"))
