import random
from datetime import datetime, timedelta

import pytest

from hearth.town.finds import COLLECTION_SIZE, Find, Finds
from hearth.town.mending import (
    LEAST_GOES,
    MOST_GOES,
    SHELF_ROOM,
    Mending,
    goes_to_mend,
    how_far,
    stage,
)

MORNING = datetime(2026, 11, 27, 9).astimezone()


def broken(conn, name, at=MORNING, wrong="it is cracked"):
    """Come across something broken, held until it is put somewhere."""
    finds = Finds(conn, ())
    finds.record(Find(name, "stream", "object", name, wrong=wrong), at, made_up=True)
    return finds


def shelved(conn, name, at=MORNING, goes=3):
    """Something broken, found and put on the shelf of half-mended things."""
    broken(conn, name, at)
    return Mending(conn).take_held(at + timedelta(minutes=1), goes)


def test_the_shelf_starts_with_a_music_box_and_an_umbrella(conn):
    box, umbrella = Mending(conn).shelf()
    assert (box.found.name, box.found.wrong, box.goes) == (
        "a little brass music box",
        "it plays three notes and stops",
        3,
    )
    assert (umbrella.found.name, umbrella.found.wrong, umbrella.goes) == (
        "an umbrella",
        "two of its ribs are bent",
        2,
    )
    for thing in (box, umbrella):
        assert (thing.had, thing.note, thing.chosen, thing.mended_at) == (
            0,
            None,
            False,
            None,
        )
        assert thing.found.place == "workshop"
        # There before its first day: the town's first moment is dawn, 1 January 2000.
        assert thing.shelved_at < datetime(2000, 1, 1).astimezone()


def test_mending_takes_two_to_five_goes():
    rng = random.Random(1)
    goes = {goes_to_mend(rng) for _ in range(200)}
    assert goes == set(range(LEAST_GOES, MOST_GOES + 1)) == {2, 3, 4, 5}


def test_a_broken_find_held_goes_on_the_shelf_with_its_goes(conn):
    thing = shelved(conn, "a cracked teapot", goes=4)
    assert (thing.found.name, thing.found.status, thing.goes) == (
        "a cracked teapot",
        "mending",
        4,
    )
    assert thing.shelved_at == MORNING + timedelta(minutes=1)
    assert [t.found.name for t in Mending(conn).shelf()][-1] == "a cracked teapot"
    assert Finds(conn, ()).held() is None


def test_nothing_goes_on_the_shelf_but_a_broken_find_held(conn):
    mending = Mending(conn)
    assert mending.take_held(MORNING, 3) is None
    finds = Finds(conn, ())
    finds.record(Find("a pebble", "stream", "object", "a pebble"), MORNING)
    assert mending.take_held(MORNING, 3) is None
    assert finds.held().name == "a pebble"


def test_the_shelf_holds_five_things(conn):
    assert SHELF_ROOM == 5
    shelved(conn, "a cracked teapot")
    shelved(conn, "a bent spoon")
    mending = Mending(conn)
    assert mending.has_room()
    shelved(conn, "a torn kite")
    assert not mending.has_room()
    broken(conn, "a chipped cup")
    assert mending.take_held(MORNING + timedelta(hours=1), 3) is None
    assert Finds(conn, ()).held().name == "a chipped cup"


def test_its_next_go_is_at_the_one_it_chose_else_the_one_partway_else_the_oldest(
    conn,
):
    mending = Mending(conn)
    box, umbrella = mending.shelf()
    assert mending.next_up() == box
    mending.work(umbrella, "Straightened one rib.", MORNING)
    assert mending.next_up().found.name == "an umbrella"
    mending.choose(box)
    assert mending.next_up().found.name == "a little brass music box"
    mending.choose(umbrella)
    assert [t.chosen for t in mending.shelf()] == [False, True]


def test_each_go_keeps_its_note_and_the_last_mends_it_into_the_collection(conn):
    mending = Mending(conn)
    _, umbrella = mending.shelf()
    mending.choose(umbrella)
    go = mending.work(umbrella, "Straightened one rib.", MORNING)
    assert (go.thing.had, go.thing.note, go.thing.mended_at) == (
        1,
        "Straightened one rib.",
        None,
    )
    assert go.thing.last_go and go.let_go is None
    go = mending.work(go.thing, "The second rib, and it opens.", MORNING)
    assert (go.thing.had, go.thing.mended_at, go.thing.chosen) == (2, MORNING, False)
    assert go.thing.found.status == "kept"
    assert [f.name for f in Finds(conn, ()).kept()] == ["an umbrella"]
    assert [t.found.name for t in mending.shelf()] == ["a little brass music box"]
    with pytest.raises(ValueError, match="not on the shelf"):
        mending.work(go.thing, "Again.", MORNING)


def test_mended_into_a_full_collection_it_lets_the_one_it_names_go(conn):
    finds = Finds(conn, ())
    for n in range(COLLECTION_SIZE):
        moment = MORNING + timedelta(minutes=n)
        finds.record(Find(f"a pebble {n}", "stream", "object", "a pebble"), moment)
        finds.keep_held(moment)
    mending = Mending(conn)
    _, umbrella = mending.shelf()
    go = mending.work(umbrella, "One rib.", MORNING + timedelta(hours=1))
    go = mending.work(go.thing, "It opens.", MORNING + timedelta(hours=2), "a pebble 3")
    assert go.let_go.name == "a pebble 3"
    kept = [f.name for f in finds.kept()]
    assert "an umbrella" in kept and "a pebble 3" not in kept
    assert len(kept) == COLLECTION_SIZE


def test_how_far_along_it_is_is_said_in_words(conn):
    mending = Mending(conn)
    box, _ = mending.shelf()
    assert (stage(box), how_far(box)) == ("not_started", "not started yet")
    box = mending.work(box, "Opened it up.", MORNING).thing
    assert (stage(box), how_far(box)) == ("partway", "partway")
    box = mending.work(box, "Found the bent comb.", MORNING).thing
    assert (stage(box), how_far(box)) == ("nearly", "one more go should do it")


def test_a_go_without_a_note_keeps_the_note_from_before(conn):
    mending = Mending(conn)
    box, _ = mending.shelf()
    box = mending.work(box, "Opened it up.", MORNING).thing
    box = mending.work(box, None, MORNING + timedelta(hours=1)).thing
    assert (box.had, box.note) == (2, "Opened it up.")


def test_what_it_mended_is_listed_the_one_mended_longest_ago_first(conn):
    mending = Mending(conn)
    assert mending.mended() == []
    box, umbrella = mending.shelf()
    # The umbrella, put on the shelf after the music box, is mended first.
    for n in range(2):
        umbrella = mending.work(umbrella, "A go.", MORNING + timedelta(hours=n)).thing
    for n in range(3):
        box = mending.work(box, "A go.", MORNING + timedelta(days=1, hours=n)).thing
    assert [t.found.name for t in mending.mended()] == [
        "an umbrella",
        "a little brass music box",
    ]


def test_something_put_in_storage_leaves_the_shelf_for_good(conn):
    mending = Mending(conn)
    box, _ = mending.shelf()
    mending.choose(box)
    mending.store(box, MORNING)
    [left] = mending.shelf()
    assert left.found.name == "an umbrella"
    stored = mending._one(box.found.id)
    assert (stored.found.status, stored.chosen) == ("stored", False)
    assert "a little brass music box" not in [f.name for f in Finds(conn, ()).kept()]
    with pytest.raises(ValueError, match="not on the shelf"):
        mending.store(box, MORNING)
