"""The town's own check on its content files: the parts of the day an entry is for.
Loading a file and the checks all of hearth's TOML files share are tested in
test_toml_files."""

import pytest

from hearth.toml_files import Entry
from hearth.town.content import fits_part, parts_of_day
from hearth.town.world import WorldError, parse_town


class ContentError(Exception):
    pass


def test_parts_of_the_day_must_be_named_as_the_clock_names_them():
    def when(raw: dict[str, object]) -> frozenset[str]:
        return parts_of_day(Entry(raw, "a find", ContentError))

    assert when({}) == frozenset()
    assert when({"when": ["night", "morning"]}) == {"night", "morning"}
    for bad in ("night", ["midnight"], [["night"]], [3]):
        with pytest.raises(ContentError, match="'when' must list parts of the day"):
            when({"when": bad})


def test_an_entry_for_no_parts_of_the_day_is_for_any_part():
    assert fits_part(frozenset(), "night")
    assert fits_part({"night", "morning"}, "night")
    assert not fits_part({"morning"}, "night")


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
