import copy
import json
from dataclasses import replace

import pytest

from hearth.site.art import LOOKS_DIR, TILE, Art, Sprite, load_art
from hearth.site.townmap import (
    DOOR,
    MIDDLE,
    MapError,
    Placed,
    edge_pieces,
    load_map,
    parse_map,
    parse_rooms,
)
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
RACCOON = LOOKS_DIR / "raccoon.txt"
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
    town = load_town()
    town_map = load_map(load_art(RACCOON), town)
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


def test_the_real_buildings_say_which_places_they_are():
    town = load_town()
    objects = {o.name: o for o in load_map(load_art(RACCOON), town).objects}
    assert (objects["den"].place, objects["den"].lit_by) == ("home", "lamp")
    assert (objects["shed"].place, objects["shed"].lit_by) == ("workshop", None)
    assert objects["bench"].place is None


def test_the_real_clickable_things_name_their_cards():
    town = load_town()
    town_map = load_map(load_art(RACCOON), town)
    outside = {o.name: o.card for o in town_map.objects if o.card}
    inside = {o.name: o.card for o in town_map.rooms["home"].objects if o.card}
    workshop = {o.name: o.card for o in town_map.rooms["workshop"].objects if o.card}
    assert outside == {"mailbox": "mail", "noticeboard": "board", "willow": "hollow"}
    assert inside == {"desk": "diary", "shelf": "finds", "bookshelf": "books"}
    assert workshop == {"terminal": "terminal", "mended things": "mending"}


def test_a_card_is_read_and_sent_and_an_unknown_one_refused():
    shows = broken(lambda d: d["objects"][0].update({"card": "board"}))
    data = json.loads(parse_map(shows, ART, TOWN).to_json())
    assert data["objects"] == [{"name": "hut", "x": 0, "y": 0, "card": "board"}]
    with pytest.raises(MapError, match="'hut', 'card' must be one of"):
        parse_map(broken(lambda d: d["objects"][0].update({"card": "menu"})), ART, TOWN)


def test_a_building_says_which_place_it_is_and_the_page_is_told():
    built = broken(lambda d: d["objects"][0].update({"place": "den"}))
    [hut] = parse_map(built, ART, TOWN).objects
    assert hut.place == "den"
    data = json.loads(parse_map(built, ART, TOWN).to_json())
    assert data["objects"] == [{"name": "hut", "x": 0, "y": 0, "place": "den"}]


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ({"place": "moon"}, "'place' must be one of"),
        ({"lit_by": "candle"}, "'lit_by' must be one of"),
    ],
)
def test_a_building_of_no_place_or_lit_by_no_chore_is_refused(entry, problem):
    with pytest.raises(MapError, match=problem):
        parse_map(broken(lambda d: d["objects"][0].update(entry)), ART, TOWN)


def test_the_map_goes_to_the_page_as_json():
    data = json.loads(parse_map(MAP, ART, TOWN).to_json())
    assert data["width"] == 6
    assert data["rows"][1] == ".::::."
    assert data["cells"][1] == [
        ["grass"],
        ["path"],
        ["path"],
        ["path"],
        ["path"],
        ["grass"],
    ]
    assert data["objects"] == [{"name": "hut", "x": 0, "y": 0}]
    assert data["spots"] == {"den": [1, 1], "pond": [4, 1]}
    assert data["routes"]["den>pond"] == [[1, 1], [2, 1], [3, 1], [4, 1]]
    assert data["routes"]["pond>den"] == [[4, 1], [3, 1], [2, 1], [1, 1]]


def test_every_path_between_places_has_its_route_kept():
    town = load_town()
    town_map = load_map(load_art(RACCOON), town)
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


# --- Ground: variants and edges ----------------------------------------------------

EDGED_ART = replace(
    ART,
    tiles={
        "grass": GRID,
        "grass 2": GRID,
        "path": GRID,
        **{name: GRID for name in edge_pieces("path")},
    },
)


def edged(rows, den, pond, legend=None):
    """A map with no objects, its path ("::") joining up, and the den and pond at
    the given spots."""
    return {
        "legend": legend
        or {
            ".": {"tile": "grass"},
            ":": {"tile": "path", "walk": True, "edges": "path"},
        },
        "map": {"rows": rows},
        "objects": [],
        "spots": {"den": den, "pond": pond},
    }


def test_the_real_map_and_rooms_draw_only_tiles_in_the_art():
    art = load_art(RACCOON)
    town_map = load_map(art, load_town())
    for view in (town_map, *town_map.rooms.values()):
        drawn = {name for row in view.cells() for cell in row for name in cell}
        assert drawn <= set(art.tiles)
    # The den's rug is one rug: its edges are drawn round it.
    rug = {
        name
        for row in town_map.rooms["home"].cells()
        for cell in row
        for name in cell
        if name.startswith("rug ")
    }
    assert {"rug edge north", "rug corner north west"} <= rug


def test_a_ground_with_no_variants_or_edges_is_just_its_tile():
    town_map = parse_map(MAP, ART, TOWN)
    assert town_map.cells()[1] == (
        ("grass",),
        ("path",),
        ("path",),
        ("path",),
        ("path",),
        ("grass",),
    )


def test_a_variant_is_picked_for_each_cell_by_where_it_is():
    legend = {
        ".": {"tile": "grass", "variants": ["grass 2"]},
        ":": {"tile": "path", "walk": True},
    }
    data = edged("..........\n.::::::::.\n..........\n", [1, 1], [8, 1], legend)
    cells = parse_map(data, EDGED_ART, TOWN).cells()
    grass = [cell for row in cells for cell in row if cell != ("path",)]
    assert set(grass) == {("grass",), ("grass 2",)}
    # The same cell always gets the same one.
    assert parse_map(data, EDGED_ART, TOWN).cells() == cells


def test_a_ground_with_edges_has_them_where_it_meets_other_ground():
    data = edged("......\n.::::.\n....:.\n......\n", [1, 1], [4, 2])
    cells = parse_map(data, EDGED_ART, TOWN).cells()
    # The west end: open to the north, south and west, rounded at both corners.
    assert cells[1][1] == (
        "path",
        "path edge north",
        "path edge south",
        "path edge west",
        "path corner south west",
        "path corner north west",
    )
    # Along the way: open only to the north and south.
    assert cells[1][2] == ("path", "path edge north", "path edge south")
    # The bend: open to the north and east, and turning, so an inner corner too.
    assert cells[1][4] == (
        "path",
        "path edge north",
        "path edge east",
        "path corner north east",
        "path inner corner south west",
    )
    # The other end, below it.
    assert cells[2][4] == (
        "path",
        "path edge east",
        "path edge south",
        "path edge west",
        "path corner south east",
        "path corner south west",
    )
    # Grass has no edges of its own.
    assert cells[0][0] == ("grass",)


def test_past_the_map_s_edge_counts_as_more_of_the_same():
    cells = parse_map(edged(":::::\n.....\n", [0, 0], [4, 0]), EDGED_ART, TOWN).cells()
    assert cells[0][0] == ("path", "path edge south")
    assert cells[0][4] == ("path", "path edge south")


def test_a_piece_s_own_variants_are_picked_by_where_it_is():
    art = replace(EDGED_ART, tiles={**EDGED_ART.tiles, "path edge north 2": GRID})
    data = edged("............\n.::::::::::.\n............\n", [1, 1], [10, 1])
    cells = parse_map(data, art, TOWN).cells()
    north = {cell[1] for cell in cells[1][2:10]}
    assert north == {"path edge north", "path edge north 2"}


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ({"variants": "grass 2"}, "variants are a list of tiles"),
        ({"variants": ["grass 9"]}, "not tiles in the art: \\['grass 9'\\]"),
        ({"edges": 3}, "edges are the name of a set of tiles"),
        (
            {"edges": "hedge"},
            "need these tiles drawn in the art: \\['hedge edge north'",
        ),
    ],
)
def test_broken_variants_or_edges_are_refused(entry, problem):
    data = edged("......\n.::::.\n......\n", [1, 1], [4, 1])
    data["legend"]["."].update(entry)
    with pytest.raises(MapError, match=problem):
        parse_map(data, EDGED_ART, TOWN)


# --- Rooms ------------------------------------------------------------------------

ROOM_TOWN = parse_town(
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
                "description": "Wet.",
                "exits": {"den": 3},
                "outdoors": True,
                "activities": [{"label": "paddle", "doing": "paddling", "minutes": 20}],
            },
        },
    }
)
ROOMS = {
    "legend": {"=": {"tile": "grass"}, ".": {"tile": "path", "walk": True}},
    "rooms": {
        "den": {
            "rows": "======\n=....=\n======\n",
            "objects": [{"name": "hut", "at": [0, 0]}],
            "spots": {"door": [1, 1], "middle": [2, 1], "nap": [4, 1]},
        }
    },
}


def broken_rooms(change):
    data = copy.deepcopy(ROOMS)
    change(data)
    return data


def test_the_real_rooms_fit_the_real_town_and_art():
    town = load_town()
    rooms = load_map(load_art(RACCOON), town).rooms
    indoor = {key for key, place in town.places.items() if not place.outdoors}
    assert set(rooms) == indoor == {"home", "workshop", "gallery"}
    for key, room in rooms.items():
        labels = {activity.label for activity in town.places[key].activities}
        seated = {label for seat in room.seats for label in seat.activities}
        assert set(room.spots) == (labels - set(room.in_bed) - seated) | {
            DOOR,
            MIDDLE,
        }
        assert (room.width, room.height) == (16, 10)
    assert rooms["home"].in_bed == ("sleep", "take a nap")
    # It reads in the den's beanbag, its three frames in the look.
    [beanbag] = rooms["home"].seats
    assert (beanbag.object, beanbag.activities) == ("beanbag", ("read a book",))
    assert beanbag.frames == tuple(f"beanbag reading {n}" for n in (1, 2, 3))
    # It paints at the workshop's easel and plays at its keyboard, two frames each.
    easel, keyboard = rooms["workshop"].seats
    assert (easel.object, easel.activities) == ("easel", ("paint something",))
    assert easel.frames == ("easel painting 1", "easel painting 2")
    assert (keyboard.object, keyboard.activities) == ("keyboard", ("make up a tune",))
    assert keyboard.frames == ("keyboard playing 1", "keyboard playing 2")
    # It sits on the gallery's bench to look at its paintings or put on a tune,
    # and the jukebox lights up while the tune plays, three frames chasing round.
    [bench] = rooms["gallery"].seats
    assert bench.activities == (
        "look at the paintings",
        "put on a tune from the jukebox",
    )
    assert bench.frames == ("museum bench sitting 1", "museum bench sitting 2")
    [jukebox] = rooms["gallery"].animated
    assert jukebox.activities == ("put on a tune from the jukebox",)
    assert jukebox.frames == tuple(f"jukebox playing {n}" for n in (1, 2, 3))
    # The gallery's record crate stands beside its jukebox, each opening its card.
    gallery = {placed.name: placed for placed in rooms["gallery"].objects}
    jukebox, crate = gallery["jukebox"], gallery["record crate"]
    assert (crate.x, crate.y) == (jukebox.x + 1, jukebox.y + 1)
    assert (jukebox.card, crate.card) == ("jukebox", "crate")


def test_a_room_is_read_with_its_furniture_and_a_spot_for_each_activity():
    [(key, room)] = parse_rooms(ROOMS, ART, ROOM_TOWN).items()
    assert key == "den"
    assert room.objects == (Placed("hut", 0, 0),)
    assert room.spots == {"door": (1, 1), "middle": (2, 1), "nap": (4, 1)}


def test_the_rooms_go_to_the_page_with_the_map():
    town_map = replace(
        parse_map(MAP, ART, TOWN), rooms=parse_rooms(ROOMS, ART, ROOM_TOWN)
    )
    data = json.loads(town_map.to_json())
    room = data["rooms"]["den"]
    assert room["rows"][1] == "=....="
    assert room["spots"]["nap"] == [4, 1]
    assert room["objects"] == [{"name": "hut", "x": 0, "y": 0}]
    assert room["rooms"] == {}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda d: d["rooms"].pop("den"), r"missing \['den'\]"),
        (lambda d: d["rooms"].update({"pond": d["rooms"]["den"]}), r"unknown \['pond'"),
        (lambda d: d.pop("rooms"), "one for each indoor place"),
        (lambda d: d["rooms"]["den"]["spots"].pop("nap"), r"missing \['nap'\]"),
        (lambda d: d["rooms"]["den"]["spots"].pop("door"), r"missing \['door'\]"),
        (lambda d: d["rooms"]["den"]["spots"].update({"fly": [3, 1]}), "'fly'"),
        (lambda d: d["rooms"]["den"]["spots"].update({"nap": [0, 1]}), "cannot be"),
        (
            lambda d: d["rooms"]["den"]["objects"].append(
                {"name": "hut", "at": [3, 1]}
            ),
            "hides",
        ),
        (lambda d: d["rooms"]["den"].update({"rows": "==\n=.=\n"}), "row 2 is 3"),
    ],
)
def test_a_broken_room_is_refused(change, problem):
    with pytest.raises(MapError, match=problem):
        parse_rooms(broken_rooms(change), ART, ROOM_TOWN)


def test_a_problem_in_a_room_says_which_room():
    no_nap = broken_rooms(lambda d: d["rooms"]["den"]["spots"].pop("nap"))
    with pytest.raises(MapError, match="^In the room for 'den': the spots must be"):
        parse_rooms(no_nap, ART, ROOM_TOWN)


def test_missing_rooms_are_a_clear_error(tmp_path):
    with pytest.raises(MapError, match="Could not read the rooms"):
        load_map(
            load_art(RACCOON),
            load_town(),
            rooms_path=tmp_path / "rooms.toml",
        )


# --- In bed -----------------------------------------------------------------------

BED_ART = Art(
    palette=ART.palette,
    tiles=ART.tiles,
    objects={
        **ART.objects,
        "bed": Sprite(1, 1, GRID),
        "bed asleep": Sprite(1, 1, GRID),
    },
)


def with_bed(change=lambda d: None):
    """The rooms with the den's nap done in a bed, changed by `change`."""

    def bedded(d):
        den = d["rooms"]["den"]
        den["in_bed"] = ["nap"]
        den["objects"].append({"name": "bed", "at": [3, 0]})
        den["spots"].pop("nap")
        change(d)

    return broken_rooms(bedded)


SEAT_ART = Art(
    palette=ART.palette,
    tiles=ART.tiles,
    objects={
        **ART.objects,
        "cushion": Sprite(1, 1, GRID),
        "cushion napping 1": Sprite(1, 1, GRID),
        "cushion napping 2": Sprite(1, 1, GRID),
        "cushion napping 4": Sprite(1, 1, GRID),
    },
)


def with_seat(change=lambda d: None):
    """The rooms with the den's nap done in a cushion, changed by `change`."""

    def seated(d):
        den = d["rooms"]["den"]
        den["objects"].append({"name": "cushion", "at": [3, 0]})
        den["seats"] = [
            {"object": "cushion", "doing": "napping", "activities": ["nap"]}
        ]
        den["spots"].pop("nap")
        change(d)

    return broken_rooms(seated)


def test_what_is_done_in_a_seat_needs_no_spot_and_takes_its_frames_in_order():
    room = parse_rooms(with_seat(), SEAT_ART, ROOM_TOWN)["den"]
    [seat] = room.seats
    # Its frames from the first, until one is missing.
    assert seat.frames == ("cushion napping 1", "cushion napping 2")
    assert "nap" not in room.spots
    assert room.as_data()["seats"] == [
        {
            "object": "cushion",
            "activities": ["nap"],
            "frames": ["cushion napping 1", "cushion napping 2"],
        }
    ]


@pytest.mark.parametrize(
    ("change", "art", "problem"),
    [
        (
            lambda d: d["rooms"]["den"]["seats"][0].update({"object": "sofa"}),
            SEAT_ART,
            "an object in the room",
        ),
        (
            lambda d: d["rooms"]["den"]["seats"][0].update({"activities": ["fly"]}),
            SEAT_ART,
            "'fly'",
        ),
        (
            lambda d: d["rooms"]["den"]["seats"][0].pop("doing"),
            SEAT_ART,
            "what it is doing there",
        ),
        (
            lambda d: None,
            Art(ART.palette, ART.tiles, {**ART.objects, "cushion": Sprite(1, 1, GRID)}),
            "needs cushion napping 1 drawn",
        ),
    ],
)
def test_a_broken_seat_is_refused(change, art, problem):
    with pytest.raises(MapError, match=problem):
        parse_rooms(with_seat(change), art, ROOM_TOWN)


def with_animated(change=lambda d: None):
    """The rooms with a cushion in the den that comes to life while it naps,
    changed by `change`."""

    def animated(d):
        den = d["rooms"]["den"]
        den["objects"].append({"name": "cushion", "at": [3, 0]})
        den["animated"] = [
            {"object": "cushion", "doing": "napping", "activities": ["nap"]}
        ]
        change(d)

    return broken_rooms(animated)


def test_an_animated_object_takes_its_frames_and_its_activity_keeps_its_spot():
    room = parse_rooms(with_animated(), SEAT_ART, ROOM_TOWN)["den"]
    [animated] = room.animated
    assert animated.frames == ("cushion napping 1", "cushion napping 2")
    assert ("nap" in room.spots, room.seats) == (True, ())
    assert room.as_data()["animated"] == [
        {
            "object": "cushion",
            "activities": ["nap"],
            "frames": ["cushion napping 1", "cushion napping 2"],
        }
    ]


@pytest.mark.parametrize(
    ("change", "art", "problem"),
    [
        (
            lambda d: d["rooms"]["den"]["animated"][0].update({"object": "sofa"}),
            SEAT_ART,
            "the animated object 'sofa' must be an object in the room",
        ),
        (
            lambda d: None,
            Art(ART.palette, ART.tiles, {**ART.objects, "cushion": Sprite(1, 1, GRID)}),
            "the animated object 'cushion' needs cushion napping 1 drawn",
        ),
    ],
)
def test_a_broken_animated_object_is_refused(change, art, problem):
    with pytest.raises(MapError, match=problem):
        parse_rooms(with_animated(change), art, ROOM_TOWN)


def test_what_is_done_in_the_bed_needs_no_spot():
    room = parse_rooms(with_bed(), BED_ART, ROOM_TOWN)["den"]
    assert room.in_bed == ("nap",)
    assert "nap" not in room.spots
    assert room.as_data()["in_bed"] == ["nap"]


@pytest.mark.parametrize(
    ("change", "art", "problem"),
    [
        (lambda d: d["rooms"]["den"].update({"in_bed": ["fly"]}), BED_ART, "'fly'"),
        (lambda d: d["rooms"]["den"].update({"in_bed": "nap"}), BED_ART, "a list"),
        (lambda d: d["rooms"]["den"]["objects"].pop(), BED_ART, "needs a 'bed'"),
        (lambda d: None, ART, "'bed' is not drawn"),
    ],
)
def test_a_broken_bed_is_refused(change, art, problem):
    with pytest.raises(MapError, match=problem):
        parse_rooms(with_bed(change), art, ROOM_TOWN)


def test_a_bed_needs_its_picture_in_use():
    no_sleeper = Art(
        palette=ART.palette,
        tiles=ART.tiles,
        objects={**ART.objects, "bed": Sprite(1, 1, GRID)},
    )
    with pytest.raises(MapError, match="'bed asleep' drawn in the art"):
        parse_rooms(with_bed(), no_sleeper, ROOM_TOWN)


CHAIR_ART = replace(
    ART,
    objects={
        **ART.objects,
        "chair": Sprite(1, 1, GRID),
        "chair asleep": Sprite(1, 1, GRID),
    },
)


def with_chair(change=lambda d: None):
    """The rooms with the den's nap done in a chair, the room naming it its bed."""

    def chaired(d):
        den = d["rooms"]["den"]
        den["in_bed"] = ["nap"]
        den["bed"] = "chair"
        den["objects"].append({"name": "chair", "at": [3, 0]})
        den["spots"].pop("nap")
        change(d)

    return broken_rooms(chaired)


def test_a_room_may_name_something_else_its_bed():
    room = parse_rooms(with_chair(), CHAIR_ART, ROOM_TOWN)["den"]
    assert (room.in_bed, room.bed) == (("nap",), "chair")
    assert room.as_data()["bed"] == "chair"
    # Without saying, a room's bed is its "bed".
    assert parse_rooms(with_bed(), BED_ART, ROOM_TOWN)["den"].bed == "bed"


@pytest.mark.parametrize(
    ("change", "art", "problem"),
    [
        (lambda d: d["rooms"]["den"]["objects"].pop(), CHAIR_ART, "needs a 'chair'"),
        (lambda d: d["rooms"]["den"].update({"bed": 3}), CHAIR_ART, "name of the"),
        (lambda d: None, BED_ART, "'chair' is not drawn"),
    ],
)
def test_a_broken_room_bed_is_refused(change, art, problem):
    with pytest.raises(MapError, match=problem):
        parse_rooms(with_chair(change), art, ROOM_TOWN)


def test_a_named_bed_needs_its_picture_in_use():
    no_sleeper = replace(ART, objects={**ART.objects, "chair": Sprite(1, 1, GRID)})
    with pytest.raises(MapError, match="'chair asleep' drawn in the art"):
        parse_rooms(with_chair(), no_sleeper, ROOM_TOWN)


def test_the_real_workshop_naps_in_its_armchair():
    town = load_town()
    workshop = load_map(load_art(RACCOON), town).rooms["workshop"]
    assert (workshop.bed, workshop.in_bed) == ("armchair", ("nap in the old armchair",))
    assert "armchair" in {placed.name for placed in workshop.objects}


# --- Activity spots and poses -----------------------------------------------------

POSE_ART = replace(
    ART,
    sprites={
        "resident sit 1": Sprite(1, 1, GRID),
        "resident sit 2": Sprite(1, 1, GRID),
    },
)


def posed(change=lambda d: None):
    """The map with the pond's paddle done at a spot of its own, sitting, as the den's
    nap is, changed by `change`."""

    def with_poses(d):
        d["activity_spots"] = {"paddle": [5, 2]}
        d["poses"] = {"paddle": "sit", "nap": "sit"}
        change(d)

    return broken(with_poses)


def test_the_real_activities_have_their_spots_and_poses():
    art = load_art(RACCOON)
    town_map = load_map(art, load_town())
    bench = next(placed for placed in town_map.objects if placed.name == "bench")
    assert town_map.activity_spots["sit on the bench and watch"] == (bench.x, bench.y)
    # On the bench it perches, raised onto the seat, not sitting on the ground.
    assert town_map.poses["sit on the bench and watch"] == "perch"
    assert town_map.poses["water the herbs"] == "water"
    for pose in town_map.poses.values():
        assert {f"resident {pose} 1", f"resident {pose} 2"} <= set(art.sprites)


def test_an_activity_is_given_a_spot_of_its_own_off_the_paths_and_a_pose():
    town_map = parse_map(posed(), POSE_ART, ROOM_TOWN)
    assert town_map.activity_spots == {"paddle": (5, 2)}
    assert not town_map.can_walk((5, 2))
    assert town_map.poses == {"paddle": "sit", "nap": "sit"}
    data = json.loads(town_map.to_json())
    assert data["activity_spots"] == {"paddle": [5, 2]}
    assert data["poses"] == {"paddle": "sit", "nap": "sit"}


def test_without_them_nothing_has_a_spot_of_its_own_or_a_pose():
    town_map = parse_map(MAP, ART, TOWN)
    assert (town_map.activity_spots, town_map.poses) == ({}, {})


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda d: d["activity_spots"].update({"fly": [1, 1]}), r"not \['fly'\]"),
        (lambda d: d["activity_spots"].update({"nap": [1, 1]}), r"not \['nap'\]"),
        (lambda d: d["activity_spots"].update({"paddle": [6, 2]}), "off the map"),
        (lambda d: d["activity_spots"].update({"paddle": "here"}), r"\[x, y\]"),
        (lambda d: d.update({"activity_spots": [5, 2]}), "are tiles, by activity"),
        (lambda d: d["poses"].update({"fly": "sit"}), r"lacks: \['fly'\]"),
        (lambda d: d["poses"].update({"paddle": "dance"}), "'dance' for 'paddle'"),
        (lambda d: d["poses"].update({"paddle": 3}), "name a pose"),
    ],
)
def test_a_broken_activity_spot_or_pose_is_refused(change, problem):
    with pytest.raises(MapError, match=problem):
        parse_map(posed(change), POSE_ART, ROOM_TOWN)
