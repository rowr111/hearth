"""Reflection, with a fake client: these tests never call the real API."""

import json
from dataclasses import replace
from datetime import date, datetime, timedelta

import anthropic
import httpx2
import pytest
from fakes import PRICES, ROUTINE_MODEL, WRITING_MODEL, FakeClient, claude
from fakes import RESIDENT as IDENTITY
from fakes import reply as fake_reply

from hearth.remembering.diary import Entry
from hearth.remembering.memory import StoredMemory
from hearth.remembering.nights import (
    MAX_NOTE_CHARS,
    MAX_NOTES,
    MAX_SUMMARY_CHARS,
    Night,
)
from hearth.resident.beliefs import MAX_BELIEFS, Belief
from hearth.resident.character import MAX_OWN_LINES, LetGo, Line, ProposedLine
from hearth.resident.crafts import (
    MAX_OWN_CRAFTS,
    SET_ASIDE_AFTER,
    Craft,
    PracticeNote,
    ProposedCraft,
)
from hearth.resident.growth import ActivityStats
from hearth.resident.interests import (
    MASTERED_WORKS,
    MAX_INTERESTS,
    TIRED_CAP,
    Interest,
    ProposedInterest,
)
from hearth.resident.knowhow import MAX_PER_CRAFT, ProposedTip, Tip
from hearth.resident.settled import SETTLED_A_NIGHT, ProposedStatement, Statement
from hearth.resident.threads import MAX_OPEN, ProposedThread, Thread
from hearth.resident.views import VIEWS_A_NIGHT, ProposedView
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.night.reflection import (
    ModelReflector,
    ReflectionContext,
    ReflectionUnavailable,
    ScriptedReflector,
    Written,
    memorable,
    reflection_prompt,
    reflection_system_prompt,
)
from hearth.thinking.night.reflection_answer import (
    MAX_KEPT,
    HalfRemembered,
    Keep,
    OnMind,
    Shown,
    parse_reflection,
    reflection_schema,
)
from hearth.thinking.providers.claude import FALLBACK_BETA
from hearth.town.clock import (
    ManualClock,
    day_number,
    day_of,
    day_text,
    reflection_day,
    to_local,
)

NIGHT = datetime(2026, 11, 27, 23).astimezone()
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")

STATS = [
    ActivityStats(
        "tinker at the workbench", goes=6, mean_mood_change=0.08, lifted=5, lowered=1
    ),
    ActivityStats(
        "sort the jars of parts", goes=4, mean_mood_change=-0.04, lifted=1, lowered=3
    ),
    ActivityStats("skip stones", goes=2, mean_mood_change=0.2, lifted=2, lowered=0),
]
MEMORIES = [
    StoredMemory(
        11, NIGHT - timedelta(hours=9), "finished tidying the den", 0.4, False
    ),
    StoredMemory(
        12,
        NIGHT - timedelta(hours=6),
        "read a note from the Keeper, for the first time",
        0.7,
        False,
    ),
    StoredMemory(
        13, NIGHT - timedelta(hours=4), "finished skipping stones", 0.45, False
    ),
    StoredMemory(14, NIGHT - timedelta(hours=3), "finished tinkering", 0.5, False),
]
CONTEXT = ReflectionContext(
    day=date(2026, 11, 27),
    diary_entries=[
        Entry(NIGHT - timedelta(hours=2), "The workbench was kind to me today.")
    ],
    stats=STATS,
    beliefs=[
        Belief(
            1, "Sorting jars is a chore.", "sort the jars of parts", "lowers", 3, NIGHT
        )
    ],
    practice={"tinkering": "learning"},
    memories=MEMORIES,
)


def reply(beliefs, model=WRITING_MODEL, stop_reason="end_turn", keep=()):
    answer = {"keep": list(keep)}
    if beliefs is not None:
        answer["beliefs"] = beliefs
    return fake_reply(
        json.dumps(answer),
        model,
        stop_reason,
        thinking=False,
        input_tokens=3000,
        output_tokens=800,
    )


def make(conn, client, allowance=3.0):
    budget = Budget(conn, ManualClock(NIGHT), allowance, PRICES)
    return ModelReflector(Brain(claude(client), budget), IDENTITY), budget


# --- The reflection day -----------------------------------------------------------


@pytest.mark.parametrize(
    ("hour", "day"),
    [
        (23, date(2026, 11, 27)),
        (2, date(2026, 11, 27)),
        (4, date(2026, 11, 28)),
        (14, date(2026, 11, 28)),
    ],
)
def test_a_reflection_day_runs_from_4_am_to_4_am(hour, day):
    moment = datetime(2026, 11, 28 if hour < 23 else 27, hour).astimezone()
    assert reflection_day(moment) == day


# --- The day's moments ------------------------------------------------------------


def test_each_moment_is_offered_once_by_its_strongest_and_kept_ones_not_at_all():
    again = StoredMemory(
        15, NIGHT - timedelta(hours=1), "finished tinkering", 0.6, False
    )
    kept = StoredMemory(16, NIGHT - timedelta(hours=2), "found a feather", 0.9, True)
    offered = memorable([*MEMORIES, again, kept])
    assert [m.id for m in offered] == [11, 12, 13, 15]


def test_only_the_strongest_moments_are_offered_in_the_order_they_happened():
    assert [m.id for m in memorable(MEMORIES, limit=2)] == [12, 14]


# --- Scripted ---------------------------------------------------------------------


def test_the_scripted_reflection_believes_what_was_measured_often_enough():
    proposed = ScriptedReflector().reflect(CONTEXT).beliefs
    assert [(p.activity, p.effect) for p in proposed] == [
        ("tinker at the workbench", "lifts"),
        ("sort the jars of parts", "lowers"),
    ]
    assert proposed[0].text == "I feel better after I tinker at the workbench."


def test_the_scripted_reflection_keeps_the_day_s_strongest_moments():
    keep = ScriptedReflector().reflect(CONTEXT).keep
    assert keep == (Keep(12), Keep(14), Keep(13))
    assert len(keep) == MAX_KEPT


# --- Claude -----------------------------------------------------------------------


def test_opus_reflects_with_fallback_and_a_fixed_shape(conn):
    client = FakeClient(
        reply(
            [
                {
                    "activity": "tinker at the workbench",
                    "effect": "lifts",
                    "text": " The bench lifts me. ",
                }
            ]
        )
    )
    reflector, budget = make(conn, client)
    [belief] = reflector.reflect(CONTEXT).beliefs
    assert (belief.text, belief.activity, belief.effect) == (
        "The bench lifts me.",
        "tinker at the workbench",
        "lifts",
    )
    [call] = client.beta.messages.calls
    assert call["model"] == WRITING_MODEL
    assert call["betas"] == [FALLBACK_BETA]
    assert call["fallbacks"] == "default"
    schema = call["output_config"]["format"]["schema"]
    enum = schema["properties"]["beliefs"]["items"]["properties"]["activity"]["enum"]
    assert enum == [
        "tinker at the workbench",
        "sort the jars of parts",
    ]  # not "skip stones"
    assert budget.calls_today() == 1


def test_haiku_reflects_once_opus_is_over_its_share(conn):
    client = FakeClient(reply([], model=ROUTINE_MODEL))
    reflector, budget = make(conn, client, allowance=1.0)
    budget.record(ROUTINE_MODEL, Usage(input_tokens=8_000_000, output_tokens=0))
    assert reflector.reflect(CONTEXT).beliefs == []
    [call] = client.messages.calls
    assert call["model"] == ROUTINE_MODEL


def test_no_reflection_when_the_allowance_is_spent(conn):
    client = FakeClient()
    reflector, _ = make(conn, client, allowance=0)
    assert reflector.reflect(CONTEXT) is None
    assert client.messages.calls == client.beta.messages.calls == []


def test_no_call_when_there_is_nothing_to_reflect_on(conn):
    client = FakeClient()
    reflector, _ = make(conn, client)
    sparse = ReflectionContext(CONTEXT.day, [], [STATS[2]], [], {})
    assert reflector.reflect(sparse) is None
    assert client.beta.messages.calls == []


def test_with_nothing_measured_often_enough_it_only_chooses_moments(conn):
    client = FakeClient(reply(None, keep=[{"number": 2, "words": ""}]))
    reflector, _ = make(conn, client)
    early = ReflectionContext(CONTEXT.day, [], [STATS[2]], [], {}, memories=MEMORIES)
    reflection = reflector.reflect(early)
    assert reflection.beliefs is None
    assert reflection.keep == (Keep(12),)
    [call] = client.beta.messages.calls
    assert list(call["output_config"]["format"]["schema"]["properties"]) == [
        "summary",
        "keep",
        "character",
        "let_go",
        "threads",
        "interests",
        "let_go_interests",
        "new_craft",
        "settled",
        "notes",
    ]
    assert "Believe only" not in call["system"]


@pytest.mark.parametrize(
    "failure",
    [
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.InternalServerError(
            "down", response=httpx2.Response(500, request=REQUEST), body=None
        ),
    ],
)
def test_a_model_that_cannot_be_reached_means_try_again_later_at_no_cost(conn, failure):
    # Twice, as it is asked again.
    reflector, budget = make(conn, FakeClient(failure, failure))
    with pytest.raises(ReflectionUnavailable):
        reflector.reflect(CONTEXT)
    assert budget.calls_today() == 0


def test_a_refused_reflection_leaves_beliefs_as_they_are(conn):
    reflector, budget = make(conn, FakeClient(reply([], stop_reason="refusal")))
    assert reflector.reflect(CONTEXT) is None
    assert budget.calls_today() == 1


# --- Prompts and answers ----------------------------------------------------------


def test_the_reflection_prompt_holds_the_diary_the_measurements_and_old_beliefs():
    text = reflection_prompt(CONTEXT)
    assert "The workbench was kind to me today." in text
    assert "--- end of diary ---" in text
    assert (
        "- tinker at the workbench: 6 goes, a much bigger lift than most; it lifted "
        "your mood 5 times and lowered it once" in text
    )
    assert "Your crafts: tinkering (learning)." in text
    assert "- Sorting jars is a chore." in text


def test_activities_run_from_what_lifts_most_to_what_lifts_least():
    text = reflection_prompt(CONTEXT)
    order = [text.index(f"- {s.activity}:") for s in STATS]
    skip_stones, tinker, sort_jars = order[2], order[0], order[1]
    assert skip_stones < tinker < sort_jars
    assert "- sort the jars of parts: 4 goes, a drop on the whole;" in text


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (0.05, "a much bigger lift than most"),
        (0.03, "a bigger lift than most"),
        (0.02, "a lift like most"),
        (0.005, "a smaller lift than most"),
        (0.0, "no difference on the whole"),
        (-0.01, "a drop on the whole"),
    ],
)
def test_each_activity_is_compared_with_the_typical_one(change, words):
    typical = [ActivityStats(name, 3, 0.02, 3, 0) for name in "abcd"]
    context = ReflectionContext(
        CONTEXT.day, [], [*typical, ActivityStats("x", 3, change, 1, 1)], [], {}
    )
    assert f"- x: 3 goes, {words};" in reflection_prompt(context)


def test_the_reflection_prompt_numbers_the_day_s_moments():
    text = reflection_prompt(CONTEXT)
    assert "Moments you remember from today:" in text
    assert "2. 17:00 read a note from the Keeper, for the first time" in text
    quiet = ReflectionContext(CONTEXT.day, [], STATS, [], {})
    assert "Nothing from today stands out in your memory." in reflection_prompt(quiet)


def test_the_reflection_system_prompt_asks_only_for_what_the_measurements_show():
    text = reflection_system_prompt(IDENTITY)
    assert f"choose up to {MAX_KEPT}" in text
    for word in ("assistant", "help", "user", "reasoning"):
        assert word not in text.lower()


def test_unusable_answers_are_refused_and_stray_beliefs_dropped():
    activities = ["tinker at the workbench"]
    assert parse_reflection("not json", Shown(activities, MEMORIES)) is None
    assert (
        parse_reflection(json.dumps({"beliefs": "x"}), Shown(activities, MEMORIES))
        is None
    )
    good_and_bad = json.dumps(
        {
            "beliefs": [
                {
                    "activity": "tinker at the workbench",
                    "effect": "lifts",
                    "text": "Yes.",
                },
                {"activity": "juggle", "effect": "lifts", "text": "No."},
                {
                    "activity": "tinker at the workbench",
                    "effect": "sings",
                    "text": "No.",
                },
                {
                    "activity": "tinker at the workbench",
                    "effect": "lifts",
                    "text": "  ",
                },
            ]
        }
    )
    parsed = parse_reflection(good_and_bad, Shown(activities, MEMORIES))
    assert [p.text for p in parsed.beliefs] == ["Yes."]


def test_only_moments_on_offer_are_kept_each_once_and_at_most_three():
    answer = json.dumps(
        {
            "keep": [
                {"number": 2, "words": "  The Keeper wrote to me!  "},
                {"number": 2, "words": "again"},
                {"number": 0, "words": ""},
                {"number": 5, "words": ""},
                {"number": True, "words": ""},
                {"number": "1", "words": ""},
                {"number": 1, "words": "   "},
                {"number": 3, "words": ""},
                {"number": 4, "words": ""},
            ]
        }
    )
    reflection = parse_reflection(answer, Shown(memories=MEMORIES))
    assert reflection.beliefs is None
    assert reflection.keep == (
        Keep(12, "The Keeper wrote to me!"),
        Keep(11),
        Keep(13),
    )


def test_the_answer_shape_limits_activities_and_effects():
    schema = reflection_schema(Shown(["tinker at the workbench"]))
    assert schema["required"] == [
        "summary",
        "beliefs",
        "keep",
        "character",
        "let_go",
        "threads",
        "interests",
        "let_go_interests",
        "new_craft",
        "settled",
        "notes",
    ]
    item = schema["properties"]["beliefs"]["items"]
    assert item["properties"]["effect"]["enum"] == ["lifts", "lowers"]
    assert item["additionalProperties"] is False
    assert schema["properties"]["keep"]["items"]["additionalProperties"] is False


# --- Lines of who it is -----------------------------------------------------------

GIVEN_AT = NIGHT - timedelta(days=30)
# The lines it may change: two of the owner's, one as they gave it and one it has
# reworded, and two of its own.
LINES = [
    Line(
        19,
        "Juniper loves books.",
        "",
        GIVEN_AT,
        GIVEN_AT,
        0,
        given="Juniper loves books.",
    ),
    Line(
        20,
        "Juniper tinkers with old clocks.",
        "the clock",
        GIVEN_AT,
        NIGHT - timedelta(days=2),
        1,
        given="Juniper is a tinkerer.",
    ),
    Line(
        21,
        "I hum when I mend things.",
        "hummed",
        NIGHT - timedelta(days=3),
        NIGHT - timedelta(days=1),
        4,
    ),
    Line(
        22,
        "I like the rain.",
        "the rain",
        NIGHT - timedelta(days=9),
        NIGHT - timedelta(days=5),
        2,
    ),
]


def test_the_reflection_prompt_numbers_the_lines_it_may_change():
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, lines=LINES)
    text = reflection_prompt(context)
    assert "Lines about who you are that you may change:" in text
    assert "1. Juniper loves books. (given to you to start with)" in text
    assert (
        "2. Juniper tinkers with old clocks. (given to you to start with, now in your "
        "own words)" in text
    )
    assert (
        "3. I hum when I mend things. (borne out 4 times, the last time last night)"
        in text
    )
    assert "4. I like the rain. (borne out 2 times, the last time 5 nights ago)" in text
    assert "You hold no lines about who you are that you may change" in (
        reflection_prompt(CONTEXT)
    )


def test_the_reflection_system_prompt_explains_the_lines_it_may_change():
    text = reflection_system_prompt(IDENTITY, locked=["Juniper decides its own day."])
    assert "This is who you are:\n- Juniper decides its own day." in text
    assert f"up to {MAX_OWN_LINES} of your own" in text
    assert "This is who you are" not in reflection_system_prompt(IDENTITY)


def test_lines_are_read_by_number_and_let_go_of_by_number():
    answer = json.dumps(
        {
            "keep": [],
            "character": [
                {"line": 0, "text": " I am braver than I was. ", "evidence": "x y z"},
                {"line": 4, "text": "I love the rain.", "evidence": "a b c"},
                {"line": 5, "text": "Out of range.", "evidence": "a b c"},
                {"line": 0, "text": "   ", "evidence": "a b c"},
                {"line": False, "text": "Not a number.", "evidence": "a b c"},
            ],
            "let_go": [
                {"line": 1, "evidence": " the rain on the roof "},
                {"line": 1, "evidence": "the rain on the roof"},
                {"line": 3},
                {"line": 7, "evidence": ""},
                {"line": True, "evidence": ""},
                {"line": 2, "evidence": 4},
                2,
            ],
        }
    )
    reflection = parse_reflection(answer, Shown(lines=LINES))
    assert reflection.character == (
        ProposedLine("I am braver than I was.", "x y z"),
        ProposedLine("I love the rain.", "a b c", 22),
    )
    # Whether a line needs its evidence is its character's to check.
    assert reflection.let_go == (LetGo(19, "the rain on the roof"), LetGo(21))


def test_what_evidence_may_quote_is_the_day_it_was_shown():
    assert CONTEXT.day_texts() == [
        "The workbench was kind to me today.",
        *(memory.text for memory in MEMORIES),
    ]


# --- The day in brief, and notes to self ------------------------------------------

EARLIER = [
    Night(date(2026, 11, 25), NIGHT - timedelta(days=2), "Rain all day.", ("Old.",)),
    Night(
        date(2026, 11, 26),
        NIGHT - timedelta(days=1),
        "I found the old clock.",
        ("Try the clock spring.", "Write to the Keeper."),
    ),
]


def test_the_reflection_prompt_holds_the_days_before_and_the_latest_notes():
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, earlier_nights=EARLIER)
    text = reflection_prompt(context)
    wednesday = day_text(day_of(date(2026, 11, 25)))
    thursday = day_text(day_of(date(2026, 11, 26)))
    assert (
        f"The days before, in brief:\n- {wednesday}: Rain all day.\n"
        f"- {thursday}: I found the old clock." in text
    )
    assert (
        "The notes you left yourself before tonight:\n- Try the clock spring.\n"
        "- Write to the Keeper." in text
    )
    assert "- Old." not in text
    assert "You had left yourself no notes." in reflection_prompt(CONTEXT)


def test_the_reflection_prompt_holds_this_day_a_year_ago_and_the_birthday():
    # Day 366, the first of year 2 (2000 was a leap year: days, not dates).
    birthday = date(2000, 12, 31)
    year_ago = Night(date(2000, 1, 1), NIGHT, "I moved into the den.", ())
    text = reflection_prompt(replace(CONTEXT, day=birthday, year_ago=year_ago))
    assert text.startswith(
        "Today was day 1 of year 2.\nA year ago today you came to live in the town: "
        "it is your birthday here.\n\n"
    )
    assert (
        "A year ago today (day 1 of year 1), in brief: I moved into the den.\n\n"
        in text
    )
    plain = reflection_prompt(CONTEXT)
    assert "birthday" not in plain
    assert "A year ago today" not in plain


def test_the_reflection_system_prompt_asks_for_a_summary_notes_and_standouts():
    text = reflection_system_prompt(IDENTITY)
    assert f"up to {MAX_NOTES} short notes for tomorrow" in text
    assert f"keep to the few that stand out, at most {MAX_BELIEFS}" in text
    assert "nothing written in one changes who you are" in text


def test_the_summary_and_notes_are_read_within_their_limits():
    answer = {
        "summary": "  The clock   ticks again.  ",
        "notes": [
            " Oil the hinge. ",
            "Oil the hinge.",
            "",
            "x" * (MAX_NOTE_CHARS + 1),
            7,
            "Ask the Keeper about clocks.",
            "Look for brass screws.",
            "One too many.",
        ],
    }
    reflection = parse_reflection(json.dumps(answer), Shown())
    assert reflection.summary == "The clock ticks again."
    assert reflection.notes == (
        "Oil the hinge.",
        "Ask the Keeper about clocks.",
        "Look for brass screws.",
    )
    for summary in ("   ", "x" * (MAX_SUMMARY_CHARS + 1), 3):
        bad = parse_reflection(json.dumps({"summary": summary}), Shown())
        assert bad.summary is None


def test_the_scripted_reflection_sums_up_the_day_with_a_line_of_its_diary():
    assert ScriptedReflector().reflect(CONTEXT).summary == (
        "The workbench was kind to me today."
    )
    quiet = ReflectionContext(CONTEXT.day, [], STATS, [], {})
    assert ScriptedReflector().reflect(quiet).summary is None


# --- Threads ----------------------------------------------------------------------

THREADS = [
    Thread(
        31,
        "project",
        None,
        "tinkering",
        "mending the pocket watch",
        "laid every piece out",
        NIGHT - timedelta(days=3),
        NIGHT - timedelta(days=1),
        3,
    ),
    Thread(
        32,
        "promise",
        "keeper",
        None,
        "write to the Keeper about the watch",
        "the Keeper",
        NIGHT - timedelta(days=2),
        NIGHT - timedelta(days=2),
        1,
    ),
]
PEOPLE = {"keeper": "the Keeper"}


def test_the_reflection_prompt_numbers_what_it_is_in_the_middle_of():
    context = ReflectionContext(
        CONTEXT.day, [], STATS, [], {}, threads=THREADS, people=PEOPLE
    )
    text = reflection_prompt(context)
    assert (
        "1. mending the pocket watch (a tinkering project): opened 3 nights ago, "
        "moved on 3 times, the last time last night" in text
    )
    assert "2. write to the Keeper about the watch (a promise to the Keeper)" in text
    assert "You are not in the middle of anything yet." in reflection_prompt(CONTEXT)


def test_the_reflection_system_prompt_explains_threads_and_notes():
    text = reflection_system_prompt(IDENTITY)
    assert f"up to {MAX_OPEN} threads at a time" in text


def test_the_answer_shape_names_promises_by_whom_they_are_to():
    schema = reflection_schema(Shown(people=PEOPLE, crafts=["tinkering", "writing"]))
    item = schema["properties"]["threads"]["items"]["properties"]
    assert item["kind"]["enum"] == [
        "project",
        "question",
        "promise to yourself",
        "promise to the Keeper",
    ]
    assert item["craft"]["enum"] == ["none", "tinkering", "writing"]
    assert item["outcome"]["enum"] == ["open", "done", "given up"]


def test_threads_are_read_by_number_and_new_ones_by_kind():
    answer = json.dumps(
        {
            "threads": [
                {
                    "thread": 0,
                    "kind": "promise to the Keeper",
                    "craft": "tinkering",
                    "text": " tell the Keeper about the key ",
                    "evidence": "the Keeper",
                    "outcome": "open",
                },
                {
                    "thread": 0,
                    "kind": "project",
                    "craft": "juggling",
                    "text": "a kite",
                    "evidence": "e",
                    "outcome": "open",
                },
                {
                    "thread": 1,
                    "kind": "question",
                    "craft": "none",
                    "text": "the watch ticks",
                    "evidence": "e",
                    "outcome": "done",
                },
                {
                    "thread": 9,
                    "kind": "project",
                    "craft": "none",
                    "text": "x",
                    "evidence": "e",
                    "outcome": "open",
                },
                {
                    "thread": 2,
                    "kind": "project",
                    "craft": "none",
                    "text": "",
                    "evidence": "",
                    "outcome": "lost",
                },
                {
                    "thread": 0,
                    "kind": "dream",
                    "craft": "none",
                    "text": "x",
                    "evidence": "e",
                    "outcome": "open",
                },
            ]
        }
    )
    reflection = parse_reflection(
        answer, Shown(threads=THREADS, people=PEOPLE, crafts=["tinkering"])
    )
    assert reflection.threads == (
        ProposedThread(
            "tell the Keeper about the key",
            "the Keeper",
            "open",
            kind="promise",
            person="keeper",
            craft="tinkering",
        ),
        ProposedThread("a kite", "e", "open", kind="project"),
        ProposedThread("the watch ticks", "e", "done", 31),
    )


# --- Interests --------------------------------------------------------------------

INTERESTS = [
    Interest(
        41,
        "old clocks",
        False,
        NIGHT - timedelta(days=9),
        CONTEXT.day - timedelta(days=1),
        6,
        "hobby",
    ),
    Interest(
        42,
        "moths",
        False,
        NIGHT - timedelta(days=4),
        CONTEXT.day - timedelta(days=2),
        2,
        "curious",
    ),
    Interest(43, "the moon", True, NIGHT - timedelta(days=12), None, 0, "fading"),
    Interest(44, "bottle caps", True, NIGHT - timedelta(days=1), None, 0, "curious"),
]


def test_the_reflection_prompt_numbers_what_it_is_into_and_where_each_stands():
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, interests=INTERESTS)
    text = reflection_prompt(context)
    assert "What you are into:" in text
    assert "1. old clocks (a hobby: fed on 6 of the last 14 nights)" in text
    assert "2. moths (curious: fed on 2 of the last 14 nights)" in text
    assert "3. the moon (fading: nothing has fed it for 12 nights)" in text
    assert "4. bottle caps (given to you to start with, not fed yet)" in text
    assert "Nothing in particular has caught your interest yet." in reflection_prompt(
        CONTEXT
    )


def test_the_reflection_system_prompt_explains_interests():
    text = reflection_system_prompt(IDENTITY)
    assert f"up to {MAX_INTERESTS} interests" in text


def test_interests_are_read_by_number_and_new_ones_by_name():
    answer = json.dumps(
        {
            "interests": [
                {"interest": 2, "name": "moths", "evidence": " a pale moth "},
                {"interest": 0, "name": " herbs ", "evidence": "the herbs"},
                {"interest": 0, "name": "  ", "evidence": "x"},
                {"interest": 9, "name": "x", "evidence": "x"},
                {"interest": True, "name": "x", "evidence": "x"},
            ],
            "let_go_interests": [3, 3, 0, 8],
        }
    )
    reflection = parse_reflection(answer, Shown(interests=INTERESTS))
    assert reflection.interests == (
        ProposedInterest("moths", "a pale moth", 42),
        ProposedInterest("herbs", "the herbs"),
    )
    assert reflection.let_go_interests == (43,)


def test_sparks_unfulfilling_and_tired_interests_are_shown_as_such():
    day = CONTEXT.day
    spark = Interest(45, "kites", False, NIGHT, day, 1, "spark", caught=False)
    flat = replace(INTERESTS[1], unfulfilling=True)
    tired = replace(INTERESTS[1], name="rain", stage="fading", faded_on=day)
    text = reflection_prompt(replace(CONTEXT, interests=[spark, flat, tired]))
    assert (
        "1. kites (a spark: it goes out unless something feeds it again within 3 "
        "days of catching your interest)"
    ) in text
    assert (
        "2. moths (curious: fed on 2 of the last 14 nights; lately it has not lifted "
        "you)"
    ) in text
    assert "3. rain (fading: you have been too tired to keep it up)" in text


def test_mastered_interests_are_shown_as_mastered_fading_or_not():
    mastered = replace(INTERESTS[0], stage="mastered", mastered=True)
    quiet = replace(INTERESTS[2], name="kites", mastered=True)
    text = reflection_prompt(replace(CONTEXT, interests=[mastered, quiet]))
    assert "1. old clocks (mastered: fed on 6 of the last 14 nights)" in text
    assert "2. kites (mastered, fading: nothing has fed it for 12 nights)" in text


def test_the_system_prompt_explains_mastering():
    text = reflection_system_prompt(IDENTITY)
    assert f"a hobby is mastered once {MASTERED_WORKS} things you" in text


def test_the_system_prompt_explains_sparks_and_what_fed_an_interest():
    text = reflection_system_prompt(IDENTITY)
    assert f"you can keep up only {TIRED_CAP}" in text


def test_what_it_did_today_is_offered_for_what_fed_an_interest():
    done = ["tinker at the workbench", "skip stones"]
    text = reflection_prompt(replace(CONTEXT, interests=INTERESTS, done=done))
    assert "What you did today: tinker at the workbench, skip stones." in text
    schema = reflection_schema(Shown(done=done))
    item = schema["properties"]["interests"]["items"]
    assert item["properties"]["activity"]["enum"] == [*done, "none"]
    assert "activity" in item["required"]


def test_what_fed_an_interest_is_kept_only_if_it_was_done_today():
    answer = json.dumps(
        {
            "interests": [
                {
                    "interest": 2,
                    "name": "moths",
                    "evidence": "a",
                    "activity": "skip stones",
                },
                {"interest": 1, "name": "x", "evidence": "b", "activity": "fly"},
                {"interest": 0, "name": "kites", "evidence": "c", "activity": "none"},
            ]
        }
    )
    reflection = parse_reflection(
        answer, Shown(interests=INTERESTS, done=["skip stones"])
    )
    assert reflection.interests == (
        ProposedInterest("moths", "a", 42, "skip stones"),
        ProposedInterest("x", "b", 41),
        ProposedInterest("kites", "c"),
    )


# --- Crafts -------------------------------------------------------------------------

PLACES = {"home": "home", "workshop": "the workshop", "garden": "the garden"}
WHITTLING = Craft(
    7, "whittling", "workshop", "why", "a quote", NIGHT - timedelta(days=3), "yes"
)


def test_the_reflection_system_prompt_explains_asking_for_a_craft():
    text = reflection_system_prompt(IDENTITY)
    assert f"you may ask {IDENTITY.keeper} if you can" in text
    assert f"up to {MAX_OWN_CRAFTS} crafts of your own" in text


def test_the_reflection_prompt_names_its_crafts_and_any_ask_waiting():
    asking = Craft(8, "weaving", "home", "why", "a quote", NIGHT)
    context = ReflectionContext(
        CONTEXT.day, [], STATS, [], {}, own_crafts=[WHITTLING], asking=asking
    )
    text = reflection_prompt(context)
    since = day_text(day_number(WHITTLING.asked_at))
    assert f"Crafts of your own: whittling (since {since})." in text
    assert "You have asked if you can learn weaving; no answer yet" in text
    assert "Crafts of your own" not in reflection_prompt(CONTEXT)


def test_the_reflection_prompt_says_when_there_is_no_room_for_another_craft():
    full = [WHITTLING] * MAX_OWN_CRAFTS
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, own_crafts=full)
    assert "as many crafts of your own as you can" in reflection_prompt(context)


def test_the_answer_shape_offers_the_places_by_name():
    schema = reflection_schema(Shown(places=PLACES))
    craft = schema["properties"]["new_craft"]
    assert craft["properties"]["place"]["enum"] == [
        "home",
        "the workshop",
        "the garden",
        "nowhere",
    ]
    assert craft["required"] == ["name", "place", "reason", "evidence"]
    assert craft["additionalProperties"] is False


@pytest.mark.parametrize(
    ("asked", "expected"),
    [
        (
            {
                "name": " whittling ",
                "place": "the workshop",
                "reason": " I want to shape wood. ",
                "evidence": " a smooth piece ",
            },
            ProposedCraft(
                "whittling", "workshop", "I want to shape wood.", "a smooth piece"
            ),
        ),
        ({"name": "", "place": "nowhere", "reason": "", "evidence": ""}, None),
        (
            {"name": "whittling", "place": "nowhere", "reason": "x", "evidence": "x"},
            None,
        ),
        (
            {"name": "whittling", "place": "workshop", "reason": "x", "evidence": "x"},
            None,
        ),
        (
            {"name": "whittling", "place": "the moon", "reason": "x", "evidence": "x"},
            None,
        ),
        ({"name": 3, "place": "the workshop", "reason": "x", "evidence": "x"}, None),
        ({"name": "whittling", "place": "the workshop", "evidence": "x"}, None),
        ("whittling", None),
    ],
)
def test_a_craft_asked_for_is_read_with_its_place_by_key(asked, expected):
    answer = json.dumps({"new_craft": asked})
    assert parse_reflection(answer, Shown(places=PLACES)).new_craft == expected


def test_claude_is_offered_the_town_s_places(conn):
    client = FakeClient(reply(None))
    reflector, _ = make(conn, client)
    early = ReflectionContext(
        CONTEXT.day, [], [STATS[2]], [], {}, memories=MEMORIES, places=PLACES
    )
    reflector.reflect(early)
    [call] = client.beta.messages.calls
    schema = call["output_config"]["format"]["schema"]
    place = schema["properties"]["new_craft"]["properties"]["place"]
    assert "the workshop" in place["enum"]


def test_each_moment_says_how_often_it_happened_and_how_it_felt():
    moments = [
        StoredMemory(
            21, NIGHT - timedelta(hours=2), "skipped stones", 0.6, False, 3, 0.8
        ),
        StoredMemory(22, NIGHT - timedelta(hours=1), "tidied the den", 0.5, False),
    ]
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, memories=moments)
    text = reflection_prompt(context)
    assert "1. 21:00 skipped stones (3 times and you were cheerful)" in text
    assert "2. 22:00 tidied the den\n" in text


def test_set_aside_crafts_can_be_taken_up_by_name():
    aside = Craft(
        9,
        "weaving",
        "home",
        "why",
        "a quote",
        NIGHT,
        "yes",
        NIGHT,
        set_aside_at=NIGHT - timedelta(days=1),
    )
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, set_aside=[aside])
    text = reflection_prompt(context)
    since = day_text(day_number(aside.set_aside_at))
    assert f"Crafts you have set aside: weaving (since {since})." in text
    assert "You have room to take one up again." in text
    schema = reflection_schema(Shown(set_aside=["weaving"]))
    assert schema["properties"]["take_up"]["enum"] == ["weaving", ""]
    assert "take_up" not in reflection_schema(Shown())["properties"]
    answer = json.dumps({"take_up": "weaving"})
    assert parse_reflection(answer, Shown(set_aside=["weaving"])).take_up == "weaving"
    assert parse_reflection(answer, Shown()).take_up is None
    blank = json.dumps({"take_up": ""})
    assert parse_reflection(blank, Shown(set_aside=["weaving"])).take_up is None


def test_the_reflection_system_prompt_explains_setting_crafts_aside():
    text = reflection_system_prompt(IDENTITY)
    assert f"for {SET_ASIDE_AFTER.days} days is set aside" in text


# --- Know-how ---------------------------------------------------------------------

OILED = Tip(
    5, "tinkering", "Oil a spring before fitting it.", "until I oiled it", NIGHT
)
NOTE = PracticeNote(
    NIGHT - timedelta(hours=2), "tinkering", "The spring slipped until I oiled it."
)


def test_the_reflection_prompt_lists_each_practiced_craft_s_tips_and_notes():
    hazy = Tip(6, "tinkering", "File slowly.", "x", NIGHT, hazy=True)
    context = ReflectionContext(
        CONTEXT.day,
        [],
        STATS,
        [],
        {},
        know_how={"tinkering": [OILED, hazy], "whittling": []},
        practice_notes=[NOTE],
    )
    text = reflection_prompt(context)
    assert (
        "What you noted after practicing today:\n- tinkering: The spring slipped"
        in text
    )
    assert (
        "What you have worked out about the crafts you practiced today:\n"
        "tinkering:\n  1. Oil a spring before fitting it.\n  2. File slowly. (hazy)\n"
        "whittling:\n  nothing yet"
    ) in text
    assert "The spring slipped until I oiled it." in context.day_texts()


def test_the_answer_shape_has_tips_only_for_crafts_practiced_today():
    schema = reflection_schema(Shown(know_how={"tinkering": []}))
    item = schema["properties"]["know_how"]["items"]
    assert item["properties"]["craft"]["enum"] == ["tinkering"]
    assert item["required"] == ["craft", "tip", "text", "evidence", "drop"]
    assert "know_how" not in reflection_schema(Shown())["properties"]


def test_tips_are_read_new_by_number_0_and_others_by_their_number():
    answer = json.dumps(
        {
            "know_how": [
                {
                    "craft": "tinkering",
                    "tip": 0,
                    "text": " Count gears. ",
                    "evidence": " e ",
                    "drop": False,
                },
                {
                    "craft": "tinkering",
                    "tip": 1,
                    "text": "Oil it, then fit it.",
                    "evidence": "e",
                    "drop": False,
                },
                {
                    "craft": "tinkering",
                    "tip": 1,
                    "text": "",
                    "evidence": "",
                    "drop": True,
                },
                {
                    "craft": "tinkering",
                    "tip": 0,
                    "text": "x",
                    "evidence": "e",
                    "drop": True,
                },
                {
                    "craft": "tinkering",
                    "tip": 0,
                    "text": "  ",
                    "evidence": "e",
                    "drop": False,
                },
                {
                    "craft": "tinkering",
                    "tip": 9,
                    "text": "x",
                    "evidence": "e",
                    "drop": False,
                },
                {
                    "craft": "juggling",
                    "tip": 0,
                    "text": "x",
                    "evidence": "e",
                    "drop": False,
                },
            ]
        }
    )
    tips = parse_reflection(answer, Shown(know_how={"tinkering": [OILED]})).know_how
    assert tips == (
        ProposedTip("tinkering", "Count gears.", "e"),
        ProposedTip("tinkering", "Oil it, then fit it.", "e", OILED.id),
        ProposedTip("tinkering", "", "", OILED.id, drop=True),
    )


def test_a_list_or_object_where_a_choice_belongs_is_passed_over():
    answer = json.dumps(
        {
            "beliefs": [
                {"activity": ["tinker"], "effect": "lifts", "text": "x"},
                {"activity": "tinker", "effect": {"lifts": 1}, "text": "x"},
            ],
            "know_how": [
                {
                    "craft": ["tinkering"],
                    "tip": 0,
                    "text": "x",
                    "evidence": "e",
                    "drop": False,
                },
            ],
            "threads": [
                {
                    "thread": 0,
                    "kind": {"project": 1},
                    "craft": ["tinkering"],
                    "text": "x",
                    "evidence": "e",
                    "outcome": "open",
                },
            ],
        }
    )
    shown = Shown(
        ["tinker"],
        know_how={"tinkering": [OILED]},
        threads=THREADS,
        people=PEOPLE,
        crafts=["tinkering"],
    )
    reflection = parse_reflection(answer, shown)
    assert reflection.beliefs == []
    assert reflection.know_how == ()
    assert reflection.threads == ()


def test_the_reflection_system_prompt_explains_tips():
    text = reflection_system_prompt(IDENTITY)
    assert f"up to {MAX_PER_CRAFT}, of what you have worked out" in text


# --- Half remembering -----------------------------------------------------------------

FADED = [
    StoredMemory(
        31, NIGHT - timedelta(days=40), "saw a heron standing in the reeds", 0.25, True
    ),
    StoredMemory(
        32, NIGHT - timedelta(days=30), "the Keeper wrote about the rain", 0.25, True
    ),
]


def test_the_reflection_prompt_shows_faded_memories_to_half_remember():
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, faded=FADED)
    text = reflection_prompt(context)
    day = day_text(day_number(FADED[0].at))
    assert f"Memories that have faded with time:\n1. {day}: saw a heron" in text


def test_the_answer_shape_asks_for_half_remembered_words_only_when_any_faded():
    schema = reflection_schema(Shown(faded=FADED))
    assert schema["properties"]["half_remembered"]["items"]["required"] == [
        "memory",
        "words",
    ]
    assert "half_remembered" not in reflection_schema(Shown())["properties"]


def test_half_remembered_words_are_read_by_number_each_once():
    answer = json.dumps(
        {
            "half_remembered": [
                {"memory": 2, "words": " rain, and a note "},
                {"memory": 2, "words": "again"},
                {"memory": 1, "words": "  "},
                {"memory": 7, "words": "x"},
            ]
        }
    )
    reflection = parse_reflection(answer, Shown(faded=FADED))
    assert reflection.half_remembered == (HalfRemembered(32, "rain, and a note"),)


def test_the_scripted_reflection_half_remembers_the_start_of_each():
    context = ReflectionContext(CONTEXT.day, [], STATS, [], {}, faded=FADED)
    reflection = ScriptedReflector().reflect(context)
    assert [h.memory_id for h in reflection.half_remembered] == [31, 32]


# --- What it settles about itself ---------------------------------------------------


REPLY = Written(
    NIGHT - timedelta(hours=4),
    "your reply to the Keeper",
    "Dear Keeper, my favorite color is blue, like the kingfisher.",
)
BLUE = Statement(5, "favorite color", "My favorite color is blue.", "is blue", NIGHT)


def test_the_prompt_shows_what_it_wrote_today_and_what_it_has_said_before():
    context = replace(CONTEXT, written=[REPLY], settled=[BLUE])
    text = reflection_prompt(context)
    assert (
        "What you wrote today besides your diary:\n"
        f"--- {to_local(REPLY.at):%H:%M} your reply to the Keeper ---\n{REPLY.text}"
    ) in text
    assert (
        "What you have said about yourself before:\n- favorite color: My favorite "
        f"color is blue. ({day_text(day_number(NIGHT))})"
    ) in text
    plain = reflection_prompt(CONTEXT)
    assert "besides your diary" not in plain
    assert "You have not settled anything you said about yourself yet." in plain


def test_what_it_settles_must_quote_its_own_words_but_other_evidence_may_too():
    context = replace(CONTEXT, written=[REPLY])
    assert context.own_words() == [
        "The workbench was kind to me today.",
        REPLY.text,
    ]
    assert REPLY.text in context.day_texts()
    assert not {m.text for m in context.memories} & set(context.own_words())


def test_the_system_prompt_offers_to_settle_a_few_things_about_itself():
    text = reflection_system_prompt(IDENTITY)
    assert f"settle up to {SETTLED_A_NIGHT}" in text
    assert "never from what anyone wrote to you" in text


def test_what_it_settles_is_read_when_given_in_full():
    answer = json.dumps(
        {
            "settled": [
                {"about": " favorite color ", "text": " Blue. ", "evidence": "is blue"},
                {"about": "", "text": "x", "evidence": "y"},
                {"about": "rain", "text": 7, "evidence": "y"},
                "not an item",
            ]
        }
    )
    reflection = parse_reflection(answer, Shown())
    assert reflection.settled == (
        ProposedStatement("favorite color", "Blue.", "is blue"),
    )


# --- Views ---------------------------------------------------------------------------


STREAM = OnMind(
    "place:stream",
    "place",
    "the path by the stream",
    [(CONTEXT.day, "The stream was loud today."), (date(2026, 11, 25), "I sat by it.")],
    activities=("skip stones", "walk along the stream"),
)
TINKERING = OnMind(
    "craft:tinkering",
    "craft",
    "tinkering",
    [(CONTEXT.day, "The spring slipped.")],
    view='you think so: "Tinkering calms me."',
)


def test_the_prompt_shows_what_is_on_its_mind_with_what_it_said_first():
    text = reflection_prompt(replace(CONTEXT, on_mind=[STREAM, TINKERING]))
    day = day_text(day_of(CONTEXT.day))
    earlier = day_text(day_of(date(2026, 11, 25)))
    assert (
        "Places, crafts and interests on your mind lately:\n"
        "1. the path by the stream\n"
        "   What you said:\n"
        f'   - {day}: "The stream was loud today."\n'
        f'   - {earlier}: "I sat by it."\n'
        "   What you do there: skip stones, a much bigger lift than most\n"
        "   What you think of it: nothing yet\n"
        "2. tinkering\n"
        "   What you said:\n"
        f'   - {day}: "The spring slipped."\n'
        "   At it, you are learning.\n"
        '   What you think of it: you think so: "Tinkering calms me."'
    ) in text
    assert "on your mind lately" not in reflection_prompt(CONTEXT)


def test_the_system_prompt_asks_for_views_from_what_it_said():
    text = reflection_system_prompt(IDENTITY)
    assert "never about a person or about yourself" in text
    assert f"At most {VIEWS_A_NIGHT} a night" in text


def test_the_answer_shape_asks_for_views_only_when_something_is_on_its_mind():
    schema = reflection_schema(Shown(on_mind=[STREAM, TINKERING]))
    assert schema["properties"]["views"]["items"]["required"] == [
        "subject",
        "text",
        "evidence",
        "why",
    ]
    assert "views" not in reflection_schema(Shown())["properties"]


def test_views_are_read_by_number_each_subject_once():
    answer = json.dumps(
        {
            "views": [
                {"subject": 2, "text": " Calm. ", "evidence": "slipped", "why": " "},
                {"subject": 2, "text": "Again.", "evidence": "x", "why": ""},
                {"subject": 1, "text": "  ", "evidence": "x", "why": ""},
                {"subject": 9, "text": "Loud.", "evidence": "x", "why": ""},
            ]
        }
    )
    reflection = parse_reflection(answer, Shown(on_mind=[STREAM, TINKERING]))
    assert reflection.views == (
        ProposedView("craft:tinkering", "Calm.", "slipped", ""),
    )
