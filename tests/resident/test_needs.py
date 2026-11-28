from datetime import UTC, datetime, timedelta

import pytest

from hearth.config import PROJECT_ROOT
from hearth.resident.needs import (
    AWAKE_FLOORS,
    NEW_RELIEF,
    NIGHT_RISES,
    REPEAT_RISE,
    RISE_PER_HOUR,
    SETTLES_AT,
    SLEEP_RISE_FACTOR,
    Needs,
)
from hearth.town.moves import NEEDS, Activity
from hearth.town.world import load_town

START = datetime(2026, 11, 27, 14, tzinfo=UTC)

TINKER = Activity(
    label="tinker at the workbench",
    doing="tinkering at the workbench",
    minutes=45,
    when=frozenset(),
    satisfies={"expression": 0.4, "curiosity": 0.2},
)


def needs_at(base=0.5, **levels):
    """Needs with every level at `base` unless given."""
    return Needs(
        levels={need: levels.get(need, base) for need in NEEDS}, updated_at=START
    )


def later(**kwargs):
    return START + timedelta(**kwargs)


def test_starting_needs_are_all_in_range():
    needs = Needs.start(START)
    assert set(needs.levels) == set(NEEDS)
    assert all(0 <= level <= 1 for level in needs.levels.values())


def test_needs_rise_with_time():
    needs = needs_at(rest=0.2)
    needs.advance(later(hours=5), activity=None)
    assert needs.levels["rest"] == pytest.approx(0.2 + 5 * RISE_PER_HOUR["rest"])
    assert needs.updated_at == later(hours=5)


def test_needs_never_go_above_one_or_below_zero():
    needs = needs_at(rest=0.95, expression=0.1)
    needs.advance(later(hours=10), activity=None)
    assert needs.levels["rest"] == 1.0
    needs.advance(later(hours=11), activity=TINKER)
    assert needs.levels["expression"] == 0.0


def test_an_activity_eases_its_needs_and_pauses_their_rise():
    needs = needs_at()
    needs.advance(later(minutes=45), activity=TINKER)
    assert needs.levels["expression"] == pytest.approx(0.5 - 0.4)
    assert needs.levels["curiosity"] == pytest.approx(0.5 - 0.2)
    assert needs.levels["rest"] == pytest.approx(0.5 + 0.75 * RISE_PER_HOUR["rest"])


def test_part_of_an_activity_eases_part_of_the_need():
    needs = needs_at()
    needs.advance(later(minutes=15), activity=TINKER)
    assert needs.levels["expression"] == pytest.approx(0.5 - 0.4 / 3)


def test_time_never_runs_backwards():
    needs = needs_at()
    needs.advance(later(hours=1), activity=None)
    before = dict(needs.levels)
    needs.advance(later(minutes=30), activity=None)
    assert needs.levels == before
    assert needs.updated_at == later(hours=1)


def test_a_full_night_of_sleep_restores_rest():
    sleep = next(
        activity
        for activity in load_town(PROJECT_ROOT / "content" / "places.toml")
        .places["home"]
        .activities
        if activity.label == "sleep"
    )
    needs = needs_at(rest=0.9)
    needs.advance(later(minutes=sleep.minutes), activity=sleep)
    assert needs.levels["rest"] == 0.0


def test_doing_something_new_eases_boredom():
    needs = needs_at(novelty=0.5)
    needs.finished(TINKER)
    assert needs.levels["novelty"] == pytest.approx(0.5 - NEW_RELIEF)


def test_repetition_makes_boredom_grow_faster_each_time():
    needs = needs_at(novelty=0.2)
    needs.finished(TINKER)  # new: eases it
    needs.finished(TINKER)  # done once recently
    needs.finished(TINKER)  # done twice recently
    expected = 0.2 - NEW_RELIEF + REPEAT_RISE * 1 + REPEAT_RISE * 2
    assert needs.levels["novelty"] == pytest.approx(expected)


def test_only_recent_activities_count_as_repeats():
    needs = needs_at(novelty=0.5)
    needs.finished(TINKER)
    for number in range(6):
        needs.finished(
            Activity(f"thing {number}", "doing a thing", 10, frozenset(), {})
        )
    needs.levels["novelty"] = 0.5
    needs.finished(TINKER)  # long enough ago to feel new again
    assert needs.levels["novelty"] == pytest.approx(0.5 - NEW_RELIEF)


def test_mood_follows_the_needs():
    assert needs_at(base=0.0).mood == 1.0
    assert needs_at(base=1.0).mood == 0.0
    calm = needs_at(base=0.2)
    one_strong = needs_at(base=0.2, novelty=0.9)
    assert one_strong.mood < calm.mood


def test_feelings_are_described_strongest_first():
    needs = needs_at(base=0.1, novelty=0.85, rest=0.45, curiosity=0.65)
    assert needs.describe() == (
        "You feel very bored, quite curious and a little tired. "
        "On the whole you are a bit low."
    )


def test_feeling_at_ease_when_no_need_is_strong():
    needs = needs_at(base=0.1)
    assert needs.describe() == "You feel at ease. On the whole you are cheerful."


def test_the_strongest_need_comes_first():
    needs = needs_at(base=0.1, company=0.7)
    assert needs.strongest()[0] == "company"


def test_company_rises_slowly():
    needs = needs_at(company=0.2)
    needs.advance(later(minutes=1), activity=None)
    first_minute = needs.levels["company"] - 0.2
    assert first_minute == pytest.approx(
        RISE_PER_HOUR["company"] / 60 * (1 - 0.2 / SETTLES_AT["company"]), rel=0.01
    )
    assert 0 < RISE_PER_HOUR["company"] < RISE_PER_HOUR["rest"]


def test_loneliness_left_to_itself_levels_off():
    needs = needs_at(company=0.2)
    needs.advance(later(days=30), activity=None)
    assert needs.levels["company"] == pytest.approx(SETTLES_AT["company"], abs=0.001)
    assert needs.levels["company"] < SETTLES_AT["company"]


def test_a_long_stretch_comes_out_the_same_as_many_short_ones():
    once, often = needs_at(company=0.1), needs_at(company=0.1)
    once.advance(later(hours=30), activity=None)
    for hour in range(1, 31):
        often.advance(later(hours=hour), activity=None)
    assert once.levels["company"] == pytest.approx(often.levels["company"])


def test_loneliness_above_where_it_levels_off_does_not_rise_on_its_own():
    needs = needs_at(company=0.8)
    needs.advance(later(hours=5), activity=None)
    assert needs.levels["company"] == 0.8


def test_other_needs_still_rise_steadily():
    needs = needs_at(curiosity=0.2)
    needs.advance(later(hours=4), activity=None)
    assert needs.levels["curiosity"] == pytest.approx(
        0.2 + 4 * RISE_PER_HOUR["curiosity"]
    )


def test_other_needs_rise_slowly_while_asleep():
    sleep = Activity(
        "sleep", "sleeping", 480, frozenset({"night"}), {"rest": 1.0}, sleep=True
    )
    needs = needs_at(rest=0.8, curiosity=0.2)
    needs.advance(later(hours=8), activity=sleep)
    assert needs.levels["rest"] == 0.0
    assert needs.levels["curiosity"] == pytest.approx(
        0.2 + 8 * RISE_PER_HOUR["curiosity"] * SLEEP_RISE_FACTOR
    )


def test_a_night_s_sleep_leaves_the_resident_better_off():
    sleep = Activity(
        "sleep", "sleeping", 480, frozenset({"night"}), {"rest": 1.0}, sleep=True
    )
    needs = needs_at(base=0.3, rest=0.8)
    before = needs.mood
    needs.advance(later(hours=8), activity=sleep)
    assert needs.mood > before


# --- Only sleep rests fully -----------------------------------------------------------

SIT = Activity(
    label="sit on the bench and watch",
    doing="sitting on the bench and watching",
    minutes=20,
    when=frozenset(),
    satisfies={"quiet": 0.3, "rest": 0.1},
)
SLEEP = Activity(
    "sleep", "sleeping", 480, frozenset({"night"}), {"rest": 1.0}, sleep=True
)


def test_resting_awake_eases_rest_only_down_to_the_floor():
    needs = needs_at(rest=0.5)
    needs.advance(later(hours=2), SIT)
    assert needs.levels["rest"] == pytest.approx(AWAKE_FLOORS["rest"])
    assert needs.levels["quiet"] == 0.0


def test_resting_awake_does_not_bring_rest_back_up_to_the_floor():
    needs = needs_at(rest=0.1)
    needs.advance(later(minutes=20), SIT)
    assert needs.levels["rest"] == pytest.approx(0.1)


def test_awake_at_night_rest_rises_faster():
    day, night = needs_at(), needs_at()
    day.advance(later(hours=1), None)
    night.advance(later(hours=1), None, night=True)
    assert night.levels["rest"] == pytest.approx(
        day.levels["rest"] + NIGHT_RISES["rest"]
    )
    assert {n: v for n, v in night.levels.items() if n != "rest"} == {
        n: v for n, v in day.levels.items() if n != "rest"
    }


def test_resting_awake_at_night_does_not_ease_rest():
    needs = needs_at(rest=0.5)
    needs.advance(later(minutes=20), SIT, night=True)
    rise = (RISE_PER_HOUR["rest"] + NIGHT_RISES["rest"]) / 3
    assert needs.levels["rest"] == pytest.approx(0.5 + rise)
    assert needs.levels["quiet"] == pytest.approx(0.5 - 0.3)


def test_asleep_the_night_does_not_tire():
    by_day, by_night = needs_at(rest=0.8), needs_at(rest=0.8)
    by_day.advance(later(hours=2), SLEEP)
    by_night.advance(later(hours=2), SLEEP, night=True)
    assert by_night.levels == by_day.levels


# --- Costs, the weather and sudden changes --------------------------------------------

WALK = Activity(
    label="walk along the stream",
    doing="walking along the stream",
    minutes=30,
    when=frozenset(),
    satisfies={"novelty": 0.3},
    costs={"rest": 0.1},
)


def test_an_activity_s_costs_raise_needs_over_its_length():
    needs = needs_at()
    needs.advance(later(minutes=15), WALK)
    halfway = 0.5 + RISE_PER_HOUR["rest"] * 0.25 + 0.1 / 2
    assert needs.levels["rest"] == pytest.approx(halfway)
    assert needs.levels["novelty"] == pytest.approx(0.5 - 0.3 / 2)


def _costly_activities():
    town = load_town(PROJECT_ROOT / "content" / "places.toml")
    found = {
        activity.label: activity
        for place in town.places.values()
        for activity in town.activities_in(place)
        if activity.costs
    }
    return list(found.values())


@pytest.mark.parametrize("activity", _costly_activities(), ids=lambda a: a.label)
def test_a_real_activity_s_cost_is_outweighed_even_with_nothing_to_ease(activity):
    """With the needs it eases all met, and loneliness the strongest need, what it
    keeps from rising still outweighs what it costs."""
    done, idle = needs_at(0.0, company=0.6), needs_at(0.0, company=0.6)
    done.advance(later(minutes=activity.minutes), activity)
    idle.advance(later(minutes=activity.minutes), None)
    assert done.mood > idle.mood


def test_bad_weather_makes_some_needs_rise_faster():
    calm, wet = needs_at(), needs_at()
    calm.advance(later(hours=1), None)
    wet.advance(later(hours=1), None, extra={"quiet": 0.08})
    assert wet.levels["quiet"] == pytest.approx(calm.levels["quiet"] + 0.08)
    assert wet.levels["rest"] == calm.levels["rest"]


def test_a_nudge_changes_needs_at_once_within_their_range():
    needs = needs_at(rest=0.9, quiet=0.05)
    needs.nudge({"rest": 0.15, "quiet": -0.1})
    assert (needs.levels["rest"], needs.levels["quiet"]) == (1.0, 0.0)
    assert needs.updated_at == START
