import random
from datetime import datetime, timedelta

import pytest

from hearth.config import PROJECT_ROOT
from hearth.town.happenings import (
    MAX_NEEDS,
    MEAN_GAP,
    MEMORY,
    MIN_GAP,
    SIZES,
    Happening,
    HappeningsError,
    load_happenings,
    made_up,
    next_moment,
    parse_happenings,
    pick_listed,
    too_close,
)
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
NOON = datetime(2026, 11, 28, 12).astimezone()

OWL = {
    "text": "an owl hooted outside",
    "weight": 0.5,
    "changes": {"rest": 0.1},
    "where": ["home"],
    "when": ["night"],
    "asleep": True,
    "memory": 0.5,
}


def test_the_real_happenings_are_valid_and_mostly_small():
    happenings = load_happenings(PROJECT_ROOT / "content" / "happenings.toml", TOWN)
    assert len(happenings) >= 10
    assert all(h.weight > 0 for h in happenings)
    assert all(-0.2 <= c <= 0.2 for h in happenings for c in h.changes.values())


def test_a_happening_is_read_in_full():
    [owl] = parse_happenings({"happenings": [OWL]}, TOWN)
    assert owl == Happening(
        "an owl hooted outside",
        {"rest": 0.1},
        memory=0.5,
        weight=0.5,
        where=frozenset({"home"}),
        when=frozenset({"night"}),
        asleep=True,
    )


def broken(**change):
    return {"happenings": [OWL | change]}


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"happenings": {}}, "must be a list"),
        (broken(text=" "), "'text'"),
        (broken(weight=0), "'weight'"),
        (broken(weight=True), "'weight'"),
        (broken(changes={}), "'changes'"),
        (broken(changes={"hunger": 0.1}), "'hunger' is not a need"),
        (broken(changes={"rest": 2}), "from -1 to 1"),
        (broken(where=["the moon"]), "'where'"),
        (broken(when=["teatime"]), "'when'"),
        (broken(asleep="yes"), "'asleep'"),
        (broken(memory=-0.1), "'memory'"),
        ({"happenings": [OWL, OWL]}, "listed twice"),
    ],
)
def test_mistakes_are_reported(data, problem):
    with pytest.raises(HappeningsError, match=problem):
        parse_happenings(data, TOWN)


def test_a_list_that_still_says_chance_is_refused():
    old = {k: v for k, v in OWL.items() if k != "weight"} | {"chance": 0.5}
    with pytest.raises(HappeningsError, match="'weight'"):
        parse_happenings({"happenings": [old]}, TOWN)


# --- When ---------------------------------------------------------------------------


def test_the_next_happening_comes_at_a_random_moment_never_too_soon():
    rng = random.Random(3)
    gaps = [next_moment(NOON, rng) - NOON for _ in range(4000)]
    assert min(gaps) >= MIN_GAP
    mean = sum(gaps, timedelta()) / len(gaps)
    assert mean.total_seconds() == pytest.approx(MEAN_GAP.total_seconds(), rel=0.05)
    # Not on the hour: the minutes fall anywhere.
    assert len({(NOON + gap).minute for gap in gaps}) > 50


# --- Not again ----------------------------------------------------------------------


def test_a_recent_happening_or_one_much_like_it_is_too_close():
    recent = ["a jar of screws tipped over and scattered across the floor"]
    assert too_close(recent[0], recent)
    assert too_close("a jar of screws tipped over", recent)
    assert not too_close("a robin sang on the mossy wall", recent)
    assert not too_close("a robin sang on the mossy wall", [])


# --- From the list ------------------------------------------------------------------


def happening(text, weight=1.0, **fields):
    return Happening(text, {"quiet": 0.1}, weight=weight, **fields)


def test_only_what_could_happen_here_and_now_is_picked():
    owl = happening(
        "an owl", where=frozenset({"home"}), when=frozenset({"night"}), asleep=True
    )
    rng = random.Random(1)
    assert pick_listed([owl], "home", "night", True, (), rng) == owl
    assert pick_listed([owl], "garden", "night", True, (), rng) is None
    assert pick_listed([owl], "home", "afternoon", True, (), rng) is None
    assert pick_listed([owl], "home", "night", False, (), rng) is None


def test_anywhere_any_time_asleep_or_awake_when_left_open():
    sneeze = happening("a sneeze")
    rng = random.Random(1)
    assert pick_listed([sneeze], "stream", "afternoon", False, (), rng) == sneeze
    assert pick_listed([sneeze], "home", "night", True, (), rng) == sneeze


def test_one_is_picked_by_weight_and_never_a_recent_one():
    often, rarely = happening("a robin sang", 9.0), happening("a fish leapt", 1.0)
    rng = random.Random(5)
    picked = [
        pick_listed([often, rarely], "home", "afternoon", False, (), rng).text
        for _ in range(2000)
    ]
    assert picked.count("a robin sang") / len(picked) == pytest.approx(0.9, abs=0.03)
    again = pick_listed(
        [often, rarely], "home", "afternoon", False, ["a robin sang"], rng
    )
    assert again == rarely
    assert (
        pick_listed([often], "home", "afternoon", False, ["a robin sang"], rng) is None
    )


# --- Made up ------------------------------------------------------------------------


def test_a_made_up_happening_moves_needs_only_by_the_set_sizes():
    made = made_up(
        "a fox ran past the shed", {"curiosity": False, "quiet": True}, "small", True
    )
    small = SIZES["small"]
    assert made.changes == {"curiosity": -small, "quiet": small}
    assert made.memory == MEMORY
    plain = made_up("a leaf fell", {"novelty": False}, "noticeable", False)
    assert plain.changes == {"novelty": -SIZES["noticeable"]}
    assert plain.memory is None


@pytest.mark.parametrize(
    "needs",
    [
        {},
        {"rest": True, "quiet": True, "novelty": True},
        {"hunger": True},
    ],
)
def test_a_made_up_happening_moves_one_or_two_real_needs(needs):
    assert MAX_NEEDS == 2
    with pytest.raises(ValueError, match="needs"):
        made_up("a leaf fell", needs, "small", False)
