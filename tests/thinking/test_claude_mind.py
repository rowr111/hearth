"""The Claude mind, with a fake client: these tests never call the real API."""

import json
import random
from datetime import datetime, timedelta
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.mail.letters import KEEPER, Letters
from hearth.remembering.diary import Diary
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.resident.character import Character, ProposedLine
from hearth.resident.growth import Growth, ProposedBelief, Snapshot
from hearth.resident.identity import Identity
from hearth.resident.interests import Interests
from hearth.resident.needs import Needs
from hearth.resident.practice import Practice
from hearth.resident.threads import ProposedThread, Threads
from hearth.thinking.budget import Budget
from hearth.thinking.mind import EFFORT, FOGGY, ROUTINE_MODEL, TIRED, ClaudeMind
from hearth.town.clock import ManualClock
from hearth.town.finds import Find, Finds
from hearth.town.moves import NEEDS, Activity
from hearth.town.world import World, load_town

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
    allowed = schema["properties"]["moves"]["items"]["enum"]
    here = [move.label for move in world.offered_moves()]
    assert allowed[: len(here)] == here
    assert "tinker at the workbench" in allowed  # after walking to the workshop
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
    assert decision.made_by == "claude"
    assert budget.spent_today() > 0
    assert budget.calls_today() == 1


def test_a_walk_and_what_it_will_do_on_arriving_are_kept(conn):
    reply = good_reply("go to the workshop", "tinker at the workbench")
    mind, world, needs, _ = make(conn, FakeClient(reply))
    decision = mind.decide(world, needs)
    assert decision.moves == ("go to the workshop", "tinker at the workbench")


def test_a_plan_is_cut_at_the_first_move_it_could_not_follow(conn):
    # Naps are at home: after walking to the workshop, one is not possible.
    reply = good_reply("go to the workshop", "take a nap", "tinker at the workbench")
    mind, world, needs, _ = make(conn, FakeClient(reply))
    decision = mind.decide(world, needs)
    assert decision.moves == ("go to the workshop",)
    assert decision.made_by == "claude"


def test_a_move_named_without_its_walk_gets_the_walk_put_in_front(conn):
    # The workbench is in the workshop, and the walk there was left out.
    mind, world, needs, _ = make(
        conn, FakeClient(good_reply("tinker at the workbench"))
    )
    decision = mind.decide(world, needs)
    assert decision.moves == ("go to the workshop", "tinker at the workbench")
    assert decision.made_by == "claude"


def test_a_plan_none_of_which_can_be_followed_means_autopilot(conn, monkeypatch):
    mind, world, needs, budget = make(
        conn, FakeClient(good_reply("tinker at the workbench"))
    )
    # Whatever it chose, nothing of it can be followed (as when what holds changed
    # between being told and choosing).
    monkeypatch.setattr(world, "possible_plan", lambda labels: ())
    decision = mind.decide(world, needs)
    assert decision.consider == f"{FOGGY}."
    assert decision.made_by == "autopilot"
    assert budget.calls_today() == 1


def test_when_the_allowance_is_spent_it_carries_on_without_asking(conn):
    client = FakeClient()
    mind, world, needs, _ = make(conn, client, allowance=0)
    needs.recent = ["take a nap"]
    decision = mind.decide(world, needs)
    assert client.messages.calls == []
    assert decision.moves == ("take a nap",)
    assert decision.because == f"{TIRED}, so I'll take a nap again."
    assert decision.made_by == "autopilot"


def test_carrying_on_uses_the_simple_rules_when_the_last_thing_is_not_on_offer(conn):
    mind, world, needs, _ = make(conn, FakeClient(), allowance=0)
    needs.recent = ["tinker at the workbench"]  # not here at home
    decision = mind.decide(world, needs)
    offered = {move.label for move in world.offered_moves()}
    assert decision.moves[0] in offered
    assert decision.consider == f"{TIRED}."
    assert decision.made_by == "autopilot"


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
    assert decision.made_by == "autopilot"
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
    assert decision.made_by == "autopilot"
    assert budget.calls_today() == 1


def test_beliefs_and_practice_reach_the_prompt(conn):
    growth = Growth(conn)
    nap = next(a for a in TOWN.places["home"].activities if a.label == "take a nap")
    tinker = Activity("tinker", "tinkering", 45, frozenset(), {}, skill="tinkering")
    for _ in range(3):
        growth.record(
            AFTERNOON, nap, Snapshot(nap.label, AFTERNOON, 0.4, {}), 0.6, {}, 0.4
        )
        growth.record(
            AFTERNOON, tinker, Snapshot("tinker", AFTERNOON, 0.4, {}), 0.6, {}, 0.4
        )
    growth.replace_beliefs(
        [ProposedBelief("Naps restore me.", nap.label, "lifts")], AFTERNOON
    )

    practice = Practice(conn)
    for go in range(3):
        practice.go("tinkering", AFTERNOON - timedelta(hours=go))

    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.growth = growth
    mind.practice = practice
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert "- Naps restore me." in call["system"][0]["text"]
    assert "Your crafts: tinkering (learning)." in call["messages"][0]["content"]


def test_lines_from_its_diary_reach_the_prompt(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(
        AFTERNOON - timedelta(days=1), "The bench was kind to me. Then it rained."
    )
    diary.write(AFTERNOON - timedelta(hours=3), "I found a blue feather today.")
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.diary = diary
    mind.decide(world, needs)
    [call] = client.messages.calls
    content = call["messages"][0]["content"]
    assert '- "The bench was kind to me."' in content
    assert '- "I found a blue feather today."' in content


def test_its_own_lines_reach_the_stable_prompt(conn):
    character = Character(conn, Identity("Juniper", "raccoon", ()))
    line = ProposedLine("I hum when I mend things.", "hummed all day long")
    character.revise([line], [], ["I hummed all day long."], AFTERNOON)
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.character = character
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert (
        "This is who you are:\n- I hum when I mend things." in call["system"][0]["text"]
    )


def test_what_its_last_night_made_of_its_day_reaches_the_stable_prompt(conn):
    nights = Nights(conn)
    nights.record(
        AFTERNOON.date() - timedelta(days=1),
        AFTERNOON - timedelta(hours=15),
        "I found the old clock.",
        ("Try the clock spring.",),
    )
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.nights = nights
    mind.decide(world, needs)
    [call] = client.messages.calls
    system = call["system"][0]["text"]
    assert "Last night you looked back on your day:\nI found the old clock." in system
    assert "- Try the clock spring." in system


def test_what_it_holds_and_has_kept_reach_the_prompt(conn):
    finds = Finds(
        conn,
        [
            Find("a blue feather", "garden", "object", "a blue feather"),
            Find("a rusty key", "stream", "object", "a rusty key in the mud"),
        ],
    )
    rng = random.Random(1)
    first = finds.come_across("garden", AFTERNOON - timedelta(days=1), rng)
    finds.keep_held(AFTERNOON - timedelta(days=1))
    finds.come_across("stream", AFTERNOON - timedelta(minutes=5), rng)
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.finds = finds
    mind.decide(world, needs)
    [call] = client.messages.calls
    content = call["messages"][0]["content"]
    assert "In your paws: a rusty key, found on the path by the stream." in content
    assert f"Things you have found and kept: {first.name}." in content


def test_what_comes_to_mind_reaches_the_prompt_but_not_where_it_already_is(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON - timedelta(days=1), "The moon was bright.")
    letters.mark_read([note], AFTERNOON - timedelta(days=1))
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.knowledge = Knowledge(TOWN, "the Keeper", letters=letters)
    mind.memory.add_feed(
        AFTERNOON - timedelta(minutes=5), "noticed", "thought of the Keeper"
    )
    mind.decide(world, needs)
    [call] = client.messages.calls
    content = call["messages"][0]["content"]
    known = content.split("What comes to mind:\n")[1].split("\nLately:")[0]
    assert "- the Keeper, who writes to you: their latest note came yesterday" in known
    assert f"- {world.place.name}:" not in known


def test_open_threads_reach_the_stable_prompt(conn):
    threads = Threads(conn)
    threads.revise(
        [
            ProposedThread(
                "write to the Keeper", "wrote a note", kind="promise", person="keeper"
            )
        ],
        ["I wrote a note."],
        AFTERNOON - timedelta(days=1),
    )
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.threads = threads
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert (
        "- write to the Keeper (a promise to the Keeper)" in call["system"][0]["text"]
    )


def test_what_it_is_into_reaches_the_stable_prompt(conn):
    interests = Interests(conn)
    interests.seed(["old clocks"], AFTERNOON - timedelta(days=1))
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.interests = interests
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert "What you are into: old clocks." in call["system"][0]["text"]


def test_what_just_happened_brings_back_an_earlier_day(conn):
    memory = Memory(conn)
    memory.remember(
        AFTERNOON - timedelta(days=3), "stream", "found a brass key by the stream", 0.4
    )
    memory.add_feed(AFTERNOON - timedelta(minutes=5), "noticed", "saw a brass key")
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert "found a brass key by the stream" in call["messages"][0]["content"]


def remembering_reply(words):
    return reply(
        json.dumps(
            {
                "consider": "Oh.",
                "moves": ["take a nap"],
                "because": "Tired.",
                "remember": words,
            }
        )
    )


def test_a_moment_to_remember_that_names_what_is_in_front_of_it_is_kept(conn):
    client = FakeClient(remembering_reply("the round wooden door in the morning light"))
    mind, world, needs, _ = make(conn, client)
    assert (
        mind.decide(world, needs).remember
        == "the round wooden door in the morning light"
    )


def test_a_made_up_moment_to_remember_is_dropped(conn):
    client = FakeClient(remembering_reply("a dragon flew over the mountains"))
    mind, world, needs, _ = make(conn, client)
    assert mind.decide(world, needs).remember is None
