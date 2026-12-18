import sqlite3
from datetime import datetime, timedelta

import pytest

from hearth.remembering.lookups import (
    BREATHER,
    EARLIER_FINDS,
    LOOK_AGAIN_AFTER,
    MAX_PER_DAY,
    Lookups,
    Source,
    Topic,
    sites,
    what_to_look_up,
    what_was_looked_up,
)
from hearth.resident.interests import Interests
from hearth.resident.threads import ProposedThread, Threads
from hearth.town.clock import reflection_day

AT = datetime(2026, 11, 27, 10).astimezone()
MOSS = "why does moss grow thickest on the shady side?"
HERONS = "where do the herons go in winter?"
QUESTIONS = {
    MOSS: ("green moss on the north side", "I saw green moss on the north side."),
    HERONS: ("a heron flew off south", "a heron flew off south over the stream"),
}


NAMES = ["Juniper", "the Keeper"]


@pytest.fixture
def lookups(conn):
    return Lookups(conn)


@pytest.fixture
def threads(conn):
    return Threads(conn, names=NAMES)


@pytest.fixture
def interests(conn):
    return Interests(conn, names=NAMES)


def wonder(threads, question, at=AT - timedelta(days=1)):
    evidence, day_text = QUESTIONS[question]
    proposed = ProposedThread(question, evidence, kind="question")
    [thread] = threads.revise([proposed], [day_text], at).opened
    return thread


def found(lookups, topic, at, text="Moss keeps damp in the shade."):
    lookups.record(at, topic, "found", text)


# --- What to look up next ---------------------------------------------------------


def test_with_nothing_to_wonder_about_there_is_nothing_to_look_up(
    lookups, threads, interests
):
    assert lookups.next_topic(AT, threads, interests) is None


def test_the_question_held_longest_comes_before_newer_ones_and_interests(
    lookups, threads, interests
):
    interests.seed(["moths"], AT - timedelta(days=5))
    wonder(threads, HERONS, AT - timedelta(days=1))
    wonder(threads, MOSS, AT - timedelta(days=3))
    topic = lookups.next_topic(AT, threads, interests)
    assert (topic.kind, topic.text) == ("question", MOSS)
    assert topic.thread_id == int(topic.key)


def test_a_question_looked_up_waits_a_while_before_it_is_looked_up_again(
    lookups, threads, interests
):
    wonder(threads, MOSS)
    interests.seed(["moths"], AT - timedelta(days=5))
    found(lookups, lookups.next_topic(AT, threads, interests), AT)
    assert (
        lookups.next_topic(AT + timedelta(hours=3), threads, interests).text == "moths"
    )
    assert lookups.next_topic(AT + LOOK_AGAIN_AFTER, threads, interests).text == MOSS


def test_a_question_it_thought_better_of_waits_the_same(lookups, threads, interests):
    wonder(threads, MOSS)
    interests.seed(["moths"], AT - timedelta(days=5))
    lookups.record(AT, lookups.next_topic(AT, threads, interests), "declined")
    assert (
        lookups.next_topic(AT + timedelta(hours=3), threads, interests).text == "moths"
    )
    assert lookups.next_topic(AT + LOOK_AGAIN_AFTER, threads, interests).text == MOSS


def test_an_interest_never_looked_up_comes_first_then_the_one_looked_up_longest_ago(
    lookups, threads, interests
):
    interests.seed(["moths", "old clocks"], AT - timedelta(days=10))
    moths = lookups.next_topic(AT, threads, interests)
    assert moths.text == "moths"
    found(lookups, moths, AT - timedelta(days=5))
    clocks = lookups.next_topic(AT, threads, interests)
    assert clocks.text == "old clocks"
    found(lookups, clocks, AT - timedelta(days=4))
    assert lookups.next_topic(AT, threads, interests).text == "moths"
    assert moths.thread_id is None


# --- How often --------------------------------------------------------------------


def test_it_sits_at_the_terminal_a_few_times_a_town_day_with_a_breather_between(
    lookups,
):
    topic = Topic("interest", "1", "moths")
    start = datetime(2026, 11, 27, 5).astimezone()
    for sitting in range(MAX_PER_DAY):
        at = start + sitting * BREATHER
        assert lookups.due(at)
        lookups.record(at, topic, "hummed")  # even when it would not wake
        assert not lookups.due(at + BREATHER - timedelta(minutes=1))
    assert not lookups.due(start + MAX_PER_DAY * BREATHER)
    assert lookups.due(datetime(2026, 11, 28, 5).astimezone())


# --- What it found ----------------------------------------------------------------


def test_what_it_found_before_is_the_latest_few_oldest_first(lookups):
    topic = Topic("interest", "1", "moths")
    other = Topic("interest", "2", "old clocks")
    for day in range(EARLIER_FINDS + 1):
        found(lookups, topic, AT + timedelta(days=day), f"find {day}")
    lookups.record(AT + timedelta(days=9), topic, "hummed")
    lookups.record(AT + timedelta(days=10), topic, "declined")
    found(lookups, other, AT, "clocks")
    expected = [f"find {day}" for day in range(1, EARLIER_FINDS + 1)]
    assert lookups.found_before(topic) == expected


def test_a_day_s_sittings_are_read_back_with_where_it_read_them(lookups):
    topic = Topic("question", "7", MOSS)
    source = Source("Moss - Wikipedia", "https://en.wikipedia.org/wiki/Moss")
    lookups.record(
        AT, topic, "found", "Moss keeps damp.", [source], searches=2, pages=1
    )
    lookups.record(AT + timedelta(hours=3), topic, "hummed")
    [first, second] = lookups.on(reflection_day(AT))
    assert (first.at, first.kind, first.key, first.topic) == (
        AT,
        topic.kind,
        topic.key,
        topic.text,
    )
    assert (first.outcome, first.text, first.sources, first.searches, first.pages) == (
        "found",
        "Moss keeps damp.",
        (source,),
        2,
        1,
    )
    assert (second.outcome, second.text, second.sources, second.searches) == (
        "hummed",
        None,
        (),
        0,
    )


def test_the_latest_sittings_are_read_back_newest_first(lookups):
    topic = Topic("question", "7", MOSS)
    for hours, outcome in [(0, "hummed"), (3, "declined"), (6, "hummed")]:
        lookups.record(AT + timedelta(hours=hours), topic, outcome)
    latest = lookups.recent(2)
    assert [(lookup.at, lookup.outcome) for lookup in latest] == [
        (AT + timedelta(hours=6), "hummed"),
        (AT + timedelta(hours=3), "declined"),
    ]
    assert len(lookups.recent(10)) == 3


def test_only_what_it_found_has_a_text(lookups):
    topic = Topic("interest", "1", "moths")
    with pytest.raises(sqlite3.IntegrityError):
        lookups.record(AT, topic, "declined", "something after all")
    with pytest.raises(sqlite3.IntegrityError):
        lookups.record(AT, topic, "found")


# --- In words ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("topic", "to_do", "done"),
    [
        (
            Topic("question", "7", MOSS),
            f'look up "{MOSS}"',
            f'looked up "{MOSS}"',
        ),
        (Topic("interest", "1", "moths"), "look up moths", "looked up moths"),
    ],
)
def test_a_topic_in_words(topic, to_do, done):
    assert what_to_look_up(topic) == to_do
    assert what_was_looked_up(topic) == done


def test_the_sites_it_read_on_are_named_each_once_without_www():
    sources = [
        Source("A", "https://www.example.com/a"),
        Source("B", "https://example.com/b"),
        Source("C", "https://en.wikipedia.org/wiki/Moss"),
        Source("D", "https://third.example.org/"),
    ]
    assert sites(sources) == ["example.com", "en.wikipedia.org"]
