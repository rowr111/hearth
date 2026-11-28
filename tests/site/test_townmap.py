import copy
import json

import pytest

from hearth.config import PROJECT_ROOT
from hearth.site.art import TILE, Art, Sprite, load_art
from hearth.site.townmap import MapError, load_map, parse_map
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
            },
            "pond": {
                "name": "the pond",
                "where": "by the pond",
                "description": "Wet.",
                "exits": {"den": 3},
            },
        },
    }
)
GRID = ("g" * TILE,) * TILE
ART = Art(
    palette={"g": "#8a9e5b"},
    tiles={"grass": GRID, "path": GRID},
    objects={"hut": Sprite(2, 1, ("g" * 2 * TILE,) * TILE)},
)
MAP = {
    "legend": {".": {"tile": "grass"}, ":": {"tile": "path", "walk": True}},
    "map": {"rows": "......\n.::::.\n......\n"},
    "objects": [{"name": "hut", "at": [0, 0]}],
    "spots": {"den": [1, 1], "pond": [4, 1]},
}


def broken(change):
    data = copy.deepcopy(MAP)
    change(data)
    return data


def test_the_real_map_fits_the_real_town_and_art():
    town = load_town(PROJECT_ROOT / "content" / "places.toml")
    town_map = load_map(load_art(), town)
    assert set(town_map.spots) == set(town.places)
    for key, place in town.places.items():
        for other in place.exits:
            assert town_map.route(town_map.spots[key], town_map.spots[other])


def test_a_map_is_read_with_its_objects_and_spots():
    town_map = parse_map(MAP, ART, TOWN)
    assert (town_map.width, town_map.height) == (6, 3)
    assert town_map.legend == {".": "grass", ":": "path"}
    assert town_map.walkable == {":"}
    assert [(o.name, o.x, o.y) for o in town_map.objects] == [("hut", 0, 0)]
    assert town_map.spots == {"den": (1, 1), "pond": (4, 1)}


def test_a_route_keeps_to_walkable_tiles_and_is_the_shortest():
    town_map = parse_map(MAP, ART, TOWN)
    assert town_map.route((1, 1), (4, 1)) == [(1, 1), (2, 1), (3, 1), (4, 1)]
    assert town_map.route((1, 1), (1, 1)) == [(1, 1)]
    assert town_map.route((1, 1), (0, 0)) is None


def test_the_map_goes_to_the_page_as_json():
    data = json.loads(parse_map(MAP, ART, TOWN).to_json())
    assert data["width"] == 6
    assert data["rows"][1] == ".::::."
    assert data["objects"] == [{"name": "hut", "x": 0, "y": 0}]
    assert data["spots"] == {"den": [1, 1], "pond": [4, 1]}
    assert data["routes"]["den>pond"] == [[1, 1], [2, 1], [3, 1], [4, 1]]
    assert data["routes"]["pond>den"] == [[4, 1], [3, 1], [2, 1], [1, 1]]


def test_every_path_between_places_has_its_route_kept():
    town = load_town(PROJECT_ROOT / "content" / "places.toml")
    town_map = load_map(load_art(), town)
    joined = {
        f"{key}>{other}" for key, place in town.places.items() for other in place.exits
    }
    assert set(town_map.routes) == joined


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda d: d.pop("legend"), "needs a \\[legend\\]"),
        (
            lambda d: d["legend"].update({"x": {"tile": "lava"}}),
            "not a tile in the art",
        ),
        (lambda d: d["legend"][":"].update({"walk": "yes"}), "true or false"),
        (lambda d: d["legend"][":"].pop("walk"), "Nothing on the map can be walked"),
        (lambda d: d.update({"map": {"rows": "......\n...\n"}}), "row 2 is 3 tiles"),
        (lambda d: d.update({"map": {"rows": "..?...\n"}}), "'\\?' not in the legend"),
        (lambda d: d["objects"].append({"name": "castle", "at": [0, 0]}), "castle"),
        (lambda d: d["objects"].append({"name": "hut", "at": [5, 2]}), "does not fit"),
        (lambda d: d["objects"].append({"name": "hut", "at": [1, 1]}), "hides"),
        (lambda d: d["objects"].append({"name": "hut", "at": "here"}), "\\[x, y\\]"),
        (lambda d: d["spots"].pop("pond"), "missing \\['pond'\\]"),
        (lambda d: d["spots"].update({"moon": [2, 1]}), "unknown \\['moon'\\]"),
        (lambda d: d["spots"].update({"pond": [4, 2]}), "cannot be walked on"),
    ],
)
def test_a_broken_map_is_refused(change, problem):
    with pytest.raises(MapError, match=problem):
        parse_map(broken(change), ART, TOWN)


def test_a_map_that_strands_two_joined_places_is_refused():
    stranded = broken(lambda d: d.update({"map": {"rows": "......\n.:..:.\n......\n"}}))
    with pytest.raises(MapError, match="No walkable route on the map from 'den'"):
        parse_map(stranded, ART, TOWN)


def test_a_missing_map_is_a_clear_error(tmp_path):
    with pytest.raises(MapError, match="Could not read the map"):
        load_map(ART, TOWN, tmp_path / "map.toml")
