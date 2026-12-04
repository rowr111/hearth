"""What the resident believes (see resident.beliefs): only what its measurements bear
out, and only a few beliefs, each kept short."""

from datetime import timedelta

import pytest
from measuring import START, SWEEP, TINKER, measure

from hearth.resident.beliefs import MAX_BELIEFS, MIN_EVIDENCE, Beliefs, ProposedBelief
from hearth.town.moves import Activity


@pytest.fixture
def beliefs(conn):
    return Beliefs(conn)


def test_a_belief_needs_enough_agreeing_measurements(beliefs):
    measure(beliefs.growth, TINKER, +0.1, times=MIN_EVIDENCE - 1)
    assert not beliefs.borne_out(TINKER.label, "lifts")
    measure(beliefs.growth, TINKER, +0.1)
    assert beliefs.borne_out(TINKER.label, "lifts")
    assert not beliefs.borne_out(TINKER.label, "lowers")


def test_only_borne_out_beliefs_are_kept(beliefs):
    measure(beliefs.growth, TINKER, +0.1, times=4)
    measure(beliefs.growth, SWEEP, -0.1, times=4)
    new = beliefs.replace(
        [
            ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts"),
            ProposedBelief("Tinkering wears me out.", TINKER.label, "lowers"),
            ProposedBelief("Sweeping lifts me.", SWEEP.label, "lifts"),
            ProposedBelief("Juggling lifts me.", "juggle", "lifts"),
        ],
        START,
    )
    assert [(b.text, b.evidence) for b in new] == [("Tinkering lifts me.", 4)]
    assert [b.text for b in beliefs.held()] == ["Tinkering lifts me."]


def test_beliefs_are_reworded_dropped_and_added_overnight(beliefs):
    measure(beliefs.growth, TINKER, +0.1, times=4)
    measure(beliefs.growth, SWEEP, -0.1, times=4)
    beliefs.replace(
        [ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts")], START
    )

    later = START + timedelta(days=1)
    new = beliefs.replace(
        [
            ProposedBelief("The workbench always cheers me.", TINKER.label, "lifts"),
            ProposedBelief("Sweeping gets me down.", SWEEP.label, "lowers"),
        ],
        later,
    )
    assert [b.text for b in new] == ["Sweeping gets me down."]
    assert [b.text for b in beliefs.held()] == [
        "The workbench always cheers me.",
        "Sweeping gets me down.",
    ]
    # In words alone, as the mind is given them, without counting the evidence.
    assert beliefs.texts() == [b.text for b in beliefs.held()]

    beliefs.replace([], later + timedelta(days=1))
    assert beliefs.held() == []
    assert beliefs.texts() == []


def test_a_belief_the_measurements_stop_bearing_out_is_dropped(beliefs):
    measure(beliefs.growth, TINKER, +0.1, times=3)
    beliefs.replace(
        [ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts")], START
    )
    measure(beliefs.growth, TINKER, -0.2, times=5, at=START + timedelta(hours=1))
    beliefs.replace(
        [ProposedBelief("Tinkering lifts me.", TINKER.label, "lifts")], START
    )
    assert beliefs.held() == []


def test_beliefs_stay_few_and_short(beliefs):
    activities = [
        Activity(f"do thing {number}", f"doing thing {number}", 10, frozenset(), {})
        for number in range(MAX_BELIEFS + 3)
    ]
    for activity in activities:
        measure(beliefs.growth, activity, +0.1, times=MIN_EVIDENCE)
    proposed = [
        ProposedBelief(f"Thing {n} lifts me.", a.label, "lifts")
        for n, a in enumerate(activities)
    ]
    proposed.insert(0, ProposedBelief("x" * 500, activities[0].label, "lifts"))
    beliefs.replace(proposed, START)
    held = beliefs.held()
    assert len(held) == MAX_BELIEFS
    assert all(len(b.text) < 500 for b in held)
