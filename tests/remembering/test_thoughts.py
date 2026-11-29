import sqlite3
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.remembering.thoughts import Thought, Thoughts

MORNING = datetime(2026, 11, 27, 9).astimezone()


@pytest.fixture
def thoughts(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Thoughts(conn)
    conn.close()


def thought(at, consider="Hmm.", made_by="claude", moves=("take a nap",)):
    return Thought(at, "home", consider, moves, "I'm sleepy.", made_by)


def test_a_thought_reads_back_as_it_was_kept(thoughts):
    kept = thought(MORNING, moves=("go to the garden", "water the herbs"))
    thoughts.record(kept)
    assert thoughts.latest(5) == [kept]


def test_the_latest_come_newest_first_and_no_more_than_asked(thoughts):
    for minutes in range(5):
        thoughts.record(thought(MORNING + timedelta(minutes=minutes), f"{minutes}"))
    assert [t.consider for t in thoughts.latest(3)] == ["4", "3", "2"]


def test_a_span_s_thoughts_come_oldest_first_from_its_start_up_to_its_end(thoughts):
    for hours in range(4):
        thoughts.record(thought(MORNING + timedelta(hours=hours), f"{hours}"))
    start, end = MORNING + timedelta(hours=1), MORNING + timedelta(hours=3)
    assert [t.consider for t in thoughts.between(start, end)] == ["1", "2"]


def test_a_choice_is_made_by_a_model_by_its_name_or_a_mind_that_follows_rules(
    thoughts,
):
    for made_by in ("claude-haiku-5-5", "qwen3:8b", "autopilot", "scripted"):
        thoughts.record(thought(MORNING, made_by=made_by))
    by_model = {t.made_by: t.by_model for t in thoughts.latest(4)}
    assert by_model == {
        "claude-haiku-5-5": True,
        "qwen3:8b": True,
        "autopilot": False,
        "scripted": False,
    }
    with pytest.raises(sqlite3.IntegrityError):
        thoughts.record(thought(MORNING, made_by=""))


def test_a_span_s_thoughts_can_be_counted_without_reading_them(thoughts):
    for hours in range(4):
        thoughts.record(thought(MORNING + timedelta(hours=hours), f"{hours}"))
    start, end = MORNING + timedelta(hours=1), MORNING + timedelta(hours=3)
    assert thoughts.count_between(start, end) == 2
    assert thoughts.count_between(end, end + timedelta(days=1)) == 1
