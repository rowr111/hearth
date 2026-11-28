import json

import pytest

from hearth.site.art import (
    CLEAR,
    TILE,
    ArtError,
    load_art,
    parse_palette,
    parse_tiles,
)

PALETTE = {"g": "#8a9e5b", "k": "#2f2a35"}


def tile(name, row="g" * TILE, rows=TILE):
    return f"== {name} ==\n" + "\n".join([row] * rows) + "\n"


def test_the_real_art_loads_and_every_tile_is_drawn_in_the_palette():
    art = load_art()
    assert len(art.palette) >= 16
    assert {"grass", "path", "water", "floor", "stone", "flowers"} <= set(art.tiles)
    for rows in art.tiles.values():
        assert len(rows) == TILE
        for row in rows:
            assert len(row) == TILE
            assert set(row) <= set(art.palette) | {CLEAR}


def test_the_art_goes_to_the_page_as_json():
    art = load_art()
    data = json.loads(art.to_json())
    assert data["tile"] == TILE
    assert data["palette"] == dict(art.palette)
    assert data["tiles"]["grass"] == list(art.tiles["grass"])


def test_a_palette_maps_each_character_to_its_color():
    data = {"colors": {"g": {"name": "grass", "hex": "#8A9E5B"}}}
    assert parse_palette(data) == {"g": "#8a9e5b"}


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({}, "needs a \\[colors\\] table"),
        ({"colors": {"gg": {"hex": "#000000"}}}, "single characters"),
        ({"colors": {CLEAR: {"hex": "#000000"}}}, "single characters"),
        ({"colors": {"g": {"hex": "green"}}}, "needs a hex"),
        ({"colors": {"g": "#000000"}}, "needs a hex"),
    ],
)
def test_a_broken_palette_is_refused(data, problem):
    with pytest.raises(ArtError, match=problem):
        parse_palette(data)


def test_tiles_are_read_by_name_skipping_comments_and_blank_lines():
    text = "# a comment\n\n" + tile("grass") + "\n" + tile("ink", "k" * TILE)
    tiles = parse_tiles(text, PALETTE)
    assert list(tiles) == ["grass", "ink"]
    assert tiles["ink"][0] == "k" * TILE
    assert parse_tiles(tile("clear", CLEAR * TILE), PALETTE)["clear"][0] == CLEAR * TILE


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("g" * TILE + "\n", "before any tile"),
        (tile("grass", "g" * (TILE - 1)), "a row is 32 pixels"),
        (tile("grass", "g" * (TILE - 1) + "z"), "'z' not in the palette"),
        (tile("grass", rows=TILE - 1), "31 rows"),
        (tile("grass") + tile("grass"), "drawn twice"),
    ],
)
def test_a_broken_tile_is_refused(text, problem):
    with pytest.raises(ArtError, match=problem):
        parse_tiles(text, PALETTE)


def test_missing_art_is_a_clear_error(tmp_path):
    with pytest.raises(ArtError, match="Could not read the art"):
        load_art(tmp_path)
