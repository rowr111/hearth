from dataclasses import replace

import pytest

from hearth.config import PROJECT_ROOT
from hearth.site.townwords import (
    TownWordsError,
    english_words,
    load_town_words,
    town_wording_files,
)
from hearth.town.finds import FINDS_FILE, Find, load_finds
from hearth.town.moves import Go
from hearth.town.world import load_town, parse_town

TOWN = parse_town(
    {
        "start": "den",
        "places": {
            "den": {
                "name": "the den",
                "where": "in the den",
                "description": "Snug.",
                "exits": {"pond": 3},
                "activities": [{"label": "nap", "doing": "napping", "minutes": 30}],
            },
            "pond": {
                "name": "the pond",
                "where": "by the pond",
                "go": "go down to the pond",
                "going": "wandering down to the pond",
                "description": "Wet.",
                "exits": {"den": 3},
                "activities": [{"label": "paddle", "doing": "paddling", "minutes": 20}],
            },
        },
        "anywhere": [{"label": "hum", "doing": "humming", "minutes": 5}],
    }
)
FINDS = [Find("a pebble", "pond", "object", "a smooth pebble")]
# The other language's file, in plain letters: what is tried here is how it is read.
JA = """
[places.den]
name = "su"
where = "su"
go = "su ni kaeru"
going = "su ni kaette imasu"

[places.pond]
name = "ike"
where = "ike"
go = "ike e iku"
going = "ike e aruite imasu"

[activities]
"nap" = { label = "hirune suru", doing = "hirune shite imasu" }
"paddle" = { label = "mizu de asobu", doing = "mizu de asonde imasu" }
"hum" = { label = "hanauta", doing = "hanauta o utatte imasu" }

[finds]
"a pebble" = "koishi"
"""


def words(tmp_path, ja=JA):
    (tmp_path / "ja").mkdir()
    (tmp_path / "ja" / "town.toml").write_text(ja, encoding="utf-8")
    return load_town_words(TOWN, FINDS, tmp_path)


def test_the_real_town_has_its_words_in_every_language():
    town = load_town(PROJECT_ROOT / "content" / "places.toml")
    finds = load_finds(FINDS_FILE, town)
    real = load_town_words(town, finds)
    assert set(real) == {"en", "ja"}
    for language in real.values():
        assert set(language.places) == set(town.places)
        assert set(language.finds) == {find.name for find in finds}
    assert real["en"].where("garden") == "in the garden"
    assert real["ja"].where("garden") != "in the garden"
    assert len(town_wording_files()) == 1


def test_english_is_the_town_s_own_words():
    english = english_words(TOWN, FINDS)
    assert english.places["den"].go == "go to the den"
    assert english.places["den"].going == "walking to the den"
    assert english.places["pond"].go == "go down to the pond"
    assert english.activities["hum"].doing == "humming"
    assert english.find("a pebble") == "a pebble"


def test_a_move_it_chose_is_put_in_the_page_s_language(tmp_path):
    japanese = words(tmp_path)["ja"]
    assert japanese.move("paddle") == "mizu de asobu"
    assert japanese.move("hum") == "hanauta"
    # A walk, by the move that goes to a place.
    assert japanese.move("go down to the pond") == "ike e iku"
    assert japanese.move("go to the den") == "su ni kaeru"
    # One the town does not know (a craft it took up) is left as it is.
    assert japanese.move("practice whittling") == "practice whittling"


def test_what_it_is_doing_is_put_in_the_page_s_language(tmp_path):
    japanese = words(tmp_path)["ja"]
    paddle = TOWN.places["pond"].activities[0]
    assert japanese.doing(paddle) == "mizu de asonde imasu"
    walk = Go("go down to the pond", "wandering down to the pond", 3, "pond")
    assert japanese.doing(walk) == "ike e aruite imasu"
    # A craft's own activity, which the town does not know, as it has it.
    whittle = replace(paddle, label="whittle", doing="whittling")
    assert japanese.doing(whittle) == "whittling"


def test_a_place_or_find_the_town_no_longer_has_is_told_plainly(tmp_path):
    japanese = words(tmp_path)["ja"]
    assert japanese.where("pond") == "ike"
    assert japanese.where("moon") == ""
    assert japanese.find("a pebble") == "koishi"
    assert japanese.find("a lost coin") == "a lost coin"


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda t: t.replace("[places.pond]", "[places.lake]"), r"missing \['pond'\]"),
        (
            lambda t: (
                t + '\n[places.moon]\nname = "t"\nwhere = "t"\ngo = "t"\ngoing = "t"\n'
            ),
            r"unknown \['moon'\]",
        ),
        (lambda t: t.replace('"hum" = ', '"sing" = '), r"missing \['hum'\]"),
        (lambda t: t.replace('going = "ike e aruite imasu"\n', ""), "needs"),
        (lambda t: t.replace('name = "ike"', 'name = "ike"\nsign = "x"'), "needs"),
        (lambda t: t.replace('where = "ike"', 'where = "  "'), "must be some text"),
        (lambda t: t.replace('"a pebble" = "koishi"', '"a pebble" = 3'), "some text"),
        (lambda t: t.replace("[finds]", "[chores]"), r"no \['chores'\]"),
        (lambda t: t.split("[finds]")[0], r"\[finds\] is missing"),
        (lambda t: t + "\nname = ", "Could not read the town's words"),
    ],
)
def test_words_for_the_town_that_cannot_be_used_are_refused(tmp_path, change, problem):
    with pytest.raises(TownWordsError, match=problem):
        words(tmp_path, change(JA))


def test_a_language_without_its_file_is_a_clear_error(tmp_path):
    with pytest.raises(TownWordsError, match=r"Could not read the town's words in"):
        load_town_words(TOWN, FINDS, tmp_path)
