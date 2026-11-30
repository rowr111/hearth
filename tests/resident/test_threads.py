from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.remembering.memory import Memory
from hearth.resident.threads import (
    DRIFTS_AFTER,
    MAX_OPEN,
    MAX_THREAD_CHARS,
    ProposedThread,
    ThreadChanges,
    Threads,
    describe,
)

NIGHT = datetime(2026, 11, 27, 23).astimezone()
TOMORROW = NIGHT + timedelta(days=1)
DAY = [
    "I took the cracked pocket watch apart and laid every piece out in a row.",
    "read a note from the Keeper, for the first time",
    "I wonder who dropped the rusty key by the stream.",
]
PEOPLE = {"keeper": "the Keeper"}


@pytest.fixture
def threads(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Threads(conn, names=["Juniper", "the Keeper"])
    conn.close()


def new(text, evidence="laid every piece out", **kind):
    return ProposedThread(text, evidence, **kind)


# --- Opening ----------------------------------------------------------------------


def test_a_thread_its_day_bears_out_is_opened(threads):
    changes = threads.revise([new("mending the pocket watch")], DAY, NIGHT)
    [thread] = changes.opened
    assert threads.open_threads() == [thread]
    assert (thread.kind, thread.text, thread.nights) == (
        "project",
        "mending the pocket watch",
        1,
    )


def test_a_thread_without_evidence_from_its_day_is_not_opened(threads):
    changes = threads.revise([new("building a boat", "sailed away")], DAY, NIGHT)
    assert changes.opened == ()
    assert threads.open_threads() == []


@pytest.mark.parametrize("text", ["", "   ", "x" * (MAX_THREAD_CHARS + 1)])
def test_empty_and_overlong_threads_are_not_opened(threads, text):
    assert threads.revise([new(text)], DAY, NIGHT).opened == ()


DIFFERENT = [
    "mending the pocket watch",
    "who dropped the rusty key",
    "learning the names of stars",
    "a song for the herbs",
    "drying flowers in a book",
    "counting stepping stones",
]


def test_no_more_open_threads_than_the_cap(threads):
    changes = threads.revise([new(text) for text in DIFFERENT], DAY, NIGHT)
    assert len(changes.opened) == MAX_OPEN
    assert len(threads.open_threads()) == MAX_OPEN


def test_closing_one_makes_room_the_same_night(threads):
    threads.revise([new(text) for text in DIFFERENT[:MAX_OPEN]], DAY, NIGHT)
    oldest = threads.open_threads()[0]
    changes = threads.revise(
        [new(DIFFERENT[-1]), ProposedThread("", "", "given up", oldest.id)],
        DAY,
        TOMORROW,
    )
    assert [t.text for t in changes.given_up] == [oldest.text]
    assert [t.text for t in changes.opened] == [DIFFERENT[-1]]


def test_two_open_threads_cannot_be_about_much_the_same_thing(threads):
    lines = [new("mending the pocket watch"), new("fixing the pocket watch")]
    assert [t.text for t in threads.revise(lines, DAY, NIGHT).opened] == [
        "mending the pocket watch"
    ]


def test_promises_keep_who_they_are_to(threads):
    threads.revise(
        [
            new("write to the Keeper about the watch", kind="promise", person="keeper"),
            new("tidy the workshop", kind="promise"),
            new("why stars twinkle", kind="question", person="keeper"),
        ],
        DAY,
        NIGHT,
    )
    [to_keeper] = threads.promises_to("keeper")
    assert to_keeper.text == "write to the Keeper about the watch"
    by_text = {t.text: t for t in threads.open_threads()}
    assert by_text["tidy the workshop"].person is None
    assert by_text["why stars twinkle"].person is None  # only promises are to someone


# --- Moving on and closing --------------------------------------------------------


def opened(threads, text="mending the pocket watch", **kind):
    threads.revise([new(text, **kind)], DAY, NIGHT)
    [thread] = threads.open_threads()
    return thread


def test_moving_a_thread_on_needs_evidence_and_can_reword_it(threads):
    thread = opened(threads)
    on = ProposedThread(
        "mending the pocket watch: the glass is out", "in a row", "open", thread.id
    )
    threads.revise([on, on], DAY, TOMORROW)
    [after] = threads.open_threads()
    assert after.text == "mending the pocket watch: the glass is out"
    assert (after.nights, after.moved_at) == (2, TOMORROW)  # given twice, moved once

    stale = ProposedThread("something else entirely", "sailed away", "open", thread.id)
    threads.revise([stale], DAY, TOMORROW + timedelta(days=1))
    [still] = threads.open_threads()
    assert still.text == after.text


def test_finishing_needs_evidence_and_giving_up_does_not(threads):
    watch = opened(threads)
    unproven = ProposedThread(watch.text, "sailed away", "done", watch.id)
    assert threads.revise([unproven], DAY, TOMORROW).done == ()
    proven = ProposedThread(watch.text, "laid every piece out", "done", watch.id)
    [done] = threads.revise([proven], DAY, TOMORROW).done
    assert done.text == watch.text
    assert threads.open_threads() == []

    key = opened(threads, "who dropped the rusty key", kind="question")
    [gave_up] = threads.revise(
        [ProposedThread("", "", "given up", key.id)], [], TOMORROW
    ).given_up
    assert gave_up.text == "who dropped the rusty key"
    assert threads.open_threads() == []


def test_a_new_thread_cannot_be_born_done(threads):
    changes = threads.revise([new("mending the watch", outcome="done")], DAY, NIGHT)
    assert changes == ThreadChanges()
    assert threads.open_threads() == []


def test_a_thread_left_untouched_drifts_closed_but_stays_on_record(threads):
    opened(threads)
    assert threads.drift(NIGHT + DRIFTS_AFTER) == []
    [drifted] = threads.drift(NIGHT + DRIFTS_AFTER + timedelta(hours=1))
    assert drifted.text == "mending the pocket watch"
    assert threads.open_threads() == []
    [row] = threads.conn.execute("SELECT outcome FROM threads")
    assert row["outcome"] == "drifted"


# --- Describing -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "words"),
    [
        ({"kind": "project"}, "mending the watch (a project)"),
        (
            {"kind": "project", "craft": "tinkering"},
            "mending the watch (a tinkering project)",
        ),
        ({"kind": "question"}, "mending the watch (a question)"),
        ({"kind": "promise"}, "mending the watch (a promise to yourself)"),
        (
            {"kind": "promise", "person": "keeper"},
            "mending the watch (a promise to the Keeper)",
        ),
    ],
)
def test_a_thread_is_described_by_its_kind(threads, kind, words):
    thread = opened(threads, "mending the watch", **kind)
    assert describe(thread, PEOPLE) == words


def test_threads_of_different_kinds_may_share_an_idea_but_only_two_of_them(threads):
    # What a real reflection gave: a project, then a promise and a question about the
    # same pocket watch.
    day = [
        (
            "I finally got the back off the pocket watch. I told them I would write "
            "again once it ticks. I keep wondering who it belonged to."
        )
    ]
    threads.revise(
        [ProposedThread("mending the cracked pocket watch", "got the back off")],
        day,
        NIGHT,
    )
    changes = threads.revise(
        [
            ProposedThread(
                "Write to the Keeper again once the pocket watch ticks.",
                "I told them I would write again",
                kind="promise",
                person="keeper",
            ),
            ProposedThread(
                "Who did the pocket watch belong to?",
                "I keep wondering who it belonged to",
                kind="question",
            ),
        ],
        day,
        TOMORROW,
    )
    assert [t.kind for t in changes.opened] == ["promise"]
    assert len(threads.open_threads()) == 2


def test_memories_can_be_linked_to_a_thread(threads):
    [thread] = threads.revise(
        [ProposedThread("mending the pocket watch", "the pocket watch apart")],
        ["took the pocket watch apart"],
        NIGHT,
    ).opened
    memory = Memory(threads.conn)
    for text in ("took the watch apart", "found a gear", "oiled the spring"):
        memory.remember(NIGHT, "workshop", text, 0.5)
    first, _, third = [
        row[0] for row in threads.conn.execute("SELECT id FROM memories")
    ]
    threads.link(thread.id, [third, first, third])
    assert threads.memories_of(thread.id) == [third, first]
    assert threads.memories_of(thread.id + 1) == []


def test_a_thread_moved_on_is_reported_with_its_evidence(threads):
    [thread] = threads.revise(
        [ProposedThread("mending the pocket watch", "the pocket watch apart")],
        ["took the pocket watch apart"],
        NIGHT,
    ).opened
    later = NIGHT + timedelta(days=1)
    changes = threads.revise(
        [ProposedThread(thread.text, "fitted the mainspring", "open", thread.id)],
        ["fitted the mainspring at last"],
        later,
    )
    [moved] = changes.moved
    assert (moved.id, moved.evidence) == (thread.id, "fitted the mainspring")


def test_a_thread_proposal_without_evidence_does_not_block_a_later_good_one(threads):
    thread = opened(threads)
    unproven = new("mending the pocket watch", "nothing like this happened")
    unproven = replace(unproven, thread_id=thread.id)
    proven = replace(
        new("mending the pocket watch"), thread_id=thread.id, outcome="done"
    )
    changes = threads.revise([unproven, proven], DAY, TOMORROW)
    assert [t.id for t in changes.done] == [thread.id]


# --- Letting promises drift ---------------------------------------------------------


def test_promises_to_someone_taken_down_drift_and_no_others(threads):
    threads.revise(
        [
            new("draw Mossy the stream", kind="promise", person="mossy"),
            new("tell the Keeper about the watch", kind="promise", person="keeper"),
            new("finish the watch"),
        ],
        DAY,
        NIGHT,
    )
    [drifted] = threads.drift_promises_to("mossy", TOMORROW)
    assert drifted.text == "draw Mossy the stream"
    assert [t.text for t in threads.open_threads()] == [
        "tell the Keeper about the watch",
        "finish the watch",
    ]
    [closed] = threads.closed(5)
    assert (closed.outcome, closed.closed_at) == ("drifted", TOMORROW)
    assert threads.drift_promises_to("mossy", TOMORROW) == []
