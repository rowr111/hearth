import random
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.town.finds import (
    LEFT_RETURNS_AFTER,
    MAX_FINDS_PER_DAY,
    SIGHT_AGAIN_AFTER,
    Find,
    Finds,
    FindsError,
    load_finds,
    parse_finds,
)
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
MORNING = datetime(2026, 11, 27, 9).astimezone()
NIGHT = datetime(2026, 11, 27, 23).astimezone()

KEY = Find("a rusty key", "stream", "object", "a rusty key in the mud")
HERON = Find("a heron", "stream", "sight", "a heron in the shallows")
MOTH = Find("a moth", "home", "sight", "a moth on the lamp", frozenset({"night"}))


@pytest.fixture
def conn(tmp_path):
    connection = storage.connect(tmp_path / "hearth.sqlite3")
    yield connection
    connection.close()


def store(conn, *finds):
    return Finds(conn, finds)


# --- The list ---------------------------------------------------------------------


def test_the_real_list_loads_and_every_place_with_finds_has_some():
    finds = load_finds(PROJECT_ROOT / "content" / "finds.toml", TOWN)
    assert len({find.name for find in finds}) == len(finds)
    exploring = {
        key
        for key, place in TOWN.places.items()
        if any(activity.may_find for activity in place.activities)
    }
    assert exploring <= {find.place for find in finds}


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"name": "x", "place": "moon", "kind": "object", "text": "x"}, "'place'"),
        ({"name": "x", "place": "home", "kind": "gift", "text": "x"}, "'kind'"),
        ({"name": "x", "place": "home", "kind": "sight"}, "'text'"),
        (
            {
                "name": "x",
                "place": "home",
                "kind": "sight",
                "text": "x",
                "when": ["noon"],
            },
            "'when'",
        ),
    ],
)
def test_mistakes_in_the_list_are_explained(raw, message):
    with pytest.raises(FindsError, match=message):
        parse_finds({"finds": [raw]}, TOWN)


def test_two_finds_cannot_share_a_name():
    raw = {"name": "a key", "place": "home", "kind": "object", "text": "a key"}
    with pytest.raises(FindsError, match="share a name"):
        parse_finds({"finds": [raw, raw]}, TOWN)


# --- Coming across things ---------------------------------------------------------


def test_an_object_is_held_and_a_sight_only_seen(conn):
    finds = store(conn, KEY)
    assert finds.come_across("stream", MORNING, random.Random(1)) == KEY
    assert finds.held().name == "a rusty key"
    finds.keep_held(MORNING)
    sights = store(conn, HERON)
    assert sights.come_across("stream", MORNING, random.Random(1)) == HERON
    assert sights.held() is None  # nothing to keep or put back
    assert [found.name for found in sights.kept()] == ["a rusty key"]


def test_only_what_is_in_that_place_at_that_time_of_day(conn):
    finds = store(conn, KEY, MOTH)
    assert finds.come_across("garden", MORNING, random.Random(1)) is None
    assert finds.come_across("home", MORNING, random.Random(1)) is None
    assert finds.come_across("home", NIGHT, random.Random(1)) == MOTH


def test_while_holding_something_it_only_notices_sights(conn):
    other = Find("a bottle", "stream", "object", "a bottle in the reeds")
    finds = store(conn, KEY, other, HERON)
    first = finds.come_across("stream", MORNING, random.Random(1))
    assert first.kind == "object"
    again = finds.come_across("stream", MORNING + timedelta(hours=1), random.Random(1))
    assert again == HERON


def test_no_more_than_a_few_finds_a_day(conn):
    sights = [Find(f"a sight {n}", "stream", "sight", f"sight {n}") for n in range(5)]
    finds = store(conn, *sights)
    rng = random.Random(1)
    found = [finds.come_across("stream", MORNING, rng) for _ in range(5)]
    assert sum(f is not None for f in found) == MAX_FINDS_PER_DAY
    assert finds.come_across("stream", MORNING + timedelta(days=1), rng) is not None


def test_a_day_s_finds_count_from_4_am_like_the_town_s_days(conn):
    sights = [Find(f"a sight {n}", "stream", "sight", f"sight {n}") for n in range(5)]
    finds = store(conn, *sights)
    rng = random.Random(1)
    for _ in range(MAX_FINDS_PER_DAY):
        assert finds.come_across("stream", MORNING, rng) is not None
    one_am = datetime(2026, 11, 28, 1).astimezone()  # still the same town day
    assert finds.come_across("stream", one_am, rng) is None
    five_am = datetime(2026, 11, 28, 5).astimezone()  # a new town day
    assert finds.come_across("stream", five_am, rng) is not None


def test_a_kept_object_is_never_found_again(conn):
    finds = store(conn, KEY)
    finds.come_across("stream", MORNING, random.Random(1))
    finds.keep_held(MORNING)
    later = MORNING + timedelta(days=30)
    assert finds.come_across("stream", later, random.Random(1)) is None


def test_an_object_put_back_can_turn_up_again_later(conn):
    finds = store(conn, KEY)
    finds.come_across("stream", MORNING, random.Random(1))
    assert finds.leave_held(MORNING).name == "a rusty key"
    assert finds.held() is None
    soon = MORNING + LEFT_RETURNS_AFTER - timedelta(hours=1)
    assert finds.come_across("stream", soon, random.Random(1)) is None
    later = MORNING + LEFT_RETURNS_AFTER
    assert finds.come_across("stream", later, random.Random(1)) == KEY


def test_a_sight_can_be_seen_again_after_a_few_days(conn):
    finds = store(conn, HERON)
    finds.come_across("stream", MORNING, random.Random(1))
    soon = MORNING + SIGHT_AGAIN_AFTER - timedelta(hours=1)
    assert finds.come_across("stream", soon, random.Random(1)) is None
    later = MORNING + SIGHT_AGAIN_AFTER
    assert finds.come_across("stream", later, random.Random(1)) == HERON


# --- Keeping and looking over ----------------------------------------------------


def test_nothing_held_means_nothing_to_keep_or_put_back(conn):
    finds = store(conn, KEY)
    assert finds.keep_held(MORNING) is None
    assert finds.leave_held(MORNING) is None


def test_the_kept_find_looked_over_longest_ago_comes_next(conn):
    feather = Find("a feather", "stream", "object", "a feather")
    finds = store(conn, KEY, feather)
    for offset in range(2):
        moment = MORNING + timedelta(days=offset)
        finds.come_across("stream", moment, random.Random(1))
        finds.keep_held(moment)
    first, second = finds.kept()
    assert finds.next_to_look_over() == first  # neither looked at: the oldest
    finds.looked_over(first, MORNING + timedelta(days=2))
    assert finds.next_to_look_over() == second
    finds.looked_over(second, MORNING + timedelta(days=3))
    assert finds.next_to_look_over().id == first.id
