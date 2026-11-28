import random
from datetime import datetime

import pytest

from hearth.config import PROJECT_ROOT
from hearth.town.happenings import (
    Happening,
    HappeningsError,
    load_happenings,
    parse_happenings,
    pick,
)
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
NIGHT = datetime(2026, 11, 28, 23)
NOON = datetime(2026, 11, 28, 12)

OWL = {
    "text": "an owl hooted outside",
    "chance": 0.5,
    "changes": {"rest": 0.1},
    "where": ["home"],
    "when": ["night"],
    "asleep": True,
    "memory": 0.5,
}


def test_the_real_happenings_are_valid_and_mostly_small():
    happenings = load_happenings(PROJECT_ROOT / "content" / "happenings.toml", TOWN)
    assert len(happenings) >= 10
    assert all(0 < h.chance <= 0.1 for h in happenings)
    assert all(-0.2 <= c <= 0.2 for h in happenings for c in h.changes.values())


def test_a_happening_is_read_in_full():
    [owl] = parse_happenings({"happenings": [OWL]}, TOWN)
    assert owl == Happening(
        "an owl hooted outside",
        0.5,
        {"rest": 0.1},
        frozenset({"home"}),
        frozenset({"night"}),
        True,
        0.5,
    )


def broken(**change):
    return {"happenings": [OWL | change]}


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"happenings": {}}, "must be a list"),
        (broken(text=" "), "'text'"),
        (broken(chance=1.5), "'chance'"),
        (broken(chance=True), "'chance'"),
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


def happening(text, chance=1.0, **fields):
    return Happening(text, chance, {"quiet": 0.1}, **fields)


def test_only_what_could_happen_here_and_now_happens():
    owl = happening(
        "an owl", where=frozenset({"home"}), when=frozenset({"night"}), asleep=True
    )
    rng = random.Random(1)
    assert pick([owl], "home", NIGHT, True, rng) == owl
    assert pick([owl], "garden", NIGHT, True, rng) is None
    assert pick([owl], "home", NOON, True, rng) is None
    assert pick([owl], "home", NIGHT, False, rng) is None


def test_anywhere_any_time_asleep_or_awake_when_left_open():
    sneeze = happening("a sneeze")
    rng = random.Random(1)
    assert pick([sneeze], "stream", NOON, False, rng) == sneeze
    assert pick([sneeze], "home", NIGHT, True, rng) == sneeze


def test_at_most_one_happens_and_only_by_its_chance():
    never = happening("never", chance=0.0)
    assert pick([never], "home", NOON, False, random.Random(1)) is None
    both = [happening("one"), happening("two")]
    picked = {
        pick(both, "home", NOON, False, random.Random(seed)).text for seed in range(20)
    }
    assert picked == {"one", "two"}


def test_a_happening_s_chance_is_about_how_often_it_happens():
    sometimes = happening("sometimes", chance=0.25)
    rng = random.Random(7)
    hours = 4000
    happened = sum(
        pick([sometimes], "home", NOON, False, rng) is not None for _ in range(hours)
    )
    assert happened / hours == pytest.approx(0.25, abs=0.03)
