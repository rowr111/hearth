import json

import pytest

from hearth.site.art import (
    ART_DIR,
    CLEAR,
    LOOKS_DIR,
    SHADE,
    TILE,
    ArtError,
    find_look,
    load_art,
    parse_objects,
    parse_palette,
    parse_tiles,
)

PALETTE = {"g": "#8a9e5b", "k": "#2f2a35"}
RACCOON = LOOKS_DIR / "raccoon.txt"


def tile(name, row="g" * TILE, rows=TILE):
    return f"== {name} ==\n" + "\n".join([row] * rows) + "\n"


def test_the_real_art_loads_and_every_tile_is_drawn_in_the_palette():
    art = load_art(RACCOON)
    assert len(art.palette) >= 16
    assert {"grass", "path", "water", "floor", "stone", "flowers"} <= set(art.tiles)
    for rows in art.tiles.values():
        assert len(rows) == TILE
        for row in rows:
            assert len(row) == TILE
            assert set(row) <= set(art.palette) | {CLEAR, SHADE}


def test_the_art_goes_to_the_page_as_json():
    art = load_art(RACCOON)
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
        ({"colors": {SHADE: {"hex": "#000000"}}}, "single characters"),  # a shadow
        ({"colors": {"#": {"hex": "#000000"}}}, "single characters"),  # a comment
        ({"colors": {"=": {"hex": "#000000"}}}, "single characters"),  # a heading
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
    # A shadow's pixels are not colors, but are drawn all the same.
    shaded = parse_tiles(tile("shadow", SHADE * TILE), PALETTE)
    assert shaded["shadow"][0] == SHADE * TILE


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


def obj(heading, width=TILE, rows=TILE):
    return f"== {heading} ==\n" + "\n".join(["g" * width] * rows) + "\n"


def test_objects_are_read_with_their_size_in_tiles():
    objects = parse_objects(obj("bench 2x1", 2 * TILE), PALETTE)
    bench = objects["bench"]
    assert (bench.width, bench.height, len(bench.rows)) == (2, 1, TILE)
    assert len(bench.rows[0]) == 2 * TILE


def test_the_rooms_tiles_and_furniture_are_drawn_at_their_sizes():
    art = load_art(RACCOON)
    assert {"back wall", "wall top", "window", "door", "rug", "floor"} <= set(art.tiles)
    sizes = {
        "bed": (2, 2),
        "bed asleep": (2, 2),
        "den lit": (3, 3),
        "shed lit": (3, 3),
        "desk": (2, 1),
        "lamp": (1, 1),
        "lamp lit": (1, 1),
        "clock": (1, 1),
        "shelf": (2, 1),
        "shelf with finds": (2, 1),
        "chair": (1, 1),
        "side table": (1, 1),
        "plant": (1, 1),
        "basket": (1, 1),
        "picture": (1, 1),
        "workbench": (3, 1),
        "jars": (2, 1),
        "mended things": (2, 1),
        "terminal": (1, 1),
        "crates": (2, 1),
        "stool": (1, 1),
        "pegboard": (2, 1),
        "armchair": (2, 2),
        "armchair asleep": (2, 2),
        "noticeboard": (1, 1),
        "noticeboard 1 pin": (1, 1),
        "noticeboard 2 pins": (1, 1),
        "noticeboard 3 pins": (1, 1),
    }
    for name, size in sizes.items():
        drawn = art.objects[name]
        assert (drawn.width, drawn.height) == size
        assert len(drawn.rows) == size[1] * TILE
        assert all(len(row) == size[0] * TILE for row in drawn.rows)


def test_the_resident_s_frames_and_the_mailbox_with_mail_are_drawn():
    art = load_art(RACCOON)
    names = set(art.sprites)
    assert {"resident idle 1", "resident idle 2", "sleeping", "thinking"} <= names
    assert {"inside", "new"} <= names
    for pose in ("sit", "perch", "water", "tinker", "write", "read", "throw"):
        assert {f"resident {pose} 1", f"resident {pose} 2"} <= names
    assert len([name for name in names if name.startswith("resident walk")]) >= 2
    assert all((s.width, s.height) == (1, 1) for s in art.sprites.values())
    assert "mailbox with mail" in art.objects
    assert set(json.loads(art.to_json())["sprites"]) == names


def test_the_real_objects_load_and_go_to_the_page():
    art = load_art(RACCOON)
    assert {"den", "shed", "tree", "bench", "noticeboard", "mailbox"} <= set(
        art.objects
    )
    den = json.loads(art.to_json())["objects"]["den"]
    assert (den["width"], den["height"], len(den["rows"])) == (3, 3, 3 * TILE)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (obj("bench"), "needs its size in tiles"),
        (obj("bench 9x1", 9 * TILE), "1 to 8 tiles"),
        (obj("bench 2x1", TILE), "a row is 64 pixels"),
        (obj("bench 1x2", TILE, TILE), "32 rows, not 64"),
    ],
)
def test_a_broken_object_is_refused(text, problem):
    with pytest.raises(ArtError, match=problem):
        parse_objects(text, PALETTE)


def test_missing_art_is_a_clear_error(tmp_path):
    with pytest.raises(ArtError, match="Could not read the art"):
        load_art(RACCOON, tmp_path)
    with pytest.raises(ArtError, match="Could not read the look"):
        load_art(tmp_path / "fox.txt")


# --- Looks ---------------------------------------------------------------------------


def look_file(tmp_path, *names, name="fox"):
    """A look of the given pictures, each one tile and all ink."""
    path = tmp_path / f"{name}.txt"
    path.write_text("".join(obj(f"{picture} 1x1") for picture in names))
    return path


FOX = ("resident idle 1", "resident walk 1", "inside")


def test_a_look_s_frames_join_the_sprites_and_its_furniture_the_objects(tmp_path):
    look = look_file(tmp_path, *FOX, "resident sit 1", "chair asleep")
    art = load_art(look)
    assert set(FOX) | {"resident sit 1"} <= set(art.sprites)
    assert "chair asleep" in art.objects and "chair asleep" not in art.sprites
    # The town's own pictures are there as ever.
    assert {"sleeping", "thinking", "new"} <= set(art.sprites)
    assert "bed" in art.objects


def test_the_real_look_has_its_bed_asleep_among_the_objects():
    art = load_art(RACCOON)
    assert (art.objects["bed asleep"].width, art.objects["bed asleep"].height) == (2, 2)
    assert "bed asleep" not in art.sprites


@pytest.mark.parametrize(
    ("names", "problem"),
    [
        (("resident idle 1", "inside"), "needs \\['resident walk 1'\\] drawn"),
        ((*FOX, "thinking"), "draws \\['thinking'\\], which the town's art draws"),
    ],
)
def test_a_look_missing_a_picture_or_drawing_the_town_s_is_refused(
    tmp_path, names, problem
):
    with pytest.raises(ArtError, match=problem):
        load_art(look_file(tmp_path, *names))


def test_a_broken_look_says_which_look(tmp_path):
    look = tmp_path / "fox.txt"
    look.write_text(obj("inside"))
    with pytest.raises(ArtError, match=r"In the look fox.txt: .*size in tiles"):
        load_art(look)


def test_a_look_is_found_beside_the_identity_file_first(tmp_path):
    beside, looks = tmp_path / "identity", tmp_path / "creatures"
    beside.mkdir()
    looks.mkdir()
    (looks / "fox.txt").write_text("")
    assert find_look(None, "Fox", beside, looks) == looks / "fox.txt"
    (beside / "fox.txt").write_text("")
    assert find_look(None, "fox", beside, looks) == beside / "fox.txt"
    # The identity's own choice comes before its species.
    assert find_look("raccoon", "fox", beside, LOOKS_DIR) == RACCOON
    assert RACCOON.parent == ART_DIR / "creatures"


@pytest.mark.parametrize(
    ("look", "species", "problem"),
    [
        (None, "hedgehog", "no file for a look for a hedgehog: .*\\['raccoon'\\]"),
        ("owl", "hedgehog", "no file for the look 'owl'"),
        (None, "../tiles", "no file for a look for a ../tiles"),
    ],
)
def test_a_look_that_cannot_be_found_is_a_clear_error(tmp_path, look, species, problem):
    with pytest.raises(ArtError, match=problem):
        find_look(look, species, tmp_path)
