import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.remembering.fixation import MEMORY_CEILING
from hearth.remembering.memory import (
    BIG_STRENGTH,
    FEELING_BOOST,
    FINISHED_STRENGTH,
    FIRST_FLOOR,
    FIRST_TIME_STRENGTH,
    FLOOR,
    HALF_LIFE,
    KEEP_AFTER_DAYS,
    KEEP_STRENGTH,
    KEPT_FLOOR,
    KEPT_HALF_LIFE,
    LOOKBACK,
    MAX_GIST_CHARS,
    MAX_KEPT_CHARS,
    PERSON_STRENGTH,
    RECALL_BOOST,
    RECALL_COOLDOWN,
    RECALL_LIMIT,
    REFUSED_STRENGTH,
    REPEAT_CEILING,
    REPEAT_SHARE,
    REREAD_BOOST,
    WORD_RECALL_LIMIT,
    Memory,
    detail,
    feeling,
    strength_now,
    when_text,
)
from hearth.town.world import Event

START = datetime(2026, 11, 27, 14, tzinfo=UTC)


@pytest.fixture
def memory(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Memory(conn)
    conn.close()


def memories(memory):
    return memory.conn.execute(
        """
        SELECT id, at, last_at, times, text, strength, mood, recall_days, kept_at
        FROM memories ORDER BY id
        """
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
    latest = memory.recent_feed(limit=2)
    assert [entry.text for entry in latest] == ["thing 3", "thing 4"]
    assert [entry.id for entry in latest] == [4, 5]


def test_the_feed_counts_its_lines_that_start_with_some_words_since_a_time(memory):
    memory.add_feed(START - timedelta(hours=1), "noticed", 'wanted to remember: "a"')
    memory.add_feed(START, "noticed", 'wanted to remember: "b"')
    memory.add_feed(START, "noticed", "Wanted to remember: in other words")
    memory.add_feed(START + timedelta(hours=1), "noticed", 'wanted to remember: "c"')
    memory.add_feed(START, "did", "started tidying the den")
    assert memory.feed_count("wanted to remember:", START) == 2
    assert memory.feed_count("wanted to remember:", START - timedelta(hours=2)) == 3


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


def test_being_somewhere_is_not_being_reminded(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)
    for day in range(KEEP_AFTER_DAYS + 1):
        memory.recall("garden", START + timedelta(days=day, hours=2))
    [row] = memories(memory)
    assert row["recall_days"] == 0
    assert memory.keep_well_recalled(START + timedelta(days=5)) == 0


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


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


@pytest.mark.parametrize(
    ("then", "expected"),
    [
        (local(2026, 11, 27, 9), "earlier today"),
        (local(2026, 11, 26, 21), "yesterday"),
        (local(2026, 11, 23, 12), "4 days ago"),
        (local(2026, 11, 3, 12), "24 days ago"),
        (local(2026, 11, 27, 3), "yesterday"),  # days begin at 4 am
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


def test_one_recall_brings_back_a_recent_memory_and_a_kept_one_from_long_ago(memory):
    memory.remember(START, "garden", "saw a heron", 0.6)
    [heron] = ids(memory)
    assert memory.keep(heron, START + timedelta(hours=8))
    much_later = START + 2 * LOOKBACK
    memory.remember(much_later - timedelta(hours=3), "garden", "watched the rain", 0.6)
    recalled = memory.recall("garden", much_later)
    assert [r.text for r in recalled] == ["saw a heron", "watched the rain"]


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


def test_a_note_goes_in_the_feed_and_is_remembered_in_the_same_words(memory):
    memory.note(START, "noticed", "saw a heron", "stream", 0.6)
    memory.note(START, "did", "kept a blue feather", "garden", 0.6, big=True)
    assert [(e.kind, e.text) for e in memory.recent_feed()] == [
        ("noticed", "saw a heron"),
        ("did", "kept a blue feather"),
    ]
    heron, feather = memories(memory)
    assert (heron["text"], heron["strength"]) == ("saw a heron", pytest.approx(0.6))
    assert (heron["kept_at"], feather["kept_at"] is not None) == (None, True)


@pytest.mark.parametrize("noted", [False, True])
def test_a_big_moment_that_cannot_be_kept_is_not_made_at_all(
    memory, monkeypatch, noted
):
    def locked(*_, **__):
        raise sqlite3.OperationalError("database is locked")

    # The memory is made before keeping it fails.
    monkeypatch.setattr(Memory, "keep", locked)
    with pytest.raises(sqlite3.OperationalError):
        if noted:
            memory.note(START, "did", "kept a blue feather", "garden", 0.6, big=True)
        else:
            memory.remember(START, "home", "finished the pocket watch", 0.5, big=True)
    assert memories(memory) == []
    assert memory.recent_feed() == []


def test_a_note_is_put_in_the_feed_and_remembered_or_neither(memory):
    with pytest.raises(sqlite3.IntegrityError):  # a strength no memory can have
        memory.note(START, "noticed", "saw a heron", "stream", -1.0)
    assert memory.recent_feed() == []
    assert memories(memory) == []


def test_memories_recalled_on_different_days_are_kept(memory):
    memory.remember(START, "garden", "saw a heron", 0.6)
    memory.remember(START, "garden", "watched the rain", 0.6)
    memory.conn.execute(
        "UPDATE memories SET recall_days = ? WHERE text = 'saw a heron'",
        (KEEP_AFTER_DAYS,),
    )
    memory.conn.commit()
    assert memory.keep_well_recalled(START) == 1
    assert memory.keep_well_recalled(START) == 0
    kept = [m.text for m in memory.memories_between(START, START + HALF_LIFE, START)]
    assert kept == ["saw a heron", "watched the rain"]
    [heron, rain] = memory.memories_between(START, START + HALF_LIFE, START)
    assert (heron.kept, rain.kept) == (True, False)


def test_a_memory_kept_for_being_recalled_is_kept_as_strongly_as_one_chosen(memory):
    memory.remember(START, "garden", "watched the rain", 0.5)
    memory.remember(START, "garden", "saw a heron", 0.3)  # faint, but it came back
    memory.conn.execute(
        "UPDATE memories SET recall_days = ? WHERE text = 'saw a heron'",
        (KEEP_AFTER_DAYS,),
    )
    memory.conn.commit()
    assert memory.keep_well_recalled(START) == 1
    [heron] = [row for row in memories(memory) if row["text"] == "saw a heron"]
    assert heron["strength"] == KEEP_STRENGTH  # not left under the faded line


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
    # Day 0, the garden's first, has a higher floor; of the rest, the newest come back.
    assert [r.text for r in recalled] == ["day 0", "day 3", "day 4"]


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


def test_a_kept_first_resting_at_its_floor_is_never_pushed_out(memory):
    memory.remember(START, "workshop", CLOCKS[0], 0.5)  # the workshop's first
    [first] = ids(memory)
    memory.keep(first, START)
    much_later = START + 50 * KEPT_HALF_LIFE  # down at its higher floor
    for text in CLOCKS[1 : MEMORY_CEILING.words + 1]:
        memory.remember(much_later, "workshop", text, 0.6)
    for memory_id in ids(memory)[1:]:
        assert memory.keep(memory_id, much_later)
    [row] = [row for row in memories(memory) if row["text"] == CLOCKS[0]]
    assert row["kept_at"] is not None  # still kept, its floor still protecting it


def test_new_words_for_a_memory_are_what_the_ceiling_checks(memory):
    for text in CLOCKS[: MEMORY_CEILING.words]:
        memory.remember(START, "workshop", text, 0.5)
    memory.remember(START, "garden", "watched the rain", 0.5)
    *clocks, rain = ids(memory)
    for memory_id in clocks:
        memory.keep(memory_id, START)
    assert not memory.keep(rain, START, "The rain sounded like the clock ticking.")
    assert memory.keep(rain, START, "The rain sounded like applause.")


def test_names_never_count_toward_the_ceiling(memory):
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


def test_memories_recalled_on_different_days_are_kept_only_within_the_ceiling(
    memory,
):
    for text in CLOCKS:
        memory.remember(START, "workshop", text, 0.5)
    memory.conn.execute("UPDATE memories SET recall_days = ?", (KEEP_AFTER_DAYS,))
    memory.conn.commit()
    assert memory.keep_well_recalled(START) == MEMORY_CEILING.words


def test_a_new_memory_stronger_than_the_weakest_takes_its_place(memory):
    for text in CLOCKS[: MEMORY_CEILING.words]:
        memory.remember(START, "workshop", text, 0.5)
    for memory_id in ids(memory):
        memory.keep(memory_id, START)
    week_later = START + timedelta(weeks=1)  # the kept four have faded some
    memory.remember(week_later, "workshop", "oiled the clock", 0.8)
    [*_, oiled] = ids(memory)
    assert memory.keep(oiled, week_later + timedelta(hours=1))
    rows = memories(memory)
    kept = [row["text"] for row in rows if row["kept_at"] is not None]
    assert len(kept) == MEMORY_CEILING.words
    assert "oiled the clock" in kept
    [let_go] = [row for row in rows if row["kept_at"] is None]
    assert let_go["text"] == CLOCKS[0]  # the first of the equally weak
    assert let_go["recall_days"] == 0


def test_a_memory_let_go_fades_again_from_where_it_was(memory):
    for text in CLOCKS[: MEMORY_CEILING.words]:
        memory.remember(START, "workshop", text, 0.5)
    for memory_id in ids(memory):
        memory.keep(memory_id, START)
    later = START + timedelta(weeks=1)
    before = strength_now(KEEP_STRENGTH, START, later, kept=True)
    memory.remember(later, "workshop", "oiled the clock", 0.8)
    memory.keep(ids(memory)[-1], later)
    [let_go] = [m for m in memory.strongest(later, 10) if m.text == CLOCKS[0]]
    assert let_go.strength == pytest.approx(before)
    assert memory.strongest(later + 3 * HALF_LIFE, 10)[0].strength < before / 4


# --- The same thing again ---------------------------------------------------------


def test_the_same_thing_again_strengthens_the_memory_it_has(memory):
    memory.record(finished("finished skipping stones"), place="stream")
    memory.record(
        finished("finished skipping stones", START + timedelta(hours=1)), "stream"
    )
    again = START + timedelta(hours=2)
    memory.record(finished("finished skipping stones", again), place="stream")
    first, repeated = memories(memory)
    assert first["text"] == "finished skipping stones, for the first time"
    assert (repeated["text"], repeated["times"]) == ("finished skipping stones", 2)
    assert repeated["at"] == storage.db_time(START + timedelta(hours=1))
    assert repeated["last_at"] == storage.db_time(again)
    current = strength_now(FINISHED_STRENGTH, START + timedelta(hours=1), again)
    lifted = current + (REPEAT_CEILING - current) * REPEAT_SHARE
    assert repeated["strength"] == pytest.approx(max(FINISHED_STRENGTH, lifted))


def test_habits_never_outshine_what_mattered(memory):
    at = START
    for _ in range(30):
        at += timedelta(minutes=30)
        memory.remember(at, "workshop", "sorted the jars", 0.5)
    [row] = memories(memory)
    assert row["times"] == 30
    assert FINISHED_STRENGTH < row["strength"] <= REPEAT_CEILING


def test_happening_again_never_weakens_a_memory(memory):
    memory.remember(START, "garden", "saw the comet", 0.9)
    later = START + timedelta(hours=3)
    memory.remember(later, "garden", "saw the comet", 0.5)
    [row] = memories(memory)
    assert row["strength"] == pytest.approx(strength_now(0.9, START, later))


def test_the_same_words_elsewhere_or_about_someone_else_are_their_own_memory(memory):
    memory.remember(START, "garden", "sat and listened", 0.5)
    memory.remember(START, "stream", "sat and listened", 0.5)
    memory.remember(START, "garden", "sat and listened", 0.5, person="keeper")
    assert len(memories(memory)) == 3


def test_a_day_s_memories_include_older_ones_that_happened_again(memory):
    memory.remember(START - timedelta(days=3), "home", "tidied the den", 0.5)
    memory.remember(START + timedelta(hours=2), "home", "watched the rain", 0.5)
    memory.remember(START + timedelta(hours=3), "home", "tidied the den", 0.5)
    found = memory.memories_between(START, START + timedelta(days=1), START)
    assert [(m.text, m.times) for m in found] == [
        ("watched the rain", 1),
        ("tidied the den", 2),
    ]
    assert found[1].at == START + timedelta(hours=3)


def test_rereading_a_day_brings_back_what_last_happened_then(memory):
    tuesday = local(2026, 11, 24, 15)
    memory.remember(tuesday - timedelta(days=5), "home", "tidied the den", 0.5)
    memory.remember(tuesday, "home", "tidied the den", 0.5)
    assert memory.strengthen_day(tuesday.date(), local(2026, 11, 27, 20)) == 1


# --- How it felt and who it was about ---------------------------------------------


@pytest.mark.parametrize(
    ("mood", "boost", "felt"),
    [
        (0.8, FEELING_BOOST, "cheerful"),
        (0.5, 0.0, None),
        (0.2, FEELING_BOOST, "grumpy"),
    ],
)
def test_a_memory_keeps_how_it_felt_and_strong_feelings_stand_out(
    memory, mood, boost, felt
):
    moody = Memory(memory.conn, mood=lambda: mood)
    moody.remember(START, "stream", "skipped a stone six times", 0.5)
    [row] = memories(memory)
    assert row["mood"] == mood
    assert row["strength"] == pytest.approx(0.5 + boost)
    assert feeling(mood) == felt


def test_a_recollection_says_how_often_and_how_it_felt(memory):
    moody = Memory(memory.conn, mood=lambda: 0.75)
    morning = local(2026, 11, 27, 9)
    for hours in (0, 1, 2):
        moody.remember(
            morning + timedelta(hours=hours), "stream", "skipped stones", 0.5
        )
    [recollection] = moody.recall("stream", morning + timedelta(hours=5))
    assert (recollection.times, recollection.mood) == (3, 0.75)
    assert recollection.describe(morning + timedelta(hours=5)) == (
        "earlier today: skipped stones (3 times and you were cheerful)"
    )


@pytest.mark.parametrize(
    ("count", "mood", "words"),
    [
        (1, None, ""),
        (1, 0.5, ""),
        (4, None, " (4 times)"),
        (1, 0.1, " (you were grumpy)"),
        (2, 0.9, " (2 times and you were cheerful)"),
    ],
)
def test_what_a_memory_adds_to_its_words(count, mood, words):
    assert detail(count, mood) == words


def test_memories_about_someone_start_strong_and_are_kept_strong(memory):
    memory.remember(START, "home", "the Keeper wrote about moths", 0.7, person="keeper")
    [row] = memories(memory)
    assert row["strength"] == PERSON_STRENGTH
    later = START + timedelta(days=2)
    assert memory.keep(row["id"], later)
    [kept] = memories(memory)
    assert kept["strength"] == PERSON_STRENGTH


# --- Recalled on different days ---------------------------------------------------


HERON = "the Keeper asked about the heron"


def test_a_reminder_counts_once_a_day(memory):
    memory.remember(local(2026, 11, 26, 20), "garden", HERON, 0.8, person="keeper")
    memory.recall_about("keeper", local(2026, 11, 27, 5))
    memory.recall_about("keeper", local(2026, 11, 27, 18))
    assert memories(memory)[0]["recall_days"] == 1
    memory.recall_about("keeper", local(2026, 11, 28, 9))
    assert memories(memory)[0]["recall_days"] == 2


def test_a_day_begins_at_4_am_for_reminders_too(memory):
    memory.remember(local(2026, 11, 26, 9), "garden", HERON, 0.8, person="keeper")
    memory.recall_about("keeper", local(2026, 11, 26, 14))
    memory.recall_about("keeper", local(2026, 11, 27, 3))  # still the 26th's day
    assert memories(memory)[0]["recall_days"] == 1


def test_a_place_recall_earlier_the_same_day_does_not_hide_a_reminder(memory):
    memory.remember(local(2026, 11, 26, 9), "garden", HERON, 0.8, person="keeper")
    memory.recall("garden", local(2026, 11, 26, 11))
    memory.recall_about("keeper", local(2026, 11, 26, 23, 30))
    assert memories(memory)[0]["recall_days"] == 1


def test_being_reminded_on_two_days_keeps_a_memory(memory):
    memory.remember(local(2026, 11, 26, 9), "garden", HERON, 0.8, person="keeper")
    memory.recall_about("keeper", local(2026, 11, 26, 14))
    assert memory.keep_well_recalled(local(2026, 11, 26, 23)) == 0
    memory.recall_about("keeper", local(2026, 11, 27, 14))
    assert memory.keep_well_recalled(local(2026, 11, 27, 23)) == 1
    assert memories(memory)[0]["kept_at"] is not None


# --- Recall by words --------------------------------------------------------------

RAINY = [
    "heard rain on the roof",
    "watched rain on the window",
    "smelled rain in the garden",
    "rain dripped from the oak",
    "found a blue feather by the stream",
    "a heron stood in the stream",
]


def remember_all(memory, texts, at, place="home", strength=0.6):
    for text in texts:
        memory.remember(at, place, text, strength)


def test_a_memory_sharing_distinguishing_words_comes_back_from_anywhere(memory):
    remember_all(memory, RAINY, START - timedelta(days=10))
    cue = "rain on the garden path, and a blue feather on the bench"
    recalled = memory.recall("workshop", START, cue)
    assert [r.text for r in recalled] == ["found a blue feather by the stream"]
    assert memories(memory)[4]["recall_days"] == 1


def test_a_word_in_many_memories_reminds_it_of_nothing(memory):
    remember_all(memory, RAINY, START - timedelta(days=2))
    assert memory.recall("workshop", START, "rain on the roof and the window") == []


def test_recall_by_words_skips_today(memory):
    remember_all(memory, RAINY, START - timedelta(hours=3))
    cue = "a blue feather on the bench"
    assert memory.recall("workshop", START, cue) == []


QUIET = [
    f"watched the {thing}"
    for thing in ("moon", "stars", "snow", "fog", "owls", "bees", "clouds", "frost")
]


def test_recall_by_words_brings_back_only_a_few(memory):
    feathers = [
        f"found a blue feather by the {place}" for place in ("oak", "door", "gate")
    ]
    remember_all(memory, RAINY[:4] + QUIET + feathers, START - timedelta(days=2))
    recalled = memory.recall("workshop", START, "a blue feather")
    assert len(recalled) == WORD_RECALL_LIMIT


def test_recall_by_words_adds_to_recall_by_place_without_repeating(memory):
    others = [text for text in RAINY if "feather" not in text]
    remember_all(memory, others, START - timedelta(days=2), place="stream")
    remember_all(memory, [RAINY[4]], START - timedelta(days=2), "stream", 0.25)
    recalled = memory.recall("stream", START, "a blue feather on the bench")
    texts = [r.text for r in recalled]
    assert len(texts) == len(set(texts)) == RECALL_LIMIT + 1
    assert "found a blue feather by the stream" in texts


def test_names_are_not_words_to_recall_by(memory):
    kind = Memory(memory.conn, names=["Juniper", "the Keeper"])
    remember_all(kind, [*RAINY, "the Keeper wrote back"], START - timedelta(days=2))
    assert kind.recall("workshop", START, "Juniper wrote to the Keeper") == []


# --- How memories age ---------------------------------------------------------------


def first_of(memory):
    return [
        (row["text"], row["first_of"])
        for row in memory.conn.execute(
            "SELECT text, first_of FROM memories ORDER BY id"
        )
    ]


def test_the_first_memory_of_a_person_or_a_place_is_marked(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.5)
    memory.remember(START, "garden", "watered the herbs", 0.5)
    memory.remember(START, "home", "the Keeper wrote", 0.5, person="keeper")
    memory.remember(START, "home", "the Keeper wrote again", 0.5, person="keeper")
    memory.remember(START, "home", "tidied the den", 0.5)
    assert first_of(memory) == [
        ("saw a hedgehog", "place"),
        ("watered the herbs", None),
        ("the Keeper wrote", "person"),
        ("the Keeper wrote again", None),
        ("tidied the den", None),
    ]


def test_a_kept_first_fades_no_lower_than_its_higher_floor(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)  # the garden's first
    memory.remember(START, "garden", "saw a heron", 0.6)
    first, other = ids(memory)
    memory.keep(first, START)
    memory.keep(other, START)
    much_later = START + 50 * KEPT_HALF_LIFE
    strengths = {m.text: m.strength for m in memory.strongest(much_later, 5, kept=True)}
    assert strengths == {"saw a hedgehog": FIRST_FLOOR, "saw a heron": KEPT_FLOOR}


def test_a_big_moment_is_kept_at_once_and_strongly(memory):
    memory.remember(START, "home", "a note came", 0.5)
    memory.remember(START, "home", "finished the pocket watch", 0.5, big=True)
    rows = memories(memory)
    assert rows[0]["kept_at"] is None
    assert rows[1]["kept_at"] is not None
    assert rows[1]["strength"] >= BIG_STRENGTH


def test_faded_kept_memories_wait_to_be_half_remembered(memory):
    memory.remember(START, "garden", "saw a hedgehog", 0.6)  # first: never fades so
    memory.remember(START, "garden", "saw a heron by the wall", 0.6)
    memory.remember(START, "garden", "watched the rain", 0.6)
    for memory_id in ids(memory):
        memory.keep(memory_id, START)
    soon = START + timedelta(days=2)
    assert memory.faded(soon) == []
    much_later = START + 50 * KEPT_HALF_LIFE
    assert [m.text for m in memory.faded(much_later)] == [
        "saw a heron by the wall",
        "watched the rain",
    ]
    heron = memory.faded(much_later)[0]
    assert not memory.half_remember(heron.id, "x" * (MAX_GIST_CHARS + 1))
    assert memory.half_remember(heron.id, "  a heron, once, by the wall  ")
    assert not memory.half_remember(heron.id, "again")
    assert [m.text for m in memory.faded(much_later)] == ["watched the rain"]


def test_a_faded_memory_comes_back_half_remembered(memory):
    memory.remember(local(2026, 10, 1, 12), "stream", "skipped a stone six times", 0.6)
    memory.remember(local(2026, 10, 1, 13), "stream", "saw a heron by the reeds", 0.6)
    first, heron = ids(memory)
    memory.keep(first, local(2026, 10, 1, 20))
    memory.keep(heron, local(2026, 10, 1, 20))
    memory.half_remember(heron, "a heron, once, by the water")
    now = local(2026, 11, 27, 12)
    recalled = {r.text: r for r in memory.recall("stream", now)}
    assert recalled["saw a heron by the reeds"].describe(now) == (
        "57 days ago, as far as you can remember: a heron, once, by the water"
    )
    assert recalled["skipped a stone six times"].describe(now) == (
        "57 days ago: skipped a stone six times"
    )


# --- Forgetting what came from a letter -------------------------------------------


def test_what_came_from_a_letter_is_forgotten_with_it(memory):
    letters = Letters(memory.conn)
    mossy = letters.leave("mossy", START, "Hi!").id
    keeper = letters.leave(KEEPER, START, "Good morning.").id
    memory.add_feed(START, "noticed", 'read a note from Mossy: "Hi!"', letter=mossy)
    memory.remember(
        START, "home", 'Mossy wrote: "Hi!"', 0.6, person="mossy", letter=mossy
    )
    memory.note(START, "noticed", "reread a note from Mossy", "home", 0.4, letter=mossy)
    memory.remember(START, "home", "watered the herbs", 0.5)
    memory.add_feed(START, "did", "watered the herbs")
    kept = memory.remember(START, "home", "a note from the Keeper", 0.6, letter=keeper)
    memory.conn.execute(
        "INSERT INTO threads (kind, text, evidence, opened_at, moved_at) "
        "VALUES ('question', 'who is Mossy?', 'Hi!', ?, ?)",
        (storage.db_time(START), storage.db_time(START)),
    )
    [(from_mossy,)] = memory.conn.execute(
        "SELECT id FROM memories WHERE text LIKE 'Mossy wrote%'"
    ).fetchall()
    memory.conn.execute(
        "INSERT INTO thread_memories (thread, memory) VALUES (1, ?)", (from_mossy,)
    )
    assert memory.forget_letters([mossy]) == 2
    assert [m["text"] for m in memories(memory)] == [
        "watered the herbs",
        "a note from the Keeper",
    ]
    assert [entry.text for entry in memory.recent_feed()] == ["watered the herbs"]
    assert memory.conn.execute("SELECT * FROM thread_memories").fetchall() == []
    assert memory.forget_letters([]) == 0
    assert [m["id"] for m in memories(memory)][-1] == kept


def test_the_same_words_from_two_letters_are_two_memories(memory):
    letters = Letters(memory.conn)
    one, other = (letters.leave("mossy", START, "Hi!").id for _ in range(2))
    first = memory.remember(START, "home", 'Mossy wrote: "Hi!"', 0.6, letter=one)
    second = memory.remember(START, "home", 'Mossy wrote: "Hi!"', 0.6, letter=other)
    assert first != second
    memory.forget_letters([one])
    assert [m["id"] for m in memories(memory)] == [second]


def test_every_memory_about_a_person_can_be_forgotten(memory):
    memory.remember(START, "home", "Mossy likes herons", 0.6, person="mossy")
    memory.remember(START, "home", "the Keeper likes moss", 0.6, person="keeper")
    memory.remember(START, "home", "watered the herbs", 0.5)
    assert memory.forget_person("mossy") == 1
    assert [m["text"] for m in memories(memory)] == [
        "the Keeper likes moss",
        "watered the herbs",
    ]
