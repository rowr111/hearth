import random
import sqlite3
from datetime import datetime, timedelta

import pytest
from gifting import BELL, CAKE, FROG

from hearth.mail.people import KEEPER
from hearth.town.finds import (
    BROKEN_SHARE,
    COLLECTION_SIZE,
    FINDS_FILE,
    LEFT_RETURNS_AFTER,
    MAX_FINDS_PER_DAY,
    OBJECT_SHARE,
    RECENT_WITHIN,
    SIGHT_AGAIN_AFTER,
    Find,
    Finds,
    FindsError,
    broken_to_find,
    kind_to_find,
    load_finds,
    parse_finds,
)
from hearth.town.gifts import Gift, Offerings
from hearth.town.world import load_town

TOWN = load_town()
MORNING = datetime(2026, 11, 27, 9).astimezone()
NIGHT = datetime(2026, 11, 27, 23).astimezone()

KEY = Find("a rusty key", "stream", "object", "a rusty key in the mud")
HERON = Find("a heron", "stream", "sight", "a heron in the shallows")
MOTH = Find("a moth", "home", "sight", "a moth on the lamp", frozenset({"night"}))


def store(conn, *finds):
    return Finds(conn, finds)


# --- The list ---------------------------------------------------------------------


def test_the_real_list_loads_and_every_place_with_finds_has_some():
    finds = load_finds(FINDS_FILE, TOWN)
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


def test_a_made_up_find_is_kept_with_how_coming_across_it_read(conn):
    finds = store(conn, KEY)
    feather = Find("a blue feather", "stream", "object", "a blue feather in the reeds")
    held = finds.record(feather, MORNING, made_up=True)
    assert (held.name, held.text, held.made_up, held.status) == (
        "a blue feather",
        "a blue feather in the reeds",
        True,
        "held",
    )
    seen = finds.record(HERON, MORNING)
    assert (seen.made_up, seen.status, seen.text) == (False, "seen", HERON.text)


def test_made_up_and_listed_finds_share_the_day_s_limit(conn):
    finds = store(conn, KEY, HERON)
    for _ in range(MAX_FINDS_PER_DAY):
        assert finds.may_find(MORNING)
        finds.record(Find("a pebble", "stream", "sight", "a pebble"), MORNING, True)
    assert not finds.may_find(MORNING)
    assert finds.come_across("stream", MORNING, random.Random(1)) is None


def test_the_list_gives_the_kind_asked_for_when_it_can(conn):
    finds = store(conn, KEY, HERON)
    rng = random.Random(1)
    assert finds.pick_listed("stream", MORNING, rng, "sight") == HERON
    assert finds.pick_listed("stream", MORNING, rng, "object") == KEY
    only_heron = store(conn, HERON)
    assert only_heron.pick_listed("stream", MORNING, rng, "object") == HERON


def test_which_kind_is_mostly_even_and_only_sights_while_holding_something():
    rng = random.Random(2)
    kinds = [kind_to_find(False, rng) for _ in range(4000)]
    assert kinds.count("object") / len(kinds) == pytest.approx(OBJECT_SHARE, abs=0.03)
    assert {kind_to_find(True, rng) for _ in range(100)} == {"sight"}


def test_about_a_third_of_the_objects_are_broken_and_never_a_sight():
    rng = random.Random(3)
    broken = [broken_to_find("object", rng) for _ in range(4000)]
    assert BROKEN_SHARE == pytest.approx(1 / 3)
    assert broken.count(True) / len(broken) == pytest.approx(BROKEN_SHARE, abs=0.03)
    assert not any(broken_to_find("sight", rng) for _ in range(100))


def test_nothing_listed_is_broken():
    finds = load_finds(FINDS_FILE, TOWN)
    assert all(find.wrong is None for find in finds)


def kept_shelf(conn, count, start=MORNING):
    finds = store(conn)
    for n in range(count):
        thing = Find(f"a pebble {n}", "stream", "object", f"a pebble {n}")
        finds.record(thing, start + timedelta(minutes=n), made_up=True)
        finds.keep_held(start + timedelta(minutes=n, seconds=30))
    return finds


def test_the_collection_holds_twelve_things(conn):
    assert COLLECTION_SIZE == 12
    finds = kept_shelf(conn, COLLECTION_SIZE - 1)
    assert not finds.collection_full()
    kept_shelf(conn, 1, MORNING + timedelta(hours=1))
    assert finds.collection_full()


def test_letting_something_go_puts_it_back_where_it_was_found(conn):
    finds = kept_shelf(conn, 3)
    first = finds.kept()[0]
    finds.let_go(first, MORNING + timedelta(hours=2))
    assert first.name not in [f.name for f in finds.kept()]
    assert finds._select("id = ?", (first.id,))[0].status == "left"


def test_the_one_it_has_paid_least_mind_to_is_the_one_it_kept_or_looked_at_longest_ago(
    conn,
):
    finds = kept_shelf(conn, 3)
    oldest, middle, _ = finds.kept()
    assert finds.least_cared_for() == oldest
    finds.looked_over(oldest, MORNING + timedelta(hours=1))
    assert finds.least_cared_for().id == middle.id


def test_making_room_lets_one_go_only_from_a_full_collection(conn):
    finds = kept_shelf(conn, COLLECTION_SIZE - 1)
    assert finds.make_room(MORNING + timedelta(hours=1)) is None
    kept_shelf(conn, 1, MORNING + timedelta(hours=1))
    # The one named, if it is in the collection.
    going = finds.make_room(MORNING + timedelta(hours=2), "a pebble 4")
    assert going.name == "a pebble 4"
    assert not finds.collection_full()
    kept_shelf(conn, 1, MORNING + timedelta(hours=3))
    # Else the one it has paid least mind to.
    going = finds.make_room(MORNING + timedelta(hours=4), "a moonstone")
    assert going.name == "a pebble 0"


def test_a_broken_find_says_what_is_wrong_and_may_go_to_be_mended(conn):
    finds = store(conn)
    bent = Find(KEY.name, KEY.place, KEY.kind, KEY.text, wrong="its teeth are bent")
    finds.record(bent, MORNING, made_up=True)
    held = finds.held()
    assert held.wrong == "its teeth are bent"
    taken = finds.take_held_to_mend(MORNING + timedelta(minutes=5))
    assert (taken.id, finds.held()) == (held.id, None)
    [on_shelf] = finds._select("id = ?", (held.id,))
    assert on_shelf.status == "mending"
    # Mended, it is kept in its collection.
    finds.keep_mended(on_shelf, MORNING + timedelta(hours=1))
    assert [f.name for f in finds.kept()] == ["a rusty key"]


def test_a_whole_find_is_never_taken_to_be_mended(conn):
    finds = store(conn)
    finds.record(KEY, MORNING, made_up=True)
    assert finds.take_held_to_mend(MORNING + timedelta(minutes=5)) is None
    assert finds.held().name == "a rusty key"


def test_only_what_is_on_the_mending_shelf_is_kept_from_it_or_stored(conn):
    finds = kept_shelf(conn, 1)
    [pebble] = finds.kept()
    with pytest.raises(ValueError, match="not on the shelf"):
        finds.store(pebble, MORNING + timedelta(hours=1))
    with pytest.raises(ValueError, match="not on the shelf"):
        finds.keep_mended(pebble, MORNING + timedelta(hours=1))


def test_a_made_up_find_must_not_be_like_its_things_what_came_lately_or_the_list(
    conn,
):
    finds = kept_shelf(conn, 1)
    finds.record(HERON, MORNING + timedelta(hours=1))
    long_ago = Find("a snail", "stream", "sight", "a snail")
    finds.record(long_ago, MORNING - RECENT_WITHIN - timedelta(days=1), made_up=True)
    avoid = store(conn, KEY).to_avoid(MORNING + timedelta(hours=2))
    # The workshop's shelf of half-mended things first: the two it starts with.
    assert avoid == [
        "a little brass music box",
        "an umbrella",
        "a pebble 0",
        "a heron",
        "a rusty key",
    ]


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


# --- Gifts ------------------------------------------------------------------------


def offered(conn, *gifts):
    """The day's offerings, by name: the three gifts above, and any of `gifts`."""
    day = [(gift, True) for gift in (CAKE, BELL, FROG, *gifts)]
    offerings = Offerings(conn).offer(KEEPER, MORNING.date(), day, MORNING)
    return {o.name: o for o in offerings}


def test_a_gift_left_waits_in_the_hollow_saying_who_gave_it(conn):
    finds = store(conn)
    gifts = offered(conn)
    left = finds.leave_gift(gifts["a brass bell"], "keeper", MORNING)
    assert (left.status, left.place, left.kind, left.gift, left.given_by) == (
        "waiting",
        "stream",
        "object",
        "trinket",
        "keeper",
    )
    assert left.made_up
    later = MORNING + timedelta(minutes=1)
    assert finds.leave_gift(gifts["a honey cake"], None, later).given_by is None
    assert [found.name for found in finds.waiting()] == ["a brass bell", "a honey cake"]
    assert finds.held() is None  # nothing in its paws till it takes one out


def test_it_takes_out_the_gift_that_waited_longest_once_its_paws_are_free(conn):
    finds = store(conn, KEY)
    gifts = offered(conn)
    finds.leave_gift(gifts["a brass bell"], "keeper", MORNING)
    finds.leave_gift(gifts["a honey cake"], None, MORNING + timedelta(minutes=1))
    finds.come_across("stream", MORNING, random.Random(1))  # the rusty key
    assert finds.take_waiting() is None
    finds.keep_held(MORNING + timedelta(minutes=2))
    taken = finds.take_waiting()
    assert (taken.name, taken.status, finds.held()) == ("a brass bell", "held", taken)
    finds.keep_held(MORNING + timedelta(minutes=3))
    assert finds.take_waiting().name == "a honey cake"
    assert finds.waiting() == []


def quick_checks(finds):
    """What the quick checks say, each checked against the list it stands for."""
    said = (
        finds.any_waiting(),
        finds.how_many_waiting(),
        finds.any_gifts(),
        finds.any_kept(),
        finds.how_many_kept(),
    )
    assert said == (
        bool(finds.waiting()),
        len(finds.waiting()),
        bool(finds.gifts()),
        bool(finds.kept()),
        len(finds.kept()),
    )
    return said


def test_the_quick_checks_follow_gifts_from_the_hollow_to_the_shelf(conn):
    finds = store(conn)
    gifts = offered(conn)
    assert quick_checks(finds) == (False, 0, False, False, 0)
    finds.leave_gift(gifts["a brass bell"], "keeper", MORNING)
    finds.leave_gift(gifts["a honey cake"], None, MORNING)
    assert quick_checks(finds) == (True, 2, False, False, 0)
    finds.take_waiting()
    finds.keep_held(MORNING)
    assert quick_checks(finds) == (True, 1, True, True, 1)


def test_food_is_eaten_or_put_back_never_kept(conn):
    finds = store(conn)
    gifts = offered(conn)
    finds.leave_gift(gifts["a honey cake"], "keeper", MORNING)
    finds.take_waiting()
    assert finds.keep_held(MORNING) is None
    eaten = finds.eat_held(MORNING + timedelta(minutes=5))
    assert (eaten.name, finds.held()) == ("a honey cake", None)
    assert finds._select("id = ?", (eaten.id,))[0].status == "eaten"
    # Only food is eaten.
    finds.leave_gift(gifts["a brass bell"], None, MORNING)
    finds.take_waiting()
    assert finds.eat_held(MORNING) is None
    assert finds.keep_held(MORNING).name == "a brass bell"
    assert [found.gift for found in finds.kept()] == ["trinket"]


def test_the_database_lets_only_food_be_eaten_and_never_kept(conn):
    cake = store(conn).leave_gift(offered(conn)["a honey cake"], None, MORNING)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE finds SET status = 'kept' WHERE id = ?", (cake.id,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE finds SET status = 'eaten' WHERE name = 'an umbrella'")


def test_a_gift_to_mend_may_go_to_the_shelf_of_half_mended_things(conn):
    finds = store(conn)
    finds.leave_gift(offered(conn)["a wind-up frog"], "keeper", MORNING)
    held = finds.take_waiting()
    assert held.wrong == "its key will not turn"
    assert finds.take_held_to_mend(MORNING + timedelta(minutes=5)).id == held.id


def test_gifts_do_not_count_toward_the_day_s_finds(conn):
    finds = store(conn, KEY, HERON)
    for offering in offered(conn).values():
        finds.leave_gift(offering, None, MORNING)
    finds.take_waiting()
    finds.keep_held(MORNING)
    for _ in range(MAX_FINDS_PER_DAY):
        assert finds.may_find(MORNING)
        finds.record(Find("a pebble", "stream", "sight", "a pebble"), MORNING, True)
    assert not finds.may_find(MORNING)


def test_a_gift_named_as_a_listed_find_is_another_thing(conn):
    finds = store(conn, KEY)
    key = Gift("trinket", "a rusty key", "a rusty key on a ribbon")
    finds.leave_gift(offered(conn, key)["a rusty key"], None, MORNING)
    finds.take_waiting()
    finds.keep_held(MORNING)
    later = MORNING + timedelta(hours=1)
    assert finds.come_across("stream", later, random.Random(1)) == KEY
