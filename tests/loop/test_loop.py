import logging
import random
import sqlite3
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest
from fakes import Given
from loop_town import (
    AFTERNOON,
    MORNING,
    TOWN,
    FakeWriter,
    Prefer,
    WaitsThenFails,
    diary_loop,
    feed,
    growth_loop,
    live,
    local,
    make_loop,
)

from hearth import storage
from hearth.backups import Backups
from hearth.config import DataPaths
from hearth.loop.core import REMEMBER_A_DAY, REMEMBER_STRENGTH, SAVE_EVERY
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.growth import Growth, Snapshot
from hearth.resident.needs import Needs
from hearth.state import load_state
from hearth.storage import load_state_value
from hearth.thinking.mind import FELT, Decision, ScriptedMind
from hearth.town.clock import ManualClock, Pace, TownClock
from hearth.town.moves import MAKINGS, NEEDS, READINGS, Activity
from hearth.town.world import World

# --- A day in the life ------------------------------------------------------------


def test_juniper_lives_a_full_day(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=24)

    did = feed(conn, "did")
    assert sum(text.startswith("finished ") for text in did) > 10
    assert any(text.startswith("arrived ") for text in did)
    assert "finished sleeping" in did
    assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] > 10


def test_finishing_does_something_for_all_an_activity_can_read_or_make(conn):
    loop = make_loop(conn, ManualClock(MORNING))
    assert set(loop._readers) == set(READINGS)
    assert set(loop._makers) == set(MAKINGS)


def test_its_life_and_what_it_knows_share_the_run_s_people(conn):
    people = People(conn)
    loop = make_loop(conn, ManualClock(MORNING), people=people)
    assert loop.life.people is people
    assert loop.life.knowledge.records.people is people


def test_juniper_only_ever_picks_moves_on_offer(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock, seed=7)
    live(loop, clock, hours=48)
    assert not [text for text in feed(conn, "did") if text.startswith("could not ")]


def test_feelings_go_in_the_feed_only_when_they_change(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=24)
    felt = feed(conn, "felt")
    assert felt
    assert len(felt) < 24 * 60 / 4  # far fewer than one per tick
    assert all(first != second for first, second in pairwise(felt))


# --- Saving, stopping and restarting ----------------------------------------------


def test_the_state_is_saved_as_it_changes(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    loop.step()
    world, needs = load_state(conn, TOWN)
    assert world == loop.world.state
    assert needs == loop.needs


def test_the_town_s_time_is_saved_for_carrying_on_from_after_a_stop(conn):
    real = ManualClock(MORNING)
    town = TownClock.carry_on(real, 8)
    loop = make_loop(conn, town)
    real.advance(timedelta(minutes=30))
    loop.save()
    saved = load_state_value(conn, "town time")
    assert datetime.fromisoformat(saved["at"]) == town.now()
    assert datetime.fromisoformat(saved["real"]) == real.now()


def test_a_restart_carries_on_where_it_left_off(conn):
    clock = ManualClock(MORNING)
    first = make_loop(conn, clock)
    live(first, clock, hours=3)
    first.save()

    second = make_loop(conn, clock)
    assert second.world.state == first.world.state
    assert second.needs == first.needs


def test_a_restart_catches_up_on_the_time_it_was_stopped(conn):
    clock = ManualClock(MORNING)
    first = make_loop(conn, clock)
    live(first, clock, hours=1)
    first.save()
    entries_before = len(feed(conn))

    clock.advance(timedelta(hours=5))
    second = make_loop(conn, clock)
    second.step()
    assert second.needs.updated_at == clock.now()
    assert len(feed(conn)) > entries_before
    assert second.world.state.underway is not None  # finished up and chose again


def test_saving_now_and_then_keeps_to_real_time_however_fast_the_town(conn):
    real = ManualClock(datetime(2026, 11, 28, 5, tzinfo=UTC))
    clock = TownClock(real, [Pace(real.now(), AFTERNOON, 10.0)])  # ten times as fast
    loop = make_loop(conn, clock, Prefer("take a nap"))
    loop.step()  # chooses a nap, and saves
    saves = []
    loop.save = lambda: saves.append(1)
    for _ in range(10):  # twenty real seconds, over three town minutes of napping
        real.advance(timedelta(seconds=2))
        loop.step()
    assert saves == []
    real.advance(SAVE_EVERY)
    loop.step()
    assert saves == [1]


def test_a_tick_backs_up_the_data_for_the_real_day_not_the_town_s(conn, tmp_path):
    real = ManualClock(local(2026, 12, 7, 9))
    clock = TownClock(real, [Pace(real.now(), AFTERNOON, 10.0)])
    paths = DataPaths(tmp_path)
    loop = make_loop(conn, clock, Prefer("take a nap"), backups=Backups(paths))
    loop.step()
    assert [folder.name for folder in paths.backups.iterdir()] == ["2026-12-07"]


def test_ctrl_c_saves_and_stops(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    ticks = []

    def sleep(seconds):
        ticks.append(seconds)
        clock.advance(timedelta(seconds=seconds))
        if len(ticks) == 3:
            raise KeyboardInterrupt

    loop.run(sleep=sleep)
    world, needs = load_state(conn, TOWN)
    assert world == loop.world.state
    assert needs.updated_at <= clock.now()


def test_nothing_saved_yet_means_a_fresh_start(conn):
    assert load_state(conn, TOWN) == (None, None)
    loop = make_loop(conn, ManualClock(MORNING))
    assert loop.world.place.key == TOWN.start


def test_a_failed_writing_call_while_a_note_arrives_does_not_stop_it(conn, tmp_path):
    writer = WaitsThenFails(conn, tmp_path / "hearth.sqlite3")
    loop, clock, _ = diary_loop(conn, tmp_path, writer)
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert "sat with the diary but found no words" in feed(conn, "did")
    assert Letters(conn).unread()


def test_stopping_in_the_middle_of_a_writing_call_still_saves(conn, tmp_path):
    writer = WaitsThenFails(conn, tmp_path / "hearth.sqlite3", then=KeyboardInterrupt)
    loop, clock, _ = diary_loop(conn, tmp_path, writer)
    loop.step()

    def sleep(seconds):
        clock.advance(timedelta(minutes=10))  # the diary is finished next tick

    loop.run(sleep=sleep)
    world, _ = load_state(conn, TOWN)
    assert world == loop.world.state


def busy_error(tmp_path):
    """A real "database is locked", as when another connection holds the database
    past the busy timeout."""
    path = tmp_path / "busy.sqlite3"
    holder = sqlite3.connect(path)
    other = sqlite3.connect(path, timeout=0)
    try:
        holder.execute("CREATE TABLE t (x)")
        holder.commit()
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError) as caught:
            other.execute("INSERT INTO t VALUES (1)")
        return caught.value
    finally:
        holder.rollback()
        holder.close()
        other.close()


def test_a_tick_that_finds_the_database_locked_is_logged_and_it_carries_on(
    conn, tmp_path, caplog
):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    error, ticks, step = busy_error(tmp_path), [], loop.step

    def flaky_step():
        ticks.append(clock.now())
        if len(ticks) == 1:
            raise error
        step()

    def sleep(seconds):
        clock.advance(timedelta(seconds=seconds))
        if len(ticks) == 2:
            raise KeyboardInterrupt

    loop.step = flaky_step
    with caplog.at_level(logging.WARNING, logger="hearth.loop"):
        loop.run(sleep=sleep)
    assert len(ticks) == 2
    assert "The database was locked; carrying on" in caplog.text
    assert loop.world.state.underway is not None  # the second tick chose


def test_any_other_database_error_still_stops_it(conn):
    loop = make_loop(conn, ManualClock(MORNING))

    def broken_step():
        conn.execute("SELECT * FROM no_such_table")

    loop.step = broken_step
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        loop.run(sleep=lambda seconds: None)


def test_a_diary_entry_under_way_survives_a_restart(conn, tmp_path):
    loop, clock, _ = diary_loop(conn, tmp_path, FakeWriter())
    loop.step()
    loop.save()
    again = make_loop(conn, clock)
    assert again.world.state.underway.move.writes == "diary"


# --- The scripted mind ------------------------------------------------------------


def needs_with(at, base=0.1, **levels):
    return Needs(levels={need: levels.get(need, base) for need in NEEDS}, updated_at=at)


def test_the_scripted_mind_eases_the_strongest_need_here():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, rest=0.9)
    )
    assert decision.moves == ("take a nap",)
    assert decision.because == "I feel very tired, so I'll take a nap."
    assert decision.made_by == "scripted"


def test_the_scripted_mind_does_not_overstate_weak_needs():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(world, needs_with(AFTERNOON))
    assert decision.consider == "Nothing in particular calls to me."
    assert decision.because.endswith(" and see what turns up.")


def test_needs_it_barely_feels_do_not_pull_the_scripted_mind():
    world = World(TOWN, ManualClock(AFTERNOON))
    barely_tired = needs_with(AFTERNOON, rest=FELT - 0.05)
    picks = {
        ScriptedMind(random.Random(seed)).decide(world, barely_tired).moves[0]
        for seed in range(30)
    }
    assert len(picks) > 3  # nothing calls, so it picks all sorts, not just naps
    tired = needs_with(AFTERNOON, rest=0.7)
    decision = ScriptedMind(random.Random(1)).decide(world, tired)
    assert decision.moves == ("take a nap",)
    assert decision.because == "I feel quite tired, so I'll take a nap."


def test_the_scripted_mind_walks_next_door_for_what_it_needs():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, expression=0.9)
    )
    assert decision.moves == ("go to the workshop", "tinker at the workbench")


WHITTLE = Activity(
    "practice whittling", "whittling", 30, frozenset(), {"expression": 0.9}
)


def test_the_scripted_mind_walks_off_to_practice_a_craft_of_its_own():
    world = World(
        TOWN,
        ManualClock(AFTERNOON),
        circumstances=Given(
            extras_at=lambda key: (WHITTLE,) if key == "workshop" else ()
        ),
    )
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, expression=0.9)
    )
    assert decision.moves == ("go to the workshop", "practice whittling")


def test_the_scripted_mind_does_not_walk_off_to_what_it_has_had_enough_of():
    world = World(
        TOWN,
        ManualClock(AFTERNOON),
        circumstances=Given(enough_now=frozenset({"tinker at the workbench"})),
    )
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, expression=0.9)
    )
    assert "tinker at the workbench" not in decision.moves


def test_the_scripted_mind_avoids_what_it_just_did():
    world = World(TOWN, ManualClock(AFTERNOON))
    needs = needs_with(AFTERNOON, rest=0.6, quiet=0.6)
    needs.recent = ["take a nap", "take a nap"]
    decision = ScriptedMind(random.Random(1)).decide(world, needs)
    assert decision.moves != ("take a nap",)


@pytest.mark.parametrize("moves", [(), ("a", "b", "c", "d")])
def test_a_decision_has_one_to_three_moves(moves):
    with pytest.raises(ValueError):
        Decision(consider="", moves=moves, because="")


# --- Its thoughts -----------------------------------------------------------------


class Thinks:
    """A mind that reads the database while it thinks, as a model's mind does, then
    chooses `label`; `meanwhile` happens while it thinks."""

    def __init__(self, conn, label, meanwhile=lambda: None):
        self.conn = conn
        self.label = label
        self.meanwhile = meanwhile

    def decide(self, world, needs):
        self.conn.execute("SELECT name FROM state").fetchall()  # a read, left open
        self.meanwhile()
        return Decision(
            consider="A nap sounds lovely.",
            moves=(self.label,),
            because="I'm sleepy.",
            made_by="claude",
        )


def test_every_choice_keeps_the_thought_behind_it_and_which_mind_made_it(conn):
    loop = make_loop(conn, ManualClock(AFTERNOON), Thinks(conn, "take a nap"))
    loop.step()
    assert Thoughts(conn).latest(5) == [
        Thought(
            at=AFTERNOON,
            place="home",
            consider="A nap sounds lovely.",
            moves=("take a nap",),
            because="I'm sleepy.",
            made_by="claude",
        )
    ]


def test_the_scripted_mind_s_thoughts_are_kept_as_its_own(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=3)
    thoughts = Thoughts(conn).latest(100)
    assert len(thoughts) > 1
    assert {thought.made_by for thought in thoughts} == {"scripted"}
    assert thoughts[0].because == loop.last_decision.because


def test_a_note_left_while_the_mind_thinks_does_not_stop_the_loop(conn, tmp_path):
    def leave_a_note():
        page = storage.connect(tmp_path / "hearth.sqlite3")  # the note page's
        try:
            Letters(page).leave(KEEPER, AFTERNOON, "Hello from the page!")
        finally:
            page.close()

    mind = Thinks(conn, "take a nap", meanwhile=leave_a_note)
    loop = make_loop(conn, ManualClock(AFTERNOON), mind)
    loop.step()
    assert len(Thoughts(conn).latest(5)) == 1
    assert Letters(conn).unread()


# --- Measurements -----------------------------------------------------------------


def test_finishing_an_activity_measures_it(conn):
    clock = ManualClock(AFTERNOON)
    loop = growth_loop(
        conn, clock, Prefer("tinker at the workbench", "go to the workshop")
    )
    loop.step()  # walks to the workshop
    clock.advance(timedelta(minutes=3))
    loop.step()  # starts tinkering
    clock.advance(timedelta(minutes=45))
    loop.step()

    [stats] = [
        s for s in loop.life.growth.stats() if s.activity == "tinker at the workbench"
    ]
    assert stats.goes == 1
    assert loop.life.growth.practice() == {"tinkering": 1}


def test_a_measurement_under_way_survives_a_restart(conn):
    clock = ManualClock(AFTERNOON)
    first = growth_loop(conn, clock, Prefer("take a nap"))
    first.step()
    first.save()
    clock.advance(timedelta(minutes=45))
    second = growth_loop(conn, clock, Prefer("tidy the den"))
    second.step()
    assert [s.activity for s in second.life.growth.stats()] == ["take a nap"]


def test_a_night_s_sleep_measures_as_better_than_staying_up(conn):
    night = datetime(2026, 11, 27, 22).astimezone()
    clock = ManualClock(night)
    loop = growth_loop(conn, clock, Prefer("sleep"))
    loop.needs.levels.update({"rest": 0.8, "curiosity": 0.5})
    loop.step()
    clock.advance(timedelta(hours=8))
    loop.step()
    [sleep] = [s for s in loop.life.growth.stats() if s.activity == "sleep"]
    assert sleep.lifted == 1
    assert sleep.mean_mood_change > 0


def test_a_long_activity_is_not_blamed_for_needs_that_rise_anyway(conn):
    clock = ManualClock(AFTERNOON)
    loop = growth_loop(
        conn, clock, Prefer("tinker at the workbench", "go to the workshop")
    )
    loop.needs.levels.update({"expression": 0.7, "curiosity": 0.6})
    loop.step()
    clock.advance(timedelta(minutes=3))
    loop.step()
    clock.advance(timedelta(minutes=45))
    loop.step()
    [tinker] = [
        s for s in loop.life.growth.stats() if s.activity == "tinker at the workbench"
    ]
    assert tinker.lifted == 1


# --- What it remembers ------------------------------------------------------------


def test_its_memories_keep_how_it_felt(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=2)
    moods = [row["mood"] for row in conn.execute("SELECT mood FROM memories")]
    assert moods
    assert all(mood is not None and 0 <= mood <= 1 for mood in moods)


# --- Remember this, and looking back ----------------------------------------------


class Remembering:
    """A mind that always tidies and always asks to remember something."""

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        move = "tidy the den" if "tidy the den" in offered else offered[0]
        return Decision(
            consider="", moves=(move,), because="", remember="the den, tidy"
        )


def test_a_moment_the_mind_asks_to_remember_is_kept_but_only_so_often(conn):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(conn, clock, Remembering())
    live(loop, clock, hours=3)
    asked = [t for t in feed(conn, "noticed") if t.startswith("wanted to remember")]
    assert asked == ['wanted to remember: "the den, tidy"'] * REMEMBER_A_DAY
    [(strength,)] = conn.execute(
        "SELECT strength FROM memories WHERE text = 'the den, tidy'"
    ).fetchall()
    assert strength >= REMEMBER_STRENGTH * 0.9


def seed_goes(growth, change):
    """Measure 60 goes, each leaving mood `change` above doing nothing."""
    for label in ("sort the jars of parts", "water the herbs", "skip stones"):
        activity = Activity(label, label, 20, frozenset(), {})
        for go in range(20):
            began = AFTERNOON - timedelta(days=3, hours=go)
            before = Snapshot(label, began, 0.5, {})
            growth.record(
                began + timedelta(minutes=20), activity, before, 0.5 + change, {}, 0.5
            )


def test_an_activity_far_from_the_usual_is_looked_back_on(conn):
    growth = Growth(conn)
    seed_goes(growth, 0.0001)
    clock = ManualClock(AFTERNOON)
    loop = make_loop(conn, clock, Prefer("tidy the den"), growth=growth)
    loop.needs.levels["quiet"] = 0.9
    live(loop, clock, hours=0.5)
    assert "felt much better after tidying the den" in feed(conn, "noticed")


def test_a_go_like_most_others_is_not_looked_back_on(conn):
    growth = Growth(conn)
    seed_goes(growth, 0.5)
    clock = ManualClock(AFTERNOON)
    loop = make_loop(conn, clock, Prefer("tidy the den"), growth=growth)
    loop.needs.levels["quiet"] = 0.9
    live(loop, clock, hours=0.5)
    assert not [t for t in feed(conn, "noticed") if t.startswith("felt ")]


def test_until_enough_goes_are_measured_nothing_is_looked_back_on(conn):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(conn, clock, Prefer("tidy the den"), growth=Growth(conn))
    loop.needs.levels["quiet"] = 0.9
    live(loop, clock, hours=0.5)
    assert not [t for t in feed(conn, "noticed") if t.startswith("felt ")]
