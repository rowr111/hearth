from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.resident.growth import (
    MAX_BELIEFS,
    MIN_EVIDENCE,
    Growth,
    ProposedBelief,
    Snapshot,
)
from hearth.town.moves import Activity

START = datetime(2026, 11, 27, 9, tzinfo=UTC)

TINKER = Activity(
    "tinker at the workbench",
    "tinkering at the workbench",
    45,
    frozenset(),
    {"expression": 0.4},
    skill="tinkering",
)
SWEEP = Activity("sweep the floor", "sweeping the floor", 20, frozenset(), {})


@pytest.fixture
def growth(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Growth(conn)
    conn.close()


def measure(growth, activity, change, times=1, at=START):
    """Record `times` goes that each left mood `change` above doing nothing."""
    for number in range(times):
        started = at + timedelta(minutes=number)
        before = Snapshot(activity.label, started, 0.5, {"expression": 0.6})
        growth.record(started, activity, before, 0.5 + change, {"expression": 0.2}, 0.5)


def test_measurements_add_up_to_stats(growth):
    measure(growth, TINKER, +0.1, times=3)
    measure(growth, TINKER, -0.05)
    [stats] = growth.stats()
    assert stats.activity == "tinker at the workbench"
    assert stats.goes == 4
    assert stats.lifted == 3
    assert stats.lowered == 1
    assert stats.mean_mood_change == pytest.approx((0.3 - 0.05) / 4)


def test_practice_counts_come_from_crafts_only(growth):
    measure(growth, TINKER, 0.1, times=5)
    measure(growth, SWEEP, 0.1, times=2)
    assert growth.practice() == {"tinkering": 5}


def test_a_belief_needs_enough_agreeing_measurements(growth):
    measure(growth, TINKER, +0.1, times=MIN_EVIDENCE - 1)
    assert not growth.borne_out(TINKER.label, "lifts")
    measure(growth, TINKER, +0.1)
    assert growth.borne_out(TINKER.label, "lifts")
    assert not growth.borne_out(TINKER.label, "lowers")


def test_only_borne_out_beliefs_are_kept(growth):
    measure(growth, TINKER, +0.1, times=4)
    measure(growth, SWEEP, -0.1, times=4)
    new = growth.replace_beliefs(
        [
            ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts"),
            ProposedBelief("Tinkering wears me out.", TINKER.label, "lowers"),
            ProposedBelief("Sweeping lifts me.", SWEEP.label, "lifts"),
            ProposedBelief("Juggling lifts me.", "juggle", "lifts"),
        ],
        START,
    )
    assert [(b.text, b.evidence) for b in new] == [("Tinkering lifts me.", 4)]
    assert [b.text for b in growth.beliefs()] == ["Tinkering lifts me."]


def test_beliefs_are_reworded_dropped_and_added_overnight(growth):
    measure(growth, TINKER, +0.1, times=4)
    measure(growth, SWEEP, -0.1, times=4)
    growth.replace_beliefs(
        [ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts")], START
    )

    later = START + timedelta(days=1)
    new = growth.replace_beliefs(
        [
            ProposedBelief("The workbench always cheers me.", TINKER.label, "lifts"),
            ProposedBelief("Sweeping gets me down.", SWEEP.label, "lowers"),
        ],
        later,
    )
    assert [b.text for b in new] == ["Sweeping gets me down."]
    assert [b.text for b in growth.beliefs()] == [
        "The workbench always cheers me.",
        "Sweeping gets me down.",
    ]
    # In words alone, as the mind is given them, without counting the evidence.
    assert growth.belief_texts() == [b.text for b in growth.beliefs()]

    growth.replace_beliefs([], later + timedelta(days=1))
    assert growth.beliefs() == []
    assert growth.belief_texts() == []


def test_a_belief_the_measurements_stop_bearing_out_is_dropped(growth):
    measure(growth, TINKER, +0.1, times=3)
    growth.replace_beliefs(
        [ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts")], START
    )
    measure(growth, TINKER, -0.2, times=5, at=START + timedelta(hours=1))
    growth.replace_beliefs(
        [ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts")], START
    )
    assert growth.beliefs() == []


def test_beliefs_stay_few_and_short(growth):
    activities = [
        Activity(f"do thing {number}", f"doing thing {number}", 10, frozenset(), {})
        for number in range(MAX_BELIEFS + 3)
    ]
    for activity in activities:
        measure(growth, activity, +0.1, times=MIN_EVIDENCE)
    proposed = [
        ProposedBelief(f"Thing {n} lifts me.", a.label, "lifts")
        for n, a in enumerate(activities)
    ]
    proposed.insert(0, ProposedBelief("x" * 500, activities[0].label, "lifts"))
    growth.replace_beliefs(proposed, START)
    beliefs = growth.beliefs()
    assert len(beliefs) == MAX_BELIEFS
    assert all(len(b.text) < 500 for b in beliefs)


def took(growth, activity, start, minutes):
    """Record one go that took `minutes`, from `start`."""
    before = Snapshot(activity.label, start, 0.5, {})
    growth.record(start + timedelta(minutes=minutes), activity, before, 0.5, {}, 0.5)


def test_time_spent_adds_up_each_activity_s_goes_in_a_span(growth):
    took(growth, TINKER, START, 45)
    took(growth, TINKER, START + timedelta(hours=1), 45)
    took(growth, SWEEP, START + timedelta(hours=2), 20)
    took(growth, TINKER, START + timedelta(days=1), 45)  # outside the span
    spent = growth.time_spent(START, START + timedelta(hours=12))
    assert spent == {
        TINKER.label: timedelta(minutes=90),
        SWEEP.label: timedelta(minutes=20),
    }


def test_an_unusual_effect_is_known_once_enough_goes_are_measured(growth):
    measure(growth, SWEEP, -0.01, times=49)
    assert growth.unusual_effect(0.02, 50, 200) is None
    measure(growth, TINKER, 0.3)
    assert growth.unusual_effect(0.02, 50, 200) == pytest.approx(0.3)


def test_an_unusual_effect_leaves_out_what_it_is_told_to(growth):
    nap = Activity("take a nap", "napping", 45, frozenset(), {})
    measure(growth, SWEEP, 0.01, times=49)
    measure(growth, TINKER, 0.3)
    measure(growth, nap, 0.5, times=10)
    assert growth.unusual_effect(0.02, 50, 200) == pytest.approx(0.5)
    assert growth.unusual_effect(0.02, 50, 200, {nap.label}) == pytest.approx(0.3)


def test_an_unusual_effect_is_judged_against_the_latest_goes_only(growth):
    measure(growth, TINKER, 0.3, times=3)
    measure(growth, SWEEP, 0.01, times=60)
    assert growth.unusual_effect(0.02, 50, 100) == pytest.approx(0.3)
    assert growth.unusual_effect(0.02, 50, 60) == pytest.approx(0.01)


def test_each_activity_s_lift_in_a_span_is_its_mean_against_doing_nothing(growth):
    measure(growth, TINKER, 0.1)
    measure(growth, TINKER, 0.04, at=START + timedelta(hours=1))
    measure(growth, SWEEP, -0.02, at=START + timedelta(hours=2))
    measure(growth, SWEEP, 0.5, at=START + timedelta(days=1))
    lifts = growth.lifts(START, START + timedelta(hours=12))
    assert lifts == {
        TINKER.label: pytest.approx(0.07),
        SWEEP.label: pytest.approx(-0.02),
    }
    assert growth.lifts(START - timedelta(days=1), START) == {}


def test_a_need_s_mean_level_in_a_span_comes_from_after_each_activity(growth):
    measure(growth, TINKER, 0.1)
    assert growth.mean_need("expression", START, START + timedelta(hours=1)) == (
        pytest.approx(0.2)
    )
    assert growth.mean_need("rest", START, START + timedelta(hours=1)) is None
    assert growth.mean_need("expression", START - timedelta(days=1), START) is None
