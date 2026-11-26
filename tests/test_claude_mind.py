"""The Claude mind, with a fake client: these tests never call the real API."""

import json
from datetime import datetime
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from hearth import storage
from hearth.budget import Budget
from hearth.clock import ManualClock
from hearth.config import PROJECT_ROOT
from hearth.identity import Identity
from hearth.memory import Memory
from hearth.mind import EFFORT, FOGGY, ROUTINE_MODEL, TIRED, ClaudeMind
from hearth.moves import NEEDS
from hearth.needs import Needs
from hearth.world import World, load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
AFTERNOON = datetime(2026, 11, 27, 14).astimezone()
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeClient:
    def __init__(self, *replies):
        self.messages = FakeMessages(replies)


def reply(text, stop_reason="end_turn"):
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=1200,
            output_tokens=300,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=None,
        ),
    )


def good_reply(*moves):
    return reply(
        json.dumps({"consider": "Hmm.", "moves": list(moves), "because": "I want to."})
    )


def status_error(cls, status):
    return cls("nope", response=httpx2.Response(status, request=REQUEST), body=None)


@pytest.fixture
def conn(tmp_path):
    connection = storage.connect(tmp_path / "hearth.sqlite3")
    yield connection
    connection.close()


def make(conn, client, allowance=3.0):
    clock = ManualClock(AFTERNOON)
    budget = Budget(conn, clock, allowance)
    mind = ClaudeMind(client, Identity("Juniper", "raccoon", ()), Memory(conn), budget)
    world = World(TOWN, clock)
    needs = Needs(levels=dict.fromkeys(NEEDS, 0.3), updated_at=AFTERNOON)
    return mind, world, needs, budget


def test_it_asks_haiku_with_the_offered_moves_and_a_cached_system_prompt(conn):
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.decide(world, needs)

    [call] = client.messages.calls
    assert call["model"] == ROUTINE_MODEL
    assert call["output_config"]["effort"] == EFFORT
    schema = call["output_config"]["format"]["schema"]
    assert schema["properties"]["moves"]["items"]["enum"] == [
        move.label for move in world.offered_moves()
    ]
    [system] = call["system"]
    assert system["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert system["text"].startswith("You are Juniper, a raccoon")
    [message] = call["messages"]
    assert message["role"] == "user"
    assert "You could:" in message["content"]
    assert "temperature" not in call


def test_a_good_answer_becomes_the_decision_and_is_paid_for(conn):
    mind, world, needs, budget = make(conn, FakeClient(good_reply("take a nap")))
    decision = mind.decide(world, needs)
    assert decision.moves == ("take a nap",)
    assert decision.because == "I want to."
    assert budget.spent_today() > 0
    assert budget.calls_today() == 1


def test_when_the_allowance_is_spent_it_carries_on_without_asking(conn):
    client = FakeClient()
    mind, world, needs, _ = make(conn, client, allowance=0)
    needs.recent = ["take a nap"]
    decision = mind.decide(world, needs)
    assert client.messages.calls == []
    assert decision.moves == ("take a nap",)
    assert decision.because == f"{TIRED}, so I'll take a nap again."


def test_carrying_on_uses_the_simple_rules_when_the_last_thing_is_not_on_offer(conn):
    mind, world, needs, _ = make(conn, FakeClient(), allowance=0)
    needs.recent = ["tinker at the workbench"]  # not here at home
    decision = mind.decide(world, needs)
    offered = {move.label for move in world.offered_moves()}
    assert decision.moves[0] in offered
    assert decision.consider == f"{TIRED}."


@pytest.mark.parametrize(
    "error",
    [
        status_error(anthropic.AuthenticationError, 401),
        status_error(anthropic.PermissionDeniedError, 403),
        status_error(anthropic.RateLimitError, 429),
        status_error(anthropic.InternalServerError, 500),
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.APITimeoutError(request=REQUEST),
    ],
)
def test_api_failures_mean_autopilot_and_cost_nothing(conn, error):
    mind, world, needs, budget = make(conn, FakeClient(error))
    decision = mind.decide(world, needs)
    assert decision.consider == f"{FOGGY}."
    assert budget.calls_today() == 0


@pytest.mark.parametrize(
    "bad_reply",
    [
        reply('{"consider": "", "moves": [], "because": ""}'),
        reply("not json"),
        reply(json.dumps({"consider": "", "moves": ["fly away"], "because": ""})),
        reply("", stop_reason="refusal"),
        reply('{"consider": "I was', stop_reason="max_tokens"),
    ],
)
def test_unusable_answers_mean_autopilot_but_are_still_paid_for(conn, bad_reply):
    mind, world, needs, budget = make(conn, FakeClient(bad_reply))
    decision = mind.decide(world, needs)
    assert decision.consider == f"{FOGGY}."
    assert budget.calls_today() == 1
