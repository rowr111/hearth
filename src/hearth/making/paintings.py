"""Painting at the workshop's easel (see the loop's _paint and thinking.painting):
what a painting is, how it is read and checked, and how it is painted.

A painting is written as plain text, a line for each shape, painted in order, each
over the ones before, on a square canvas SIZE across, (0, 0) at its top left:

    background #f4efe4
    # the hill
    blob 0 700 300 560 700 600 1000 690 1000 1000 0 1000 fill #7a9a5a
    ellipse 500 420 160 120 fill #cc9966 stroke #3a2a20 6 turn -10 opacity 0.9
    line 100 100 300 160 stroke #222222 4

Its shapes (SHAPES), each with its numbers first:

    rectangle X1 Y1 X2 Y2   two opposite corners
    ellipse X Y RX RY       its middle, and how far it reaches across and down
    circle X Y R            its middle, and how far it reaches
    polygon X Y X Y X Y...  three or more corners, joined by straight sides
    line X Y X Y...         two or more points, joined by straight lines
    curve X Y X Y...        two or more points, joined by one smooth line
    blob X Y X Y X Y...     three or more points, joined by one smooth line all
                            the way round

and then, in any order, what it looks like: `fill COLOR` (not for a line or a
curve), `stroke COLOR [WIDTH]` (its outline, or for a line or a curve the line
itself, DEFAULT_WIDTH wide unless it says), `opacity N` (from 0, unseen, to 1, the
default), and, for a rectangle or an ellipse, `turn DEGREES` (clockwise, about its
middle). A shape needs a fill or a stroke, and a line or a curve a stroke. Colors
are any color, written as #rgb or #rrggbb; `fill none` or `stroke none` says it has
none, as leaving it out does. `background COLOR`, at most once, colors
the whole canvas first (DEFAULT_BACKGROUND unless it says). A line beginning with #
is a note to itself, kept with the painting but never painted.

Reading a painting (read_painting) keeps every line it can, and says which it could
not, and why, so the resident can be shown and mend them; within limits kept here,
in code, whatever it writes: at most MOST_SHAPES shapes, MOST_POINTS points to a
shape and MOST_NOTES notes, numbers within MARGIN of the canvas, and so on (see the
constants). What is kept is written back the same way, the one way each shape is
written (Painting.text), and painted from that alone (painted): an SVG made here, of
numbers and colors only, which resvg paints, SIZE pixels across, kept as a WebP
(PICTURE_TYPE), as small as a flat picture though it is full of brushwork. Nothing
it writes is ever run, or shown as anything but a picture.

It is painted the same way every time, so no way of painting is asked of the
resident: its shapes with a brush's slightly uneven edges (BRUSH_EDGES), streaks
and grain through their color (BRUSHWORK), and a canvas's faint weave over all
(CANVAS_WEAVE). The brush's wander is seeded from the painting itself, so a
painting always comes out the same, and the picture the resident looks at is the
one kept.

Some limits are on painting itself, also kept here: at most MOST_A_DAY goes at the
easel in a real day (not a town day; see room_to_paint), kept or not, as each costs,
and, so one subject does not take
over, a word of a subject may be in at most SUBJECT_LIMIT of the last
SUBJECTS_COMPARED paintings' subjects (see resting): past that, the word rests until
older paintings make room for it again.
"""

import hashlib
import io
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import resvg_py
from PIL import Image

from hearth.town.clock import to_local

SIZE = 1000
# How far beyond the canvas a point may be, so a shape can run off its edge.
MARGIN = 500
DEFAULT_BACKGROUND = "#ffffff"
DEFAULT_WIDTH = 4.0
MOST_WIDTH = 100.0
MOST_SHAPES = 400
MOST_POINTS = 100
MOST_NOTES = 100
MOST_NOTE_CHARS = 100
# How many lines a painting may be, notes and all, before the rest is not read.
MOST_LINES = MOST_SHAPES + MOST_NOTES + 1

# How it is painted (see the module): how many pixels a shape's edge may wander, as
# a brush's does; how strongly its color is streaked; and how much of the canvas's
# weave shows. And the picture's kind, its file's ending, and its WebP quality.
BRUSH_EDGES = 3.0
BRUSHWORK = 0.45
CANVAS_WEAVE = 0.3
PICTURE_TYPE = "image/webp"
PICTURE_SUFFIX = ".webp"
PICTURE_QUALITY = 85

MOST_A_DAY = 3
MOST_SUBJECT_CHARS = 60
SUBJECT_LIMIT = 2
SUBJECTS_COMPARED = 6
# Words that say nothing of what a subject is, and so never rest.
SMALL_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "my",
        "of",
        "off",
        "on",
        "or",
        "out",
        "over",
        "the",
        "to",
        "under",
        "up",
        "with",
    ]
)

# Each shape's numbers: how many (a fixed count), or how many points at least.
FIXED = {"rectangle": 4, "ellipse": 4, "circle": 3}
LEAST_POINTS = {"polygon": 3, "line": 2, "curve": 2, "blob": 3}
SHAPES = (*FIXED, *LEAST_POINTS)
# The shapes that are open lines, so have no fill; and those that may turn.
OPEN = frozenset({"line", "curve"})
TURNING = frozenset({"rectangle", "ellipse"})

COLOR = re.compile(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})")
# What a fill or a stroke may say instead of a color, for none at all.
NONE = "none"


class PaintingError(ValueError):
    """A painting that cannot be kept: why, in a sentence."""


@dataclass(frozen=True, slots=True)
class Shape:
    """One shape: its kind (one of SHAPES), its numbers, as its kind takes them,
    and what it looks like. `fill` and `stroke` are colors as #rrggbb, or None for
    none."""

    kind: str
    numbers: tuple[float, ...]
    fill: str | None = None
    stroke: str | None = None
    width: float = DEFAULT_WIDTH
    opacity: float = 1.0
    turn: float = 0.0

    def text(self) -> str:
        """The shape as a line of a painting, written the one way it is kept."""
        words = [self.kind, *(_number(n) for n in self.numbers)]
        if self.fill is not None:
            words += ["fill", self.fill]
        if self.stroke is not None:
            words += ["stroke", self.stroke, _number(self.width)]
        if self.opacity != 1.0:
            words += ["opacity", _number(self.opacity, 2)]
        if self.turn:
            words += ["turn", _number(self.turn)]
        return " ".join(words)


@dataclass(frozen=True, slots=True)
class Painting:
    """A painting: its background, and its lines in order, each a shape or a note
    to itself (a str, its # included)."""

    background: str
    lines: tuple[Shape | str, ...]

    @property
    def shapes(self) -> tuple[Shape, ...]:
        return tuple(line for line in self.lines if isinstance(line, Shape))

    def text(self) -> str:
        """The painting as it is kept: its background, then each line in order."""
        lines = [f"background {self.background}"]
        lines += [line if isinstance(line, str) else line.text() for line in self.lines]
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Unread:
    """A line of a painting that could not be read: which line (counting from 1),
    what it said, and why, in a few words."""

    number: int
    line: str
    why: str


def read_painting(text: str) -> tuple[Painting, list[Unread]]:
    """A painting from its text, and each line of it that could not be read, and
    why. Raises PaintingError if it has no shape that could be read."""
    background, lines, unread = _read_lines(text)
    painting = Painting(background or DEFAULT_BACKGROUND, tuple(lines))
    if not painting.shapes:
        raise PaintingError("A painting needs at least one shape that can be painted.")
    return painting, unread


def revised(
    painting: Painting, changes: Mapping[int, str], add: str
) -> tuple[Painting, list[Unread]]:
    """`painting` mended: each of its lines numbered in `changes` (counting from
    1, as Painting.lines are, the background not counted) changed in its place,
    among the layers, to what `changes` says it becomes, or taken out if that is
    empty; and the lines of `add` painted over all the rest, a background among
    them coloring the canvas instead. With each line that could not be read, and
    why: a change by the number of the line it was to change (which then stays as
    it was), and an added line numbered as in `add`. Raises PaintingError if no
    shape would be left."""
    kept: list[Shape | str] = []
    unread: list[Unread] = []
    shapes = len(painting.shapes)
    for number, line in enumerate(painting.lines, start=1):
        if number not in changes:
            kept.append(line)
            continue
        becomes = changes[number].strip()
        if not becomes:
            shapes -= isinstance(line, Shape)
            continue
        try:
            changed = _read_line(becomes)
            if isinstance(changed, Shape) and not isinstance(line, Shape):
                if shapes >= MOST_SHAPES:
                    raise PaintingError(f"over {MOST_SHAPES} shapes")
                shapes += 1
            elif isinstance(line, Shape) and not isinstance(changed, Shape):
                shapes -= 1
            kept.append(changed)
        except PaintingError as error:
            unread.append(Unread(number, becomes, str(error)))
            kept.append(line)
    background, added, added_unread = _read_lines(add, shapes, len(kept) - shapes)
    mended = Painting(background or painting.background, (*kept, *added))
    if not mended.shapes:
        raise PaintingError("A painting needs at least one shape that can be painted.")
    return mended, unread + added_unread


def _read_line(line: str) -> Shape | str:
    """One line in place of another: a shape, or a note to itself (its # and all,
    cut to MOST_NOTE_CHARS). Raises PaintingError, with why, if it cannot be read,
    or is a background, which is not a line in its place but the canvas's color."""
    if line.startswith("#"):
        return line[:MOST_NOTE_CHARS]
    words = line.split()
    if words[0].lower() == "background":
        raise PaintingError("a background is added, not changed in a line's place")
    return _shape(words)


def _read_lines(
    text: str, shapes: int = 0, notes: int = 0
) -> tuple[str | None, list[Shape | str], list[Unread]]:
    """The background `text` gives, if any, its lines that could be read, and
    each that could not, and why; past `shapes` shapes and `notes` notes there
    already."""
    background: str | None = None
    lines: list[Shape | str] = []
    unread: list[Unread] = []
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        if number > MOST_LINES:
            unread.append(Unread(number, line, f"past the first {MOST_LINES} lines"))
            continue
        if line.startswith("#"):
            if notes >= MOST_NOTES:
                unread.append(Unread(number, line, f"over {MOST_NOTES} notes"))
                continue
            notes += 1
            lines.append(line[:MOST_NOTE_CHARS])
            continue
        try:
            words = line.split()
            if words[0].lower() == "background":
                if background is not None:
                    raise PaintingError("a second background")
                if len(words) != 2:
                    raise PaintingError("a background is one color")
                background = _color(words[1])
                continue
            if shapes >= MOST_SHAPES:
                raise PaintingError(f"over {MOST_SHAPES} shapes")
            lines.append(_shape(words))
            shapes += 1
        except PaintingError as error:
            unread.append(Unread(number, line, str(error)))
    return background, lines, unread


def _shape(words: Sequence[str]) -> Shape:
    """A shape from the words of its line; raises PaintingError, with why, if it
    cannot be read."""
    kind = words[0].lower()
    if kind not in SHAPES:
        raise PaintingError(f'"{words[0]}" is not a shape')
    at = 1
    numbers: list[float] = []
    while at < len(words) and _is_number(words[at]):
        numbers.append(float(words[at]))
        at += 1
    _check_numbers(kind, numbers)
    fill = stroke = None
    width, opacity, turn = DEFAULT_WIDTH, 1.0, 0.0
    seen: set[str] = set()
    while at < len(words):
        option = words[at].lower()
        if option in seen:
            raise PaintingError(f"{option} said twice")
        seen.add(option)
        match option:
            case "fill":
                value = _next(words, at, option)
                at += 2
                if value.lower() == NONE:
                    continue
                if kind in OPEN:
                    raise PaintingError(f"a {kind} has no fill")
                fill = _color(value)
            case "stroke":
                value = _next(words, at, option)
                at += 2
                if value.lower() == NONE:
                    # Any width after it says nothing.
                    if at < len(words) and _is_number(words[at]):
                        at += 1
                    continue
                stroke = _color(value)
                if at < len(words) and _is_number(words[at]):
                    width = float(words[at])
                    if not 0 < width <= MOST_WIDTH:
                        raise PaintingError(
                            f"a stroke's width is over 0, up to {MOST_WIDTH:g}"
                        )
                    at += 1
            case "opacity":
                opacity = _number_after(words, at, option)
                if not 0 <= opacity <= 1:
                    raise PaintingError("opacity is from 0 to 1")
                at += 2
            case "turn":
                if kind not in TURNING:
                    raise PaintingError(f"a {kind} does not turn")
                turn = _number_after(words, at, option)
                if not -360 <= turn <= 360:
                    raise PaintingError("a turn is from -360 to 360 degrees")
                at += 2
            case _:
                raise PaintingError(f'"{words[at]}" is not something a shape has')
    if fill is None and stroke is None:
        raise PaintingError(
            "it needs a stroke" if kind in OPEN else "it needs a fill or a stroke"
        )
    return Shape(kind, tuple(numbers), fill, stroke, width, opacity, turn)


def _check_numbers(kind: str, numbers: Sequence[float]) -> None:
    """Raises PaintingError if a `kind` of shape cannot have these numbers."""
    if kind in FIXED:
        if len(numbers) != FIXED[kind]:
            raise PaintingError(f"a {kind} takes {FIXED[kind]} numbers")
        places, sizes = numbers[:2], numbers[2:]
        if kind == "rectangle":
            places, sizes = numbers, ()
    else:
        least = LEAST_POINTS[kind]
        if len(numbers) % 2:
            raise PaintingError("its points need two numbers each")
        if not least <= len(numbers) // 2 <= MOST_POINTS:
            raise PaintingError(f"a {kind} takes {least} to {MOST_POINTS} points")
        places, sizes = numbers, ()
    if any(not -MARGIN <= n <= SIZE + MARGIN for n in places):
        raise PaintingError(
            f"a point is too far off the canvas (from -{MARGIN} to {SIZE + MARGIN})"
        )
    if any(not 0 < n <= SIZE + MARGIN for n in sizes):
        raise PaintingError(f"a size is over 0, up to {SIZE + MARGIN}")


def _next(words: Sequence[str], at: int, option: str) -> str:
    if at + 1 >= len(words):
        raise PaintingError(f"{option} needs something after it")
    return words[at + 1]


def _number_after(words: Sequence[str], at: int, option: str) -> float:
    word = _next(words, at, option)
    if not _is_number(word):
        raise PaintingError(f"{option} needs a number")
    return float(word)


def _is_number(word: str) -> bool:
    try:
        return math.isfinite(float(word))
    except ValueError:
        return False


def _color(word: str) -> str:
    """A color as #rrggbb, from #rgb or #rrggbb; raises PaintingError for anything
    else."""
    word = word.lower()
    if not COLOR.fullmatch(word):
        raise PaintingError(f'"{word}" is not a color (#rgb or #rrggbb)')
    if len(word) == 4:
        word = "#" + "".join(char * 2 for char in word[1:])
    return word


def _number(value: float, places: int = 1) -> str:
    """A number as a painting writes it: rounded, with no needless zeros."""
    rounded = round(value, places)
    return f"{rounded:g}" if rounded else "0"


# --- Painting --------------------------------------------------------------------


def svg(painting: Painting) -> str:
    """The painting as an SVG: numbers and colors alone, made here, never anything
    it wrote as it was; its background, its shapes painted with a brush, and the
    canvas's weave over all (see the module)."""
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" '
            f'viewBox="0 0 {SIZE} {SIZE}">'
        ),
        _brush_and_canvas(_seed(painting)),
        f'<rect width="{SIZE}" height="{SIZE}" fill="{painting.background}"/>',
        '<g filter="url(#brush)">',
    ]
    parts += [_element(shape) for shape in painting.shapes]
    parts += [
        "</g>",
        f'<rect width="{SIZE}" height="{SIZE}" fill="#000000" filter="url(#canvas)"/>',
        "</svg>",
    ]
    return "\n".join(parts)


def painted(painting: Painting) -> bytes:
    """The painting painted, SIZE pixels across, as a WebP."""
    png = resvg_py.svg_to_bytes(svg_string=svg(painting), skip_system_fonts=True)
    kept = io.BytesIO()
    with Image.open(io.BytesIO(bytes(png))) as picture:
        picture.convert("RGB").save(kept, "WEBP", quality=PICTURE_QUALITY)
    return kept.getvalue()


def _seed(painting: Painting) -> int:
    """Where the brush's wander begins for `painting`: its own, from its text."""
    digest = hashlib.sha256(painting.text().encode("utf-8")).digest()
    return int.from_bytes(digest[:2], "big")


def _brush_and_canvas(seed: int) -> str:
    """The filters a painting is painted through (see the module): `brush` moves its
    shapes' edges by a soft noise, then streaks their color mostly across and
    grains it finely, each within the shapes alone; `canvas` is the weave, two
    fine noises crossed, laid faintly over all."""
    return f"""<defs>
<filter id="brush" x="-5%" y="-5%" width="110%" height="110%" color-interpolation-filters="sRGB">
<feTurbulence type="fractalNoise" baseFrequency="0.018" numOctaves="3" seed="{seed}" result="wander"/>
<feDisplacementMap in="SourceGraphic" in2="wander" scale="{BRUSH_EDGES:g}" xChannelSelector="R" yChannelSelector="G" result="edged"/>
<feTurbulence type="fractalNoise" baseFrequency="0.004 0.09" numOctaves="2" seed="{seed + 1}" result="streaks"/>
<feColorMatrix in="streaks" type="matrix" values="0 0 0 0 0.5 0 0 0 0 0.5 0 0 0 0 0.5 0.33 0.33 0.33 0 -0.5" result="streaked"/>
<feTurbulence type="fractalNoise" baseFrequency="0.7" numOctaves="1" seed="{seed + 2}" result="grain"/>
<feColorMatrix in="grain" type="matrix" values="0 0 0 0 0.5 0 0 0 0 0.5 0 0 0 0 0.5 0.5 0.5 0.5 0 -0.75" result="grained"/>
<feComposite in="streaked" in2="edged" operator="in" result="streaks-in"/>
<feComposite in="grained" in2="edged" operator="in" result="grain-in"/>
<feBlend in="streaks-in" in2="edged" mode="soft-light" result="softened"/>
<feComposite in="streaks-in" in2="softened" operator="arithmetic" k1="0" k2="{BRUSHWORK:g}" k3="1" k4="0" result="brushed"/>
<feBlend in="grain-in" in2="brushed" mode="overlay"/>
</filter>
<filter id="canvas" x="0" y="0" width="100%" height="100%">
<feTurbulence type="turbulence" baseFrequency="0.9 0.06" numOctaves="1" seed="{seed + 3}" result="warp"/>
<feTurbulence type="turbulence" baseFrequency="0.06 0.9" numOctaves="1" seed="{seed + 4}" result="weft"/>
<feBlend in="warp" in2="weft" mode="multiply" result="weave"/>
<feColorMatrix in="weave" type="matrix" values="0 0 0 0 0.35 0 0 0 0 0.3 0 0 0 0 0.25 0 0 0 {CANVAS_WEAVE:g} 0"/>
</filter>
</defs>"""


def _element(shape: Shape) -> str:
    n = [_number(value) for value in shape.numbers]
    match shape.kind:
        case "rectangle":
            x1, y1, x2, y2 = shape.numbers
            x, y = min(x1, x2), min(y1, y2)
            width, height = abs(x2 - x1), abs(y2 - y1)
            middle = (x + width / 2, y + height / 2)
            element = (
                f'<rect x="{_number(x)}" y="{_number(y)}" width="{_number(width)}" '
                f'height="{_number(height)}"'
            )
        case "ellipse":
            middle = shape.numbers[0], shape.numbers[1]
            element = f'<ellipse cx="{n[0]}" cy="{n[1]}" rx="{n[2]}" ry="{n[3]}"'
        case "circle":
            middle = shape.numbers[0], shape.numbers[1]
            element = f'<circle cx="{n[0]}" cy="{n[1]}" r="{n[2]}"'
        case "polygon" | "line":
            middle = (0.0, 0.0)
            tag = "polygon" if shape.kind == "polygon" else "polyline"
            element = f'<{tag} points="{" ".join(n)}"'
        case _:
            middle = (0.0, 0.0)
            points = list(zip(shape.numbers[::2], shape.numbers[1::2], strict=True))
            element = f'<path d="{_smooth(points, closed=shape.kind == "blob")}"'
    element += f' fill="{shape.fill or "none"}"'
    if shape.stroke is not None:
        element += (
            f' stroke="{shape.stroke}" stroke-width="{_number(shape.width)}"'
            ' stroke-linecap="round" stroke-linejoin="round"'
        )
    if shape.opacity != 1.0:
        element += f' opacity="{_number(shape.opacity, 2)}"'
    if shape.turn:
        element += (
            f' transform="rotate({_number(shape.turn)} {_number(middle[0])} '
            f'{_number(middle[1])})"'
        )
    return element + "/>"


def _smooth(points: Sequence[tuple[float, float]], closed: bool) -> str:
    """A path through every point, smoothly (Catmull-Rom, as Bezier curves), round
    and back to the first if `closed`."""
    count = len(points)

    def at(index: int) -> tuple[float, float]:
        if closed:
            return points[index % count]
        return points[min(max(index, 0), count - 1)]

    path = [f"M {_number(points[0][0])} {_number(points[0][1])}"]
    for index in range(count if closed else count - 1):
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = (
            at(index - 1),
            at(index),
            at(index + 1),
            at(index + 2),
        )
        first = (x1 + (x2 - x0) / 6, y1 + (y2 - y0) / 6)
        second = (x2 - (x3 - x1) / 6, y2 - (y3 - y1) / 6)
        path.append(
            "C " + " ".join(_number(value) for value in (*first, *second, x2, y2))
        )
    if closed:
        path.append("Z")
    return " ".join(path)


# --- Limits on painting ------------------------------------------------------------


def subject_words(subject: str) -> frozenset[str]:
    """The words of a subject that say what it is, as compared: in one case, with
    a plural's s taken off ("cats" is "cat"), and none of the SMALL_WORDS."""
    words = re.findall(r"[^\W_]+", subject.casefold())
    return frozenset(
        word[:-1]
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss")
        else word
        for word in words
        if word not in SMALL_WORDS
    )


def resting(recent: Iterable[str]) -> frozenset[str]:
    """The subject words that rest for now: each in SUBJECT_LIMIT or more of the
    `recent` subjects (the last SUBJECTS_COMPARED paintings')."""
    counts = Counter(word for subject in recent for word in subject_words(subject))
    return frozenset(word for word, count in counts.items() if count >= SUBJECT_LIMIT)


def room_to_paint(
    goes: Sequence[datetime], now: datetime, real_time: Callable[[datetime], datetime]
) -> bool:
    """Whether it may paint again at `now` (town time): fewer than MOST_A_DAY of its
    last goes at the easel, had at the town moments `goes`, were on the real day it
    is now, by the local clock. `real_time` is the real moment of a town moment."""
    today = to_local(real_time(now)).date()
    goes_today = sum(1 for at in goes if to_local(real_time(at)).date() == today)
    return goes_today < MOST_A_DAY
