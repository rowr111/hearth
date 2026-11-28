from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.resident.practice import (
    CATCH_UP,
    MOST_RUST,
    MOST_RUST_AFTER,
    RUST,
    RUST_AFTER,
    Practice,
    Standing,
    climbed,
    rust,
)

START = datetime(2000, 1, 1, 9, tzinfo=UTC)


@pytest.fixture
def practice(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Practice(conn)
    conn.close()


def goes(practice, count, craft="tinkering", start=START):
    """`count` goes, an hour apart, from `start`. Returns the last standing."""
    standing = None
    for go in range(count):
        standing = practice.go(craft, start + timedelta(hours=go))
    return standing


@pytest.mark.parametrize(
    ("credit", "level"),
    [
        (0, "new to it"),
        (2, "new to it"),
        (3, "learning"),
        (10, "getting the hang of it"),
        (25, "practiced"),
        (60, "skilled"),
        (150, "expert"),
    ],
)
def test_levels_climb_quickly_at_first_and_slowly_later(credit, level):
    assert Standing("tinkering", credit, int(credit), START).level == level


def test_each_go_counts_once_and_is_kept(practice):
    standing = goes(practice, 4)
    assert (standing.credit, standing.goes, standing.level) == (4, 4, "learning")
    assert practice.standing("tinkering") == standing
    assert practice.standing("weaving") is None


def test_crafts_are_listed_the_most_practiced_first(practice):
    goes(practice, 2, "writing")
    goes(practice, 5, "tinkering")
    assert list(practice.standings()) == ["tinkering", "writing"]


@pytest.mark.parametrize(
    ("away", "lost"),
    [
        (RUST_AFTER - timedelta(hours=1), 0.0),
        (RUST_AFTER, RUST),
        ((RUST_AFTER + MOST_RUST_AFTER) / 2, (RUST + MOST_RUST) / 2),
        (MOST_RUST_AFTER, MOST_RUST),
        (MOST_RUST_AFTER * 3, MOST_RUST),
    ],
)
def test_rust_grows_with_time_away_up_to_half(away, lost):
    assert rust(away) == pytest.approx(lost)


def test_coming_back_after_a_while_costs_part_of_what_it_had(practice):
    last = goes(practice, 30)
    back = last.last_go + RUST_AFTER
    standing = practice.go("tinkering", back)
    assert standing.peak == 30
    assert standing.credit == pytest.approx(30 * (1 - RUST) + CATCH_UP)
    assert standing.goes == 31
    assert standing.level == "getting the hang of it"
    assert standing.rusty(back)


def test_goes_count_double_until_it_is_back_where_it_was(practice):
    last = goes(practice, 30)
    back = last.last_go + RUST_AFTER
    standing = practice.go("tinkering", back)
    while standing.peak:
        standing = practice.go("tinkering", standing.last_go + timedelta(hours=1))
    assert standing.credit >= 30
    assert not standing.rusty(standing.last_go)
    after = practice.go("tinkering", standing.last_go + timedelta(hours=1))
    assert after.credit == standing.credit + 1


def test_a_craft_away_long_enough_reads_as_rusty_before_it_comes_back(practice):
    last = goes(practice, 12)
    assert last.describe(last.last_go) == "getting the hang of it"
    later = last.last_go + RUST_AFTER
    assert last.describe(later) == "getting the hang of it, but rusty"
    assert practice.described(later) == {
        "tinkering": "getting the hang of it, but rusty"
    }


def test_reaching_a_level_for_the_first_time_is_told(practice):
    before = goes(practice, 2)
    after = practice.go("tinkering", before.last_go + timedelta(hours=1))
    assert climbed(before, after) == "began to learn tinkering"
    again = practice.go("tinkering", after.last_go + timedelta(hours=1))
    assert climbed(after, again) is None  # still learning
    assert climbed(None, practice.standing("tinkering")) is None


def test_working_back_up_past_the_highest_it_ever_reached_is_a_new_level():
    # Rusty, at 23 credits and working back up to 24, short of practiced (25).
    before = Standing("tinkering", 23, 30, START, peak=24)
    caught_up = Standing("tinkering", 25, 31, START)
    assert climbed(before, caught_up) == "became practiced at tinkering"
    lower = Standing("tinkering", 2, 30, START, peak=24)
    assert climbed(lower, replace(lower, credit=4)) is None  # learning, as before


def test_working_back_up_after_rust_is_not_a_new_level(practice):
    last = goes(practice, 12)  # getting the hang of it
    back = practice.go("tinkering", last.last_go + MOST_RUST_AFTER)  # rusty, learning
    standing = back
    while standing.peak:
        before = standing
        standing = practice.go("tinkering", standing.last_go + timedelta(hours=1))
        assert climbed(before, standing) is None
