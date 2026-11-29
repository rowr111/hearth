import sqlite3
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from hearth import storage
from hearth.mail.letters import KEEPER, Letters
from hearth.remembering.lookups import (
    BREATHER,
    EARLIER_FINDS,
    LOOK_AGAIN_AFTER,
    MAX_PER_DAY,
    Lookups,
    Source,
    Topic,
    links_in,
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


@pytest.fixture
def town(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    names = ["Juniper", "the Keeper"]
    yield SimpleNamespace(
        lookups=Lookups(conn),
        letters=Letters(conn),
        threads=Threads(conn, names=names),
        interests=Interests(conn, names=names),
    )
    conn.close()


def next_topic(town, at=AT):
    return town.lookups.next_topic(at, town.letters, town.threads, town.interests)


def note(town, text, read=True):
    at = AT - timedelta(hours=1)
    town.letters.leave(KEEPER, at, text)
    if read:
        town.letters.mark_read(town.letters.unread(), at)


def wonder(town, question, at=AT - timedelta(days=1)):
    evidence, day_text = QUESTIONS[question]
    proposed = ProposedThread(question, evidence, kind="question")
    [thread] = town.threads.revise([proposed], [day_text], at).opened
    return thread


def found(town, topic, at, text="Moss keeps damp in the shade."):
    town.lookups.record(at, topic, "found", text)


# --- Links in notes ---------------------------------------------------------------


def test_links_in_a_note_are_found_each_once_without_the_end_of_a_sentence():
    text = (
        "Look at https://example.com/moss. And this (http://example.org/a?b=1), "
        "or https://example.com/moss again!"
    )
    assert links_in(text) == ["https://example.com/moss", "http://example.org/a?b=1"]


def test_overlong_links_and_other_kinds_of_address_are_left_alone():
    long = "https://example.com/" + "a" * 250
    assert links_in(f"{long} ftp://example.com/file mailto:juniper@example.com") == []


# --- What to look up next ---------------------------------------------------------


def test_with_nothing_to_wonder_about_there_is_nothing_to_look_up(town):
    assert next_topic(town) is None


def test_a_link_from_a_note_it_has_read_comes_first(town):
    wonder(town, MOSS)
    town.interests.seed(["moths"], AT - timedelta(days=2))
    note(town, "This made me think of you: https://example.com/moths")
    topic = next_topic(town)
    assert (topic.kind, topic.text) == ("link", "https://example.com/moths")
    assert topic.note == "This made me think of you: https://example.com/moths"


def test_a_link_in_a_note_not_yet_read_waits_for_it(town):
    wonder(town, MOSS)
    note(town, "https://example.com/moths", read=False)
    assert next_topic(town).kind == "question"


def test_a_link_is_opened_once_but_tried_again_if_the_terminal_would_not_wake(town):
    note(town, "https://example.com/moths")
    link = next_topic(town)
    town.lookups.record(AT, link, "hummed")
    assert next_topic(town) == link
    found(town, link, AT)
    assert next_topic(town, AT + LOOK_AGAIN_AFTER * 10) is None


def test_the_question_held_longest_comes_before_newer_ones_and_interests(town):
    town.interests.seed(["moths"], AT - timedelta(days=5))
    wonder(town, HERONS, AT - timedelta(days=1))
    wonder(town, MOSS, AT - timedelta(days=3))
    topic = next_topic(town)
    assert (topic.kind, topic.text) == ("question", MOSS)
    assert topic.thread_id == int(topic.key)


def test_a_question_looked_up_waits_a_while_before_it_is_looked_up_again(town):
    wonder(town, MOSS)
    town.interests.seed(["moths"], AT - timedelta(days=5))
    found(town, next_topic(town), AT)
    assert next_topic(town, AT + timedelta(hours=3)).text == "moths"
    assert next_topic(town, AT + LOOK_AGAIN_AFTER).text == MOSS


def test_a_question_it_thought_better_of_waits_the_same(town):
    wonder(town, MOSS)
    town.interests.seed(["moths"], AT - timedelta(days=5))
    town.lookups.record(AT, next_topic(town), "declined")
    assert next_topic(town, AT + timedelta(hours=3)).text == "moths"
    assert next_topic(town, AT + LOOK_AGAIN_AFTER).text == MOSS


def test_an_interest_never_looked_up_comes_first_then_the_one_looked_up_longest_ago(
    town,
):
    town.interests.seed(["moths", "old clocks"], AT - timedelta(days=10))
    moths = next_topic(town)
    assert moths.text == "moths"
    found(town, moths, AT - timedelta(days=5))
    clocks = next_topic(town)
    assert clocks.text == "old clocks"
    found(town, clocks, AT - timedelta(days=4))
    assert next_topic(town).text == "moths"
    assert moths.thread_id is None


# --- How often --------------------------------------------------------------------


def test_it_sits_at_the_terminal_a_few_times_a_town_day_with_a_breather_between(
    town,
):
    topic = Topic("interest", "1", "moths")
    start = datetime(2026, 11, 27, 5).astimezone()
    for sitting in range(MAX_PER_DAY):
        at = start + sitting * BREATHER
        assert town.lookups.due(at)
        town.lookups.record(at, topic, "hummed")  # even when it would not wake
        assert not town.lookups.due(at + BREATHER - timedelta(minutes=1))
    assert not town.lookups.due(start + MAX_PER_DAY * BREATHER)
    assert town.lookups.due(datetime(2026, 11, 28, 5).astimezone())


# --- What it found ----------------------------------------------------------------


def test_what_it_found_before_is_the_latest_few_oldest_first(town):
    topic = Topic("interest", "1", "moths")
    other = Topic("interest", "2", "old clocks")
    for day in range(EARLIER_FINDS + 1):
        found(town, topic, AT + timedelta(days=day), f"find {day}")
    town.lookups.record(AT + timedelta(days=9), topic, "hummed")
    town.lookups.record(AT + timedelta(days=10), topic, "declined")
    found(town, other, AT, "clocks")
    expected = [f"find {day}" for day in range(1, EARLIER_FINDS + 1)]
    assert town.lookups.found_before(topic) == expected


def test_a_day_s_sittings_are_read_back_with_where_it_read_them(town):
    topic = Topic("question", "7", MOSS)
    source = Source("Moss - Wikipedia", "https://en.wikipedia.org/wiki/Moss")
    town.lookups.record(
        AT, topic, "found", "Moss keeps damp.", [source], searches=2, pages=1
    )
    town.lookups.record(AT + timedelta(hours=3), topic, "hummed")
    [first, second] = town.lookups.on(reflection_day(AT))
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


def test_the_latest_sittings_are_read_back_newest_first(town):
    topic = Topic("question", "7", MOSS)
    for hours, outcome in [(0, "hummed"), (3, "declined"), (6, "hummed")]:
        town.lookups.record(AT + timedelta(hours=hours), topic, outcome)
    latest = town.lookups.recent(2)
    assert [(lookup.at, lookup.outcome) for lookup in latest] == [
        (AT + timedelta(hours=6), "hummed"),
        (AT + timedelta(hours=3), "declined"),
    ]
    assert len(town.lookups.recent(10)) == 3


def test_only_what_it_found_has_a_text(town):
    topic = Topic("interest", "1", "moths")
    with pytest.raises(sqlite3.IntegrityError):
        town.lookups.record(AT, topic, "declined", "something after all")
    with pytest.raises(sqlite3.IntegrityError):
        town.lookups.record(AT, topic, "found")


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
        (
            Topic("link", "https://example.com", "https://example.com"),
            "open the link the Keeper left you",
            "opened the link the Keeper left",
        ),
    ],
)
def test_a_topic_in_words(topic, to_do, done):
    assert what_to_look_up(topic, "the Keeper") == to_do
    assert what_was_looked_up(topic, "the Keeper") == done


def test_the_sites_it_read_on_are_named_each_once_without_www():
    sources = [
        Source("A", "https://www.example.com/a"),
        Source("B", "https://example.com/b"),
        Source("C", "https://en.wikipedia.org/wiki/Moss"),
        Source("D", "https://third.example.org/"),
    ]
    assert sites(sources) == ["example.com", "en.wikipedia.org"]
