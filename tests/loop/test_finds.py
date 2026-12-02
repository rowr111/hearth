import random
import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest
from loop_town import AFTERNOON, TOWN, Prefer, feed, local, locked_on

from hearth.loop import Loop
from hearth.state import load_state
from hearth.town.clock import ManualClock
from hearth.town.finds import SHELF_SIZE, Find, Finds

# --- Finds ------------------------------------------------------------------------


class Lucky(random.Random):
    """Always comes across something when there is a chance to."""

    def random(self):
        return 0.0


BUTTON = Find("a brass button", "home", "object", "a brass button in the floorboards")


def finds_loop(conn, clock, mind):
    finds = Finds(conn, [BUTTON])
    return Loop(conn, TOWN, clock, mind, rng=Lucky(1), finds=finds), finds


def test_exploring_can_come_across_something_which_it_then_holds(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("tidy the den"))
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    assert "found a brass button in the floorboards" in feed(conn, "noticed")
    assert finds.held().name == "a brass button"
    assert "holding a find" in loop.world.conditions


def test_choosing_to_keep_what_it_found(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("keep what you found", "tidy the den"))
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()  # finds the button, then chooses to keep it
    assert loop.world.state.underway.move.label == "keep what you found"
    clock.advance(timedelta(minutes=2))
    loop.step()
    assert [found.name for found in finds.kept()] == ["a brass button"]
    assert "kept a brass button, found at home" in feed(conn, "noticed")
    assert "has finds" in loop.world.conditions


def test_choosing_to_put_back_what_it_found(conn):
    clock = ManualClock(AFTERNOON)
    mind = Prefer("put back what you found", "tidy the den")
    loop, finds = finds_loop(conn, clock, mind)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    assert finds.held() is None
    assert finds.kept() == []
    assert "put a brass button back where it was found" in feed(conn, "noticed")


def test_what_is_still_held_at_bedtime_is_kept(conn):
    night = local(2026, 11, 27, 23)
    clock = ManualClock(night)
    loop, finds = finds_loop(conn, clock, Prefer("sleep"))
    finds.come_across("home", night - timedelta(hours=1), random.Random(1))
    loop.step()
    assert [found.name for found in finds.kept()] == ["a brass button"]
    assert "carried a brass button home and kept it" in feed(conn, "noticed")


def fill_shelf(finds, before):
    """Twelve made-up pebbles on the shelf, kept a minute apart, before `before`."""
    for n in range(SHELF_SIZE):
        at = before - timedelta(days=2) + timedelta(minutes=n)
        pebble = Find(f"a pebble {n}", "stream", "object", f"a pebble {n} by the water")
        finds.record(pebble, at, made_up=True)
        finds.keep_held(at + timedelta(seconds=30))


class LetGo(Prefer):
    """A mind that prefers its moves, and says what it would let go."""

    def __init__(self, let_go, *labels):
        super().__init__(*labels)
        self.let_go = let_go

    def decide(self, world, needs):
        return replace(super().decide(world, needs), let_go=self.let_go)


def test_keeping_with_a_full_shelf_lets_go_what_it_said(conn):
    clock = ManualClock(AFTERNOON)
    mind = LetGo("a pebble 5", "keep what you found", "tidy the den")
    loop, finds = finds_loop(conn, clock, mind)
    fill_shelf(finds, AFTERNOON)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()  # finds the button, then chooses to keep it
    clock.advance(timedelta(minutes=2))
    loop.step()
    kept = [found.name for found in finds.kept()]
    assert len(kept) == SHELF_SIZE
    assert "a brass button" in kept and "a pebble 5" not in kept
    assert "let a pebble 5 go to make room for a brass button" in feed(conn, "noticed")


def test_without_a_say_it_lets_go_what_it_paid_least_mind_to(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("keep what you found", "tidy the den"))
    fill_shelf(finds, AFTERNOON)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    kept = [found.name for found in finds.kept()]
    assert "a pebble 0" not in kept and "a brass button" in kept


def test_at_bedtime_with_a_full_shelf_what_it_holds_goes_back_instead(conn):
    night = local(2026, 11, 27, 23)
    clock = ManualClock(night)
    loop, finds = finds_loop(conn, clock, Prefer("sleep"))
    fill_shelf(finds, night)
    finds.come_across("home", night - timedelta(hours=1), random.Random(1))
    loop.step()
    assert "a brass button" not in [found.name for found in finds.kept()]
    assert len(finds.kept()) == SHELF_SIZE
    assert "put a brass button back where it was found: the shelf was full" in feed(
        conn, "noticed"
    )


class Making:
    """A finder that makes up `find`, and keeps what it was told."""

    def __init__(self, find):
        self.made = find
        self.contexts = []

    def find(self, context, rng):
        self.contexts.append(context)
        return self.made, True


def test_what_the_finder_makes_up_is_kept_as_made_up_with_where_it_was(conn):
    clock = ManualClock(AFTERNOON)
    feather = Find("a blue feather", "home", "object", "a blue feather under the door")
    finder = Making(feather)
    finds = Finds(conn, [BUTTON])
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        rng=Lucky(1),
        finds=finds,
        finder=finder,
    )
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()
    assert "found a blue feather under the door" in feed(conn, "noticed")
    held = finds.held()
    assert (held.name, held.made_up) == ("a blue feather", True)
    [context] = finder.contexts
    assert (context.place, context.kind, context.doing) == (
        "home",
        "object",
        "tidying the den",
    )
    assert "a brass button" in context.avoid  # the listed ones too


def test_what_is_still_held_from_an_earlier_day_is_kept_at_4_am(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("curl up by the lamp"))
    finds.come_across("home", AFTERNOON - timedelta(days=1), random.Random(1))
    loop.step()
    assert [found.name for found in finds.kept()] == ["a brass button"]


def test_looking_over_its_finds_turns_one_over(conn):
    clock = ManualClock(AFTERNOON)
    loop, finds = finds_loop(conn, clock, Prefer("look over your finds"))
    finds.come_across("home", AFTERNOON - timedelta(hours=2), random.Random(1))
    finds.keep_held(AFTERNOON - timedelta(hours=2))
    loop.step()
    assert loop.world.state.underway.move.label == "look over your finds"
    clock.advance(timedelta(minutes=15))
    loop.step()
    noticed = feed(conn, "noticed")
    assert "turned a brass button over in its paws, found at home" in noticed
    [kept] = finds.kept()
    assert kept.looked_at is not None


def test_an_activity_that_may_find_things_survives_a_restart(conn):
    clock = ManualClock(AFTERNOON)
    loop, _ = finds_loop(conn, clock, Prefer("tidy the den"))
    loop.step()
    loop.save()
    world, _ = load_state(conn, TOWN)
    assert world.underway.move.may_find == 0.25


def test_keeping_a_find_that_fails_partway_leaves_the_shelf_as_it_was(
    conn, monkeypatch
):
    clock = ManualClock(AFTERNOON)
    mind = LetGo("a pebble 5", "keep what you found", "tidy the den")
    loop, finds = finds_loop(conn, clock, mind)
    fill_shelf(finds, AFTERNOON)
    loop.step()
    clock.advance(timedelta(minutes=20))
    loop.step()  # finds the button, then chooses to keep it
    before = [found.name for found in finds.kept()]
    # A pebble is let go to make room before keeping the button fails.
    locked_on(monkeypatch, Finds, "keep_held")
    clock.advance(timedelta(minutes=2))
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert [found.name for found in finds.kept()] == before
    assert finds.held().name == "a brass button"
    assert not [text for text in feed(conn) if text.startswith("let a pebble 5 go")]
