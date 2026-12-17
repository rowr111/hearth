"""The model mind, on Claude with a fake client: these tests never call the real
API."""

import json
import random
from datetime import datetime, timedelta

import anthropic
import httpx2
import pytest
from fakes import PRICES, ROUTINE_MODEL, FakeClient, claude
from fakes import reply as fake_reply
from gifting import CAKE

from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.records import Records
from hearth.remembering.diary import Diary
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.resident.beliefs import Beliefs, ProposedBelief
from hearth.resident.character import Character, ProposedLine
from hearth.resident.growth import Growth, Snapshot
from hearth.resident.identity import CharacterLine, Identity
from hearth.resident.interests import Interests
from hearth.resident.needs import Needs
from hearth.resident.practice import Practice
from hearth.resident.threads import ProposedThread, Threads
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget
from hearth.thinking.mind import EFFORT, FOGGY, TIRED, ModelMind
from hearth.town.clock import ManualClock
from hearth.town.finds import COLLECTION_SIZE, Find, Finds
from hearth.town.gifts import Offerings
from hearth.town.moves import NEEDS, Activity
from hearth.town.world import World, load_town

TOWN = load_town()
AFTERNOON = datetime(2026, 11, 27, 14).astimezone()
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def reply(text, stop_reason="end_turn"):
    return fake_reply(
        text, stop_reason=stop_reason, input_tokens=1200, output_tokens=300
    )


def good_reply(*moves):
    return reply(
        json.dumps({"consider": "Hmm.", "moves": list(moves), "because": "I want to."})
    )


def status_error(cls, status):
    return cls("nope", response=httpx2.Response(status, request=REQUEST), body=None)


def make(conn, client, allowance=3.0, rng=None):
    clock = ManualClock(AFTERNOON)
    budget = Budget(conn, clock, allowance, PRICES)
    identity = Identity("Juniper", "raccoon")
    mind = ModelMind(Brain(claude(client), budget), identity, Memory(conn), rng=rng)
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
    # What is on offer here comes first, in the order it was shown (see
    # test_what_is_around_it_and_on_offer_is_shown_in_a_new_order).
    assert sorted(allowed[: len(here)]) == sorted(here)
    assert "tinker at the workbench" in allowed  # after walking to the workshop
    [system] = call["system"]
    assert system["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert system["text"].startswith("You are Juniper, a raccoon")
    [message] = call["messages"]
    assert message["role"] == "user"
    assert "You could:" in message["content"]
    assert "temperature" not in call


def test_what_is_around_it_and_on_offer_is_shown_in_a_new_order(conn):
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client, rng=random.Random(1))
    as_listed = world.observe()
    shown = as_listed.shuffled(random.Random(1))
    assert shown.moves != as_listed.moves
    assert shown.things != as_listed.things
    assert mind.decide(world, needs).moves == ("take a nap",)
    [call] = client.messages.calls
    [message] = call["messages"]
    assert "\n".join(["You could:", *shown.move_lines()]) in message["content"]
    assert shown.surroundings in message["content"]


def test_a_good_answer_becomes_the_decision_and_is_paid_for(conn):
    mind, world, needs, budget = make(conn, FakeClient(good_reply("take a nap")))
    decision = mind.decide(world, needs)
    assert decision.moves == ("take a nap",)
    assert decision.because == "I want to."
    assert decision.made_by == ROUTINE_MODEL  # the model that chose, by its name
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
    assert decision.made_by == ROUTINE_MODEL


def test_a_move_named_without_its_walk_gets_the_walk_put_in_front(conn):
    # The workbench is in the workshop, and the walk there was left out.
    mind, world, needs, _ = make(
        conn, FakeClient(good_reply("tinker at the workbench"))
    )
    decision = mind.decide(world, needs)
    assert decision.moves == ("go to the workshop", "tinker at the workbench")
    assert decision.made_by == ROUTINE_MODEL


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
    # Twice, for a failure that is asked again.
    mind, world, needs, budget = make(conn, FakeClient(error, error))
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
    beliefs = Beliefs(conn)
    beliefs.replace([ProposedBelief("Naps restore me.", nap.label, "lifts")], AFTERNOON)

    practice = Practice(conn)
    for go in range(3):
        practice.go("tinkering", AFTERNOON - timedelta(hours=go))

    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(beliefs=beliefs, practice=practice)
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
    mind.records = Records(diary=diary)
    mind.decide(world, needs)
    [call] = client.messages.calls
    content = call["messages"][0]["content"]
    assert '- "The bench was kind to me."' in content
    assert '- "I found a blue feather today."' in content


def test_its_lines_reach_the_stable_prompt(conn):
    character = Character(conn, Identity("Juniper", "raccoon"))
    given = (CharacterLine("Juniper decides its own day.", locked=True),)
    character.seed(given, AFTERNOON - timedelta(days=1))
    line = ProposedLine("I hum when I mend things.", "hummed all day long")
    character.revise([line], [], ["I hummed all day long."], AFTERNOON)
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(character=character)
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert (
        "This is who you are:\n- Juniper decides its own day.\n- I hum when I mend "
        "things." in call["system"][0]["text"]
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
    mind.records = Records(nights=nights)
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
    mind.records = Records(finds=finds)
    mind.decide(world, needs)
    [call] = client.messages.calls
    content = call["messages"][0]["content"]
    assert "In your paws: a rusty key, found on the path by the stream." in content
    assert f"Your collection, on the shelf in your den: {first.name}." in content


def test_holding_something_broken_it_is_told_what_is_wrong_with_it(conn):
    finds = Finds(conn, [])
    box = Find(
        "a tin music box",
        "stream",
        "object",
        "a tin music box in the reeds",
        wrong="its crank is stuck",
    )
    finds.record(box, AFTERNOON - timedelta(minutes=5), made_up=True)
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(finds=finds)
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert (
        "In your paws: a tin music box, found on the path by the stream: its crank "
        "is stuck." in call["messages"][0]["content"]
    )


def test_holding_a_gift_it_is_told_who_left_it_and_food_never_asks_room(conn):
    finds = Finds(conn, [])
    for n in range(COLLECTION_SIZE):
        at = AFTERNOON - timedelta(days=1, minutes=-n)
        finds.record(Find(f"a pebble {n}", "stream", "object", f"pebble {n}"), at)
        finds.keep_held(at)
    [offering] = Offerings(conn).offer(
        KEEPER, AFTERNOON.date(), [(CAKE, True)], AFTERNOON
    )
    finds.leave_gift(offering, KEEPER, AFTERNOON - timedelta(minutes=5))
    finds.take_waiting()
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(finds=finds)
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert (
        "In your paws: a honey cake, a gift from the Keeper, left in the willow's "
        "hollow." in call["messages"][0]["content"]
    )
    # Food is never kept, so a full collection asks nothing of it.
    assert "let_go" not in call["output_config"]["format"]["schema"]["properties"]


def test_holding_something_with_a_full_collection_it_says_what_it_would_let_go(
    conn,
):
    finds = Finds(conn, [])
    for n in range(COLLECTION_SIZE):
        at = AFTERNOON - timedelta(days=1, minutes=-n)
        finds.record(
            Find(f"a pebble {n}", "stream", "object", f"a pebble {n}"), at, True
        )
        finds.keep_held(at)
    feather = Find("a blue feather", "garden", "object", "a blue feather in the mint")
    finds.record(feather, AFTERNOON - timedelta(minutes=5), made_up=True)
    answer = {
        "consider": "Hmm.",
        "moves": ["take a nap"],
        "because": "I want to.",
        "let_go": "a pebble 3",
    }
    client = FakeClient(reply(json.dumps(answer)))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(finds=finds)
    decision = mind.decide(world, needs)
    assert decision.let_go == "a pebble 3"
    [call] = client.messages.calls
    schema = call["output_config"]["format"]["schema"]
    assert schema["properties"]["let_go"]["enum"][:2] == ["a pebble 0", "a pebble 1"]
    assert "Your collection is full." in call["messages"][0]["content"]


def test_with_room_in_its_collection_it_is_not_asked(conn):
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(finds=Finds(conn, []))
    assert mind.decide(world, needs).let_go is None
    [call] = client.messages.calls
    assert "let_go" not in call["output_config"]["format"]["schema"]["properties"]


def test_what_comes_to_mind_reaches_the_prompt_but_not_where_it_already_is(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON - timedelta(days=1), "The moon was bright.")
    letters.mark_read([note], AFTERNOON - timedelta(days=1))
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.knowledge = Knowledge(TOWN, Records(letters=letters), "the Keeper")
    mind.memory.add_feed(
        AFTERNOON - timedelta(minutes=5), "noticed", "thought of the Keeper"
    )
    mind.decide(world, needs)
    [call] = client.messages.calls
    content = call["messages"][0]["content"]
    known = content.split("What comes to mind:\n")[1].split("\nLately:")[0]
    assert "- the Keeper, who writes to you: their one note came yesterday" in known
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
    mind.records = Records(threads=threads)
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert (
        "- write to the Keeper (a promise to the Keeper)" in call["system"][0]["text"]
    )


def test_a_promise_to_a_friend_names_them_by_their_username(conn):
    people = People(conn)
    mossy = people.add("Mossy", AFTERNOON - timedelta(days=2))
    threads = Threads(conn)
    threads.revise(
        [
            ProposedThread(
                "draw Mossy the stream", "said I would", kind="promise", person=mossy.id
            )
        ],
        ["I said I would."],
        AFTERNOON - timedelta(days=1),
    )
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(threads=threads, people=people)
    mind.decide(world, needs)
    [call] = client.messages.calls
    assert "- draw Mossy the stream (a promise to Mossy)" in call["system"][0]["text"]


def test_what_it_is_into_reaches_the_stable_prompt(conn):
    interests = Interests(conn)
    interests.seed(["old clocks"], AFTERNOON - timedelta(days=1))
    client = FakeClient(good_reply("take a nap"))
    mind, world, needs, _ = make(conn, client)
    mind.records = Records(interests=interests)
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
