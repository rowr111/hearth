from datetime import timedelta

import pytest
from loop_town import AFTERNOON, TOWN, Prefer, feed, live, local, make_loop

from hearth import storage
from hearth.loop import Loop
from hearth.loop.life import STALE_EASE
from hearth.resident.growth import Growth, Snapshot
from hearth.resident.needs import NIGHT_RISES
from hearth.situation import ENOUGH_IN_A_ROW
from hearth.town.clock import ManualClock

# --- How its needs move -----------------------------------------------------------


def test_staying_up_at_night_tires_it_faster_than_the_afternoon(tmp_path):
    def rest_after_an_hour(start):
        connection = storage.connect(tmp_path / f"{start.hour}.sqlite3")
        clock = ManualClock(start)
        loop = Loop(connection, TOWN, clock, Prefer("tidy the den"))
        loop.world.state.location = "home"
        live(loop, clock, hours=1)
        level = loop.needs.levels["rest"]
        connection.close()
        return level

    afternoon = rest_after_an_hour(AFTERNOON)
    night = rest_after_an_hour(local(2026, 11, 27, 22))
    assert night == pytest.approx(afternoon + NIGHT_RISES["rest"], abs=0.01)


# --- The repetition guard ---------------------------------------------------------


def test_after_three_goes_in_a_row_it_has_had_enough_until_it_does_something_else(conn):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(conn, clock)
    loop.needs.recent = ["sort the jars of parts"] * 3
    assert loop.world.enough == {"sort the jars of parts"}
    loop.needs.recent.append("tidy the den")
    assert loop.world.enough == frozenset()


def test_the_backstop_refuses_a_fourth_go_in_a_row(conn):
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("tidy the den", "curl up by the lamp"))
    live(loop, clock, hours=2)
    did = [t for t in feed(conn, "did") if t.startswith("finished ")]
    runs = [did[i : i + ENOUGH_IN_A_ROW + 1] for i in range(len(did))]
    assert not any(
        len(run) == ENOUGH_IN_A_ROW + 1 and len(set(run)) == 1 for run in runs
    )
    assert (
        "finished tidying the den" in did and "finished curling up by the lamp" in did
    )


def tinkered_yesterday(conn, hours):
    growth = Growth(conn)
    tinker = next(
        a
        for a in TOWN.places["workshop"].activities
        if a.label == "tinker at the workbench"
    )
    start = AFTERNOON - timedelta(days=1)
    goes = int(hours * 60 // tinker.minutes)
    for go in range(goes):
        began = start + timedelta(minutes=go * tinker.minutes)
        before = Snapshot(tinker.label, began, 0.5, {})
        growth.record(
            began + timedelta(minutes=tinker.minutes), tinker, before, 0.5, {}, 0.5
        )
    return growth


def test_too_much_of_one_thing_yesterday_feels_stale_today(conn):
    growth = tinkered_yesterday(conn, hours=4)
    loop = Loop(
        conn, TOWN, ManualClock(AFTERNOON), Prefer("tidy the den"), growth=growth
    )
    assert (
        "After so much tinkering at the workbench yesterday, it feels stale today."
        in (loop.world.observe().notices)
    )


def test_a_little_of_it_yesterday_is_fine(conn):
    growth = tinkered_yesterday(conn, hours=2)
    loop = Loop(
        conn, TOWN, ManualClock(AFTERNOON), Prefer("tidy the den"), growth=growth
    )
    assert loop.world.stale == frozenset()


def test_a_stale_activity_eases_needs_half_as_much(tmp_path):
    def expression_after_tinkering(path, stale):
        connection = storage.connect(path)
        growth = tinkered_yesterday(connection, hours=4 if stale else 0)
        clock = ManualClock(AFTERNOON)
        loop = Loop(
            connection, TOWN, clock, Prefer("tinker at the workbench"), growth=growth
        )
        loop.world.state.location = "workshop"
        loop.needs.levels["expression"] = 0.9
        live(loop, clock, hours=0.75)
        level = loop.needs.levels["expression"]
        connection.close()
        return level

    fresh = expression_after_tinkering(tmp_path / "fresh.sqlite3", stale=False)
    stale = expression_after_tinkering(tmp_path / "stale.sqlite3", stale=True)
    assert 0.9 - stale == pytest.approx((0.9 - fresh) * STALE_EASE, abs=0.02)
