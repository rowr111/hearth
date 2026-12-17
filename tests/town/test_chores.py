from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.town.chores import Chores
from hearth.town.world import load_town

TOWN = load_town()
LAMP = TOWN.chores["lamp"]
NOW = datetime(2026, 11, 28, 14, tzinfo=UTC)


@pytest.fixture
def chores(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Chores(conn, TOWN)
    conn.close()


def test_the_real_town_has_a_lamp_and_a_clock_that_keeps_time():
    assert set(TOWN.chores) == {"lamp", "clock"}
    assert TOWN.chores["clock"].hides_time
    assert not LAMP.hides_time


def test_a_chore_never_tended_counts_as_going(chores):
    assert chores.states(NOW) == {"lamp": "going", "clock": "going"}


def test_starting_counts_every_chore_as_just_tended_once(chores):
    chores.start(NOW)
    chores.start(NOW + timedelta(days=10))  # a restart changes nothing
    assert chores.states(NOW + LAMP.lasts)["lamp"] == "out"


def test_a_chore_runs_low_then_out(chores):
    chores.start(NOW)
    assert (
        chores.states(NOW + LAMP.lasts - LAMP.warns - timedelta(minutes=1))["lamp"]
        == "going"
    )
    assert chores.states(NOW + LAMP.lasts - LAMP.warns)["lamp"] == "low"
    assert chores.states(NOW + LAMP.lasts)["lamp"] == "out"


def test_tending_keeps_it_going_for_as_long_as_it_lasts(chores):
    chores.start(NOW)
    later = NOW + LAMP.lasts + timedelta(hours=5)
    chores.tend("lamp", later)
    assert chores.states(later)["lamp"] == "going"
    assert chores.states(later + LAMP.lasts)["lamp"] == "out"


def test_running_out_is_noted_once_until_it_is_tended_and_runs_out_again(chores):
    chores.start(NOW)
    out = NOW + LAMP.lasts
    assert chores.newly_out(out - timedelta(minutes=1)) == []
    assert [chore.key for chore in chores.newly_out(out)] == ["lamp"]
    assert chores.newly_out(out + timedelta(hours=1)) == []
    chores.tend("lamp", out + timedelta(hours=2))
    again = out + timedelta(hours=2) + LAMP.lasts  # the clock has run down too
    assert "lamp" in [chore.key for chore in chores.newly_out(again)]


def test_what_has_run_out_unnoted_is_told_without_noting_it(chores):
    chores.start(NOW)
    out = NOW + LAMP.lasts
    assert chores.unnoted_out(out - timedelta(minutes=1)) == []
    assert chores.unnoted_out(out) == chores.unnoted_out(out) == [LAMP]
    chores.newly_out(out)
    assert chores.unnoted_out(out) == []
