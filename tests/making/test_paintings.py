"""What a painting is (see making.paintings): read from its lines and checked,
written back the one way it is kept, mended, painted, and the limits kept on painting
in code, whatever the painter says."""

import io
import re
from datetime import datetime, timedelta

import pytest
from PIL import Image

from hearth.making.paintings import (
    BRUSH_EDGES,
    BRUSHWORK,
    CANVAS_WEAVE,
    DEFAULT_BACKGROUND,
    DEFAULT_WIDTH,
    MARGIN,
    MOST_A_DAY,
    MOST_NOTE_CHARS,
    MOST_NOTES,
    MOST_POINTS,
    MOST_SHAPES,
    SIZE,
    Painting,
    PaintingError,
    Shape,
    painted,
    read_painting,
    resting,
    revised,
    room_to_paint,
    subject_words,
    svg,
)

HILL = """\
background #e9eef2
# the hill
blob 0 720 320 600 680 640 1000 700 1000 1000 0 1000 fill #6f8f55
circle 760 220 80 fill #f2c14e opacity 0.9"""


def test_a_painting_is_read_line_by_line_and_written_back_the_one_way():
    painting, unread = read_painting(HILL)
    assert unread == []
    assert painting.background == "#e9eef2"
    note, hill, sun = painting.lines
    assert note == "# the hill"
    assert isinstance(hill, Shape) and hill.kind == "blob" and hill.fill == "#6f8f55"
    assert isinstance(sun, Shape) and sun.numbers == (760, 220, 80)
    assert painting.shapes == (hill, sun)
    assert painting.text() == HILL


def test_what_a_shape_looks_like_comes_after_its_numbers_in_any_order():
    painting, _ = read_painting(
        "Ellipse 500 420 160 120 TURN -10 opacity .5 stroke #ABC 6 fill #c96"
    )
    [shape] = painting.shapes
    assert shape == Shape(
        "ellipse",
        (500, 420, 160, 120),
        fill="#cc9966",
        stroke="#aabbcc",
        width=6,
        opacity=0.5,
        turn=-10,
    )
    # Written back in one order, its colors in full, without needless zeros.
    assert shape.text() == (
        "ellipse 500 420 160 120 fill #cc9966 stroke #aabbcc 6 opacity 0.5 turn -10"
    )


def test_a_fill_or_stroke_of_none_is_the_same_as_leaving_it_out():
    painting, unread = read_painting(
        "curve 0 0 10 10 20 0 fill none stroke #222 3\n"
        "circle 5 5 5 fill #fff stroke none 4 opacity 0.5"
    )
    assert unread == []
    curve, circle = painting.shapes
    assert (curve.fill, curve.stroke, curve.width) == (None, "#222222", 3)
    assert (circle.fill, circle.stroke, circle.opacity) == ("#ffffff", None, 0.5)
    # A shape with neither is still nothing to paint.
    assert read_painting("circle 1 1 1 fill #000\ncircle 5 5 5 fill none")[1]


def test_without_a_background_or_a_width_it_has_the_defaults():
    painting, _ = read_painting("line 0 0 100 100 stroke #222222")
    assert painting.background == DEFAULT_BACKGROUND
    assert painting.shapes[0].width == DEFAULT_WIDTH


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("triangle 0 0 10 10 20 0 fill #fff", '"triangle" is not a shape'),
        ("rectangle 0 0 10 fill #fff", "a rectangle takes 4 numbers"),
        ("polygon 0 0 10 10 fill #fff", "a polygon takes 3 to 100 points"),
        ("line 0 0 10", "its points need two numbers each"),
        ("circle 10 10 0 fill #fff", "a size is over 0, up to 1500"),
        ("circle 10 10 5 fill red", '"red" is not a color (#rgb or #rrggbb)'),
        ("circle 10 10 5", "it needs a fill or a stroke"),
        ("line 0 0 10 10 fill #fff", "a line has no fill"),
        ("curve 0 0 10 10", "it needs a stroke"),
        ("polygon 0 0 10 0 5 5 fill #fff turn 10", "a polygon does not turn"),
        ("circle 10 10 5 fill #fff opacity 2", "opacity is from 0 to 1"),
        ("circle 10 10 5 fill #fff fill #000", "fill said twice"),
        ("circle 10 10 5 fill", "fill needs something after it"),
        ("circle 10 10 5 fill #fff glow", '"glow" is not something a shape has'),
        ("line 0 0 10 10 stroke #000 0", "a stroke's width is over 0, up to 100"),
        (f"circle {SIZE + MARGIN + 1} 10 5 fill #fff", "a point is too far off"),
    ],
)
def test_a_line_that_cannot_be_read_is_left_out_and_says_why(line, why):
    painting, [unread] = read_painting(f"circle 1 1 1 fill #000\n{line}")
    assert len(painting.shapes) == 1
    assert (unread.number, unread.line) == (2, line)
    assert unread.why.startswith(why)


def test_a_second_background_is_left_out():
    painting, [unread] = read_painting(
        "background #111\nbackground #222\ncircle 1 1 1 fill #000"
    )
    assert painting.background == "#111111"
    assert unread.why == "a second background"


def test_a_painting_with_no_shape_that_can_be_painted_is_not_kept():
    with pytest.raises(PaintingError):
        read_painting("background #fff\n# nothing yet\ntriangle 1 2 3")


def test_points_may_run_off_the_canvas_a_little():
    painting, unread = read_painting(f"line -{MARGIN} 0 {SIZE + MARGIN} 0 stroke #000")
    assert unread == []
    assert painting.shapes[0].numbers == (-MARGIN, 0, SIZE + MARGIN, 0)


def test_its_limits_are_kept_whatever_it_writes():
    too_many = "\n".join(["circle 1 1 1 fill #000"] * (MOST_SHAPES + 2))
    painting, unread = read_painting(too_many)
    assert len(painting.shapes) == MOST_SHAPES
    assert [u.why for u in unread] == [f"over {MOST_SHAPES} shapes"] * 2
    notes = "\n".join(["# a note"] * (MOST_NOTES + 1) + ["circle 1 1 1 fill #000"])
    painting, unread = read_painting(notes)
    assert len(painting.lines) == MOST_NOTES + 1
    assert [u.why for u in unread] == [f"over {MOST_NOTES} notes"]
    points = " ".join(["0 0"] * (MOST_POINTS + 1))
    _, [unread] = read_painting(f"circle 1 1 1 fill #000\nline {points} stroke #000")
    assert unread.why == f"a line takes 2 to {MOST_POINTS} points"
    painting, _ = read_painting("# " + "x" * 300 + "\ncircle 1 1 1 fill #000")
    assert len(painting.lines[0]) == MOST_NOTE_CHARS


def test_it_is_mended_by_lines_taken_out_and_lines_added_over_the_rest():
    painting, _ = read_painting(HILL)
    mended, unread = revised(
        painting,
        {3: ""},
        "background #102030\nstar 1 2\nrectangle 0 0 10 10 fill #fff",
    )
    assert mended.background == "#102030"
    assert [line if isinstance(line, str) else line.kind for line in mended.lines] == [
        "# the hill",
        "blob",
        "rectangle",
    ]
    assert [(u.number, u.why) for u in unread] == [(2, '"star" is not a shape')]
    # Left as it was, it keeps its background.
    assert revised(painting, {}, "")[0] == painting


def test_a_line_changed_keeps_its_place_among_the_layers():
    painting, _ = read_painting(HILL)
    mended, unread = revised(
        painting,
        {1: "# the hill, softer", 2: "blob 0 700 500 600 1000 700 fill #7fa060"},
        "",
    )
    assert unread == []
    note, hill, sun = mended.lines
    assert note == "# the hill, softer"
    assert hill.fill == "#7fa060" and hill.numbers[:2] == (0, 700)
    # The sun is still over the hill, as before.
    assert sun.kind == "circle"


def test_a_change_that_cannot_be_read_leaves_the_line_as_it_was():
    painting, _ = read_painting(HILL)
    mended, unread = revised(painting, {3: "circle 1 1", 2: "background #000"}, "")
    assert mended == painting
    assert [(u.number, u.line) for u in unread] == [
        (2, "background #000"),
        (3, "circle 1 1"),
    ]
    # A number that is no line changes nothing.
    assert revised(painting, {9: "circle 1 1 1 fill #000"}, "") == (painting, [])


def test_mending_it_away_to_nothing_is_not_kept():
    painting, _ = read_painting(HILL)
    with pytest.raises(PaintingError):
        revised(painting, {2: "", 3: " "}, "")


def test_mending_keeps_to_the_most_shapes():
    painting, _ = read_painting(
        "\n".join(["# a note"] + ["circle 1 1 1 fill #000"] * MOST_SHAPES)
    )
    mended, [unread] = revised(painting, {}, "circle 2 2 2 fill #fff")
    assert len(mended.shapes) == MOST_SHAPES
    assert unread.why == f"over {MOST_SHAPES} shapes"
    # Nor can a note become one more shape.
    mended, [unread] = revised(painting, {1: "circle 2 2 2 fill #fff"}, "")
    assert len(mended.shapes) == MOST_SHAPES
    assert (unread.number, unread.why) == (1, f"over {MOST_SHAPES} shapes")


def test_it_is_painted_from_numbers_and_colors_alone():
    painting, _ = read_painting(
        HILL
        + "\nrectangle 600 650 700 800 fill #8b5a3c turn 15"
        + "\ncurve 120 300 220 260 320 300 stroke #445566 6"
        + "\npolygon 10 10 20 10 15 20 fill #000"
    )
    made = svg(painting)
    assert made.startswith(f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}"')
    assert '<rect width="1000" height="1000" fill="#e9eef2"/>' in made
    assert 'transform="rotate(15 650 725)"' in made
    assert '<path d="M 120 300 C' in made
    assert 'stroke-linecap="round"' in made
    # Its notes are never painted.
    assert "the hill" not in made
    picture = painted(painting)
    assert (picture[:4], picture[8:12]) == (b"RIFF", b"WEBP")
    with Image.open(io.BytesIO(picture)) as shown:
        assert (shown.format, shown.size) == ("WEBP", (SIZE, SIZE))
    # A painting always comes out the same.
    assert painted(painting) == picture


def test_it_is_painted_as_a_painting_is_its_brush_seeded_from_itself():
    painting, _ = read_painting(HILL)
    made = svg(painting)
    # Its shapes through the brush, over its background; the canvas over all.
    background = made.index('fill="#e9eef2"/>')
    brush = made.index('<g filter="url(#brush)">')
    shapes = made.index("<path")
    canvas = made.index('filter="url(#canvas)"')
    assert background < brush < shapes < canvas
    assert f'scale="{BRUSH_EDGES:g}"' in made
    assert f'k2="{BRUSHWORK:g}"' in made
    assert f"0 0 0 {CANVAS_WEAVE:g} 0" in made
    # Its own brush: the same for the same painting, another for another.
    seed = re.search(r'seed="(\d+)"', made)[1]
    assert re.search(r'seed="(\d+)"', svg(read_painting(HILL)[0]))[1] == seed
    other = svg(read_painting(HILL + "\ncircle 1 1 1 fill #000")[0])
    assert re.search(r'seed="(\d+)"', other)[1] != seed


def test_a_note_that_looks_like_markup_never_reaches_the_picture():
    painting, _ = read_painting("# </svg><script>x</script>\ncircle 1 1 1 fill #000")
    assert "<script>" not in svg(painting)
    assert painting.text().splitlines()[1] == "# </svg><script>x</script>"


def test_a_subject_is_compared_by_the_words_that_say_what_it_is():
    assert subject_words("The Cats in the Garden") == {"cat", "garden"}
    assert subject_words("a moss-covered stone") == {"moss", "covered", "stone"}
    # A word ending in ss is not a plural.
    assert subject_words("grass") == {"grass"}


def test_a_word_in_enough_of_its_last_paintings_rests():
    assert resting(["a sleeping cat", "the moon", "cats at play"]) == {"cat"}
    assert resting(["a cat", "the moon"]) == frozenset()


AT = datetime(2026, 12, 2, 10).astimezone()


def test_it_paints_at_most_a_few_times_a_real_day():
    # At four times the real pace, a town day is a quarter of a real one.
    def real_time(town: datetime) -> datetime:
        return AT + (town - AT) / 4

    goes = [AT - timedelta(hours=h) for h in range(MOST_A_DAY - 1)]
    assert room_to_paint(goes, AT, real_time)
    goes.append(AT - timedelta(hours=MOST_A_DAY))
    assert not room_to_paint(goes, AT, real_time)
    # Eight town hours on is only two real hours on: still the same real day.
    assert not room_to_paint(goes, AT + timedelta(hours=8), real_time)
    # The next real day, there is room again.
    assert room_to_paint(goes, AT + timedelta(days=4), real_time)


def test_a_painting_is_its_background_and_its_lines():
    painting = Painting(
        "#ffffff", ("# a note", Shape("circle", (1, 1, 1), fill="#000000"))
    )
    assert painting.text() == "background #ffffff\n# a note\ncircle 1 1 1 fill #000000"
