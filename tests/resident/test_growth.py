from datetime import timedelta

import pytest
from measuring import START, SWEEP, TINKER, measure

from hearth import storage
from hearth.resident.growth import Growth, Snapshot
from hearth.town.moves import Activity


@pytest.fixture
def growth(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Growth(conn)
    conn.close()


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
