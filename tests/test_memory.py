from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.memory import (
    FINISHED_STRENGTH,
    FIRST_TIME_STRENGTH,
    HALF_LIFE,
    RECALL_BOOST,
    RECALL_COOLDOWN,
    RECALL_LIMIT,
    REFUSED_STRENGTH,
    REREAD_BOOST,
    Memory,
    strength_now,
    when_text,
)
from hearth.world import Event

START = datetime(2026, 11, 27, 14, tzinfo=UTC)


@pytest.fixture
def memory(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Memory(conn)
    conn.close()


def memories(memory):
    return memory.conn.execute(
        "SELECT text, strength, recalls FROM memories ORDER BY id"
    ).fetchall()


def finished(text, at=START):
    return Event(at, "finished", text)


# --- The feed ---------------------------------------------------------------------


def test_the_feed_keeps_entries_in_order(memory):
    memory.add_feed(START, "did", "started tidying the den")
    memory.add_feed(START + timedelta(minutes=1), "felt", "felt a little bored")
    entries = memory.recent_feed()
    assert [(entry.kind, entry.text) for entry in entries] == [
        ("did", "started tidying the den"),
        ("felt", "felt a little bored"),
    ]
    assert entries[0].at == START


def test_recent_feed_returns_the_latest_entries_oldest_first(memory):
    for number in range(5):
        memory.add_feed(START + timedelta(minutes=number), "did", f"thing {number}")
    assert [entry.text for entry in memory.recent_feed(limit=2)] == [
        "thing 3",
        "thing 4",
    ]


def test_only_known_feed_kinds_are_accepted(memory):
    with pytest.raises(storage.sqlite3.IntegrityError):
        memory.add_feed(START, "dreamed", "a strange dream")


# --- What becomes a memory --------------------------------------------------------


def test_doing_something_for_the_first_time_makes_a_strong_memory(memory):
    memory.record(finished("finished watching the stars"), place="garden")
    memory.record(
        finished("finished watching the stars", START + timedelta(days=1)),
        place="garden",
    )
    assert [(row["text"], row["strength"]) for row in memories(memory)] == [
        ("finished watching the stars, for the first time", FIRST_TIME_STRENGTH),
        ("finished watching the stars", FINISHED_STRENGTH),
    ]


def test_refusals_are_remembered_as_lessons(memory):
    memory.record(
        Event(START, "refused", "could not sleep: you can only sleep at night"),
        place="home",
    )
    assert [(row["text"], row["strength"]) for row in memories(memory)] == [
        ("could not sleep: you can only sleep at night", REFUSED_STRENGTH)
    ]


@pytest.mark.parametrize("kind", ["started", "arrived"])
def test_small_events_only_go_in_the_feed(memory, kind):
    memory.record(Event(START, kind, "something small"), place="home")
    assert memories(memory) == []
    assert [entry.text for entry in memory.recent_feed()] == ["something small"]


# --- Fading and recall ------------------------------------------------------------


def test_strength_halves_every_half_life():
    assert strength_now(0.8, START, START + HALF_LIFE) == pytest.approx(0.4)
    assert strength_now(0.8, START, START + 2 * HALF_LIFE) == pytest.approx(0.2)
    assert strength_now(0.8, START, START - timedelta(hours=1)) == 0.8


def test_recall_brings_back_memories_of_this_place_only(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)
    memory.remember(START, "workshop", "fixed the lamp", 0.9)
    recalled = memory.recall("garden", START + timedelta(hours=2))
    assert [recollection.text for recollection in recalled] == ["saw a hedgehog"]


def test_recall_picks_the_strongest_few(memory):
    for number in range(RECALL_LIMIT + 2):
        memory.remember(START, "garden", f"memory {number}", 0.3 + 0.1 * number)
    recalled = memory.recall("garden", START + timedelta(hours=2))
    assert len(recalled) == RECALL_LIMIT
    assert "memory 0" not in [recollection.text for recollection in recalled]


def test_recall_strengthens_what_it_brings_back(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)
    now = START + timedelta(hours=2)
    expected = strength_now(0.6, START, now) + RECALL_BOOST
    [recollection] = memory.recall("garden", now)
    assert recollection.strength == pytest.approx(expected)
    [row] = memories(memory)
    assert row["strength"] == pytest.approx(expected)
    assert row["recalls"] == 1


def test_faded_memories_are_left_out_but_never_deleted(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)
    assert memory.recall("garden", START + 5 * HALF_LIFE) == []
    assert len(memories(memory)) == 1


def test_very_recent_memories_are_left_to_the_feed(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)
    assert memory.recall("garden", START + timedelta(minutes=30)) == []


def test_a_memory_is_not_recalled_again_too_soon(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)
    first = START + timedelta(hours=2)
    assert memory.recall("garden", first)
    assert memory.recall("garden", first + timedelta(hours=1)) == []
    assert memory.recall("garden", first + RECALL_COOLDOWN)


def test_a_memory_recalled_often_outlasts_one_that_is_not(memory):
    memory.remember(START, "garden", "often recalled", 0.5)
    memory.remember(START, "stream", "never recalled", 0.5)
    now = START
    for _ in range(6):
        now += RECALL_COOLDOWN
        memory.recall("garden", now)
    often = memory.recall("garden", now + RECALL_COOLDOWN)
    never = memory.recall("stream", now + RECALL_COOLDOWN)
    assert often
    assert never == []


# --- Times ------------------------------------------------------------------------


def local(year, month, day, hour):
    return datetime(year, month, day, hour).astimezone()


@pytest.mark.parametrize(
    ("then", "expected"),
    [
        (local(2026, 11, 27, 9), "earlier today"),
        (local(2026, 11, 26, 21), "yesterday"),
        (local(2026, 11, 23, 12), "on Monday"),
        (local(2026, 11, 3, 12), "on 3 November"),
    ],
)
def test_when_things_happened_in_plain_words(then, expected):
    assert when_text(then, local(2026, 11, 27, 15)) == expected


def test_recollections_say_when(memory):
    memory.remember(local(2026, 11, 26, 21), "garden", "watched the stars", 0.8)
    [recollection] = memory.recall("garden", local(2026, 11, 27, 9))
    assert (
        recollection.describe(local(2026, 11, 27, 9)) == "yesterday: watched the stars"
    )


def test_rereading_a_day_strengthens_that_day_s_memories(memory):
    tuesday = local(2026, 11, 24, 15)
    memory.remember(tuesday, "garden", "saw a heron", 0.6)
    memory.remember(tuesday + timedelta(days=1), "garden", "rained all day", 0.6)
    now = local(2026, 11, 27, 20)

    assert memory.strengthen_day(tuesday.date(), now) == 1
    rows = {row["text"]: row["strength"] for row in memories(memory)}
    assert rows["saw a heron"] == pytest.approx(
        strength_now(0.6, tuesday, now) + REREAD_BOOST
    )
    assert rows["rained all day"] == 0.6


def test_memories_about_a_person_are_recalled_wherever_they_were_made(memory):
    memory.remember(
        START, "home", "the Keeper wrote about the rain", 0.7, person="keeper"
    )
    memory.remember(START, "home", "tidied the den", 0.9)
    recalled = memory.recall_about("keeper", START + timedelta(hours=2))
    assert [recollection.text for recollection in recalled] == [
        "the Keeper wrote about the rain"
    ]
