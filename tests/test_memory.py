from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.fixation import MEMORY_CEILING
from hearth.memory import (
    FINISHED_STRENGTH,
    FIRST_TIME_STRENGTH,
    FLOOR,
    HALF_LIFE,
    KEEP_AFTER_RECALLS,
    KEEP_STRENGTH,
    KEPT_FLOOR,
    KEPT_HALF_LIFE,
    LOOKBACK,
    MAX_KEPT_CHARS,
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


# --- Floors and kept memories -----------------------------------------------------


def ids(memory):
    return [row["id"] for row in memory.conn.execute("SELECT id FROM memories")]


def test_no_memory_fades_below_its_floor():
    assert strength_now(0.8, START, START + 50 * HALF_LIFE) == FLOOR
    kept_later = START + KEPT_HALF_LIFE
    assert strength_now(0.8, START, kept_later, kept=True) == pytest.approx(0.4)
    assert strength_now(0.8, START, START + 50 * KEPT_HALF_LIFE, kept=True) == (
        KEPT_FLOOR
    )


def test_rereading_an_old_day_brings_its_memories_back(memory):
    old_day = local(2026, 10, 20, 15)
    memory.remember(old_day, "garden", "saw a heron", 0.6)
    now = local(2026, 11, 27, 15)
    assert memory.recall("garden", now) == []
    memory.strengthen_day(old_day.date(), now)
    [recollection] = memory.recall("garden", now)
    assert recollection.text == "saw a heron"


def test_a_kept_memory_comes_back_by_place_long_after(memory):
    memory.remember(START, "garden", "saw a heron", 0.6)
    [memory_id] = ids(memory)
    assert memory.keep(memory_id, START + timedelta(hours=8))
    much_later = START + 2 * LOOKBACK
    [recollection] = memory.recall("garden", much_later)
    assert recollection.text == "saw a heron"


def test_keeping_puts_a_memory_in_new_words_and_happens_once(memory):
    memory.remember(START, "garden", "saw a heron", 0.4)
    memory.remember(START, "garden", "watched the rain", 0.4)
    heron, rain = ids(memory)
    later = START + timedelta(hours=8)
    assert memory.keep(heron, later, "  A heron stood in the stream, still as a post. ")
    assert not memory.keep(heron, later, "again")
    assert not memory.keep(999, later)
    assert memory.keep(rain, later, "x" * (MAX_KEPT_CHARS + 1))
    rows = memories(memory)
    assert [row["text"] for row in rows] == [
        "A heron stood in the stream, still as a post.",
        "watched the rain",
    ]
    assert all(row["strength"] == KEEP_STRENGTH for row in rows)


def test_memories_recalled_often_are_kept(memory):
    memory.remember(START, "garden", "saw a heron", 0.6)
    memory.remember(START, "garden", "watched the rain", 0.6)
    memory.conn.execute(
        "UPDATE memories SET recalls = ? WHERE text = 'saw a heron'",
        (KEEP_AFTER_RECALLS,),
    )
    memory.conn.commit()
    assert memory.keep_well_recalled(START) == 1
    assert memory.keep_well_recalled(START) == 0
    kept = [m.text for m in memory.memories_between(START, START + HALF_LIFE, START)]
    assert kept == ["saw a heron", "watched the rain"]
    [heron, rain] = memory.memories_between(START, START + HALF_LIFE, START)
    assert (heron.kept, rain.kept) == (True, False)


def test_memories_between_covers_only_that_span_oldest_first(memory):
    for hours in (5, 1, 30):
        memory.remember(START + timedelta(hours=hours), "home", f"at {hours}", 0.5)
    found = memory.memories_between(START, START + timedelta(days=1), START)
    assert [m.text for m in found] == ["at 1", "at 5"]


def test_equally_strong_memories_are_recalled_newest_first(memory):
    for day in range(RECALL_LIMIT + 2):
        memory.remember(START + timedelta(days=day), "garden", f"day {day}", 0.5)
    for memory_id in ids(memory):
        memory.keep(memory_id, START + timedelta(days=10))
    much_later = START + 50 * KEPT_HALF_LIFE  # every one is down at its floor
    recalled = memory.recall("garden", much_later)
    assert [r.text for r in recalled] == ["day 2", "day 3", "day 4"]


# --- The fixation ceiling ---------------------------------------------------------

# Five memories with one word in common, and no pair of words.
CLOCKS = [
    "wound the clock",
    "dusted the clock",
    "fixed the clock",
    "painted the clock",
    "polished the clock",
]


def test_only_so_many_vivid_kept_memories_may_be_about_one_thing(memory):
    for text in CLOCKS:
        memory.remember(START, "workshop", text, 0.5)
    *first, last = ids(memory)
    assert all(memory.keep(memory_id, START) for memory_id in first)
    assert not memory.keep(last, START)
    assert memory.memories_between(START, START + HALF_LIFE, START)[-1].kept is False


def test_kept_memories_faded_to_their_floor_no_longer_count(memory):
    for text in CLOCKS:
        memory.remember(START, "workshop", text, 0.5)
    *first, last = ids(memory)
    for memory_id in first:
        memory.keep(memory_id, START)
    much_later = START + 3 * KEPT_HALF_LIFE  # the first four are down at their floor
    assert memory.keep(last, much_later)


def test_new_words_for_a_memory_are_what_the_ceiling_checks(memory):
    for text in CLOCKS[: MEMORY_CEILING.words]:
        memory.remember(START, "workshop", text, 0.5)
    memory.remember(START, "garden", "watched the rain", 0.5)
    *clocks, rain = ids(memory)
    for memory_id in clocks:
        memory.keep(memory_id, START)
    assert not memory.keep(rain, START, "The rain sounded like the clock ticking.")
    assert memory.keep(rain, START, "The rain sounded like applause.")


def test_names_never_count_towards_the_ceiling(memory):
    things = ["rain", "moths", "bread", "stars", "snow", "tea"]
    for thing in things:
        memory.remember(START, "home", f"the Keeper wrote about {thing}", 0.7)
    unnamed = sum(memory.keep(memory_id, START) for memory_id in ids(memory))
    assert unnamed == MEMORY_CEILING.words  # "keeper" counts as an ordinary word


def test_with_names_given_the_keeper_is_left_out_of_the_count(memory):
    kind = Memory(memory.conn, names=["Juniper", "the Keeper"])
    for thing in ["rain", "moths", "bread", "stars", "snow", "tea"]:
        kind.remember(START, "home", f"the Keeper wrote about {thing}", 0.7)
    assert all(kind.keep(memory_id, START) for memory_id in ids(kind))


def test_memories_recalled_often_are_kept_only_within_the_ceiling(memory):
    for text in CLOCKS:
        memory.remember(START, "workshop", text, 0.5)
    memory.conn.execute("UPDATE memories SET recalls = ?", (KEEP_AFTER_RECALLS,))
    memory.conn.commit()
    assert memory.keep_well_recalled(START) == MEMORY_CEILING.words
