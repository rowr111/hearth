"""Reading the town's content files, and the checks their entries share."""

import pytest

from hearth.town.content import is_number, load_toml, parts_of_day, text
from hearth.town.world import WorldError, parse_town


class ContentError(Exception):
    pass


def test_a_content_file_is_read_and_a_broken_one_refused(tmp_path):
    good = tmp_path / "good.toml"
    good.write_text('[places.home]\nname = "home"\n', encoding="utf-8")
    assert load_toml(good, ContentError) == {"places": {"home": {"name": "home"}}}
    broken = tmp_path / "broken.toml"
    broken.write_text("[places\n", encoding="utf-8")
    with pytest.raises(ContentError, match="broken.toml is not valid TOML"):
        load_toml(broken, ContentError)


def test_a_missing_content_file_is_refused_in_its_own_words_if_it_has_some(tmp_path):
    missing = tmp_path / "missing.toml"
    with pytest.raises(FileNotFoundError):
        load_toml(missing, ContentError)
    with pytest.raises(ContentError, match="No list here"):
        load_toml(missing, ContentError, missing="No list here.")


def test_text_must_be_some_text():
    assert text({"name": "  the den "}, "name", "a place", ContentError) == "the den"
    for raw in ({}, {"name": "  "}, {"name": 3}):
        with pytest.raises(ContentError, match="In a place, 'name' must be some text"):
            text(raw, "name", "a place", ContentError)


def test_parts_of_the_day_must_be_named_as_the_clock_names_them():
    assert parts_of_day({}, "a find", ContentError) == frozenset()
    when = parts_of_day({"when": ["night", "morning"]}, "a find", ContentError)
    assert when == {"night", "morning"}
    for bad in ("night", ["midnight"], [["night"]], [3]):
        with pytest.raises(ContentError, match="'when' must list parts of the day"):
            parts_of_day({"when": bad}, "a find", ContentError)


@pytest.mark.parametrize(
    ("value", "number"),
    [
        (3, True),
        (0.5, True),
        (True, False),  # TOML's true is not 1
        (float("nan"), False),
        (float("inf"), False),
        ("3", False),
        (None, False),
    ],
)
def test_a_number_is_a_real_number(value, number):
    assert is_number(value) is number


def test_an_activity_cannot_ease_a_need_by_true():
    town = {
        "start": "home",
        "places": {
            "home": {
                "name": "home",
                "where": "at home",
                "description": "Snug.",
                "activities": [
                    {
                        "label": "nap",
                        "doing": "napping",
                        "minutes": 30,
                        "satisfies": {"rest": True},
                    }
                ],
            }
        },
    }
    with pytest.raises(WorldError, match="how much it eases rest"):
        parse_town(town)
