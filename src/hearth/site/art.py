"""The town's art: a fixed palette, and tiles and objects drawn as grids of the
palette's characters.

Every color the town shows is one of the palette's, so art from anywhere else is
recolored into it first. A tile is TILE pixels square, one character per pixel: a
palette character, or CLEAR for a clear pixel. An object (a den, a bench) is drawn the
same way over the tiles, a whole number of tiles wide and high. A grid may also have
SHADE pixels: not a color, but a see-through dark that the page lays over whatever
is under them, for the shadows things cast. The art is read and checked here, so a
mistake in a grid is caught when hearth starts rather than in the browser, and it is
handed to the Town page as JSON.

The resident's own pictures are its look, in a file of their own: those hearth comes
with are in art/creatures/, one for each kind of creature, and an owner may draw one
of their own beside the identity file. The identity file names the look, or else its
species does (see find_look). A look's frames join the sprites, and its pictures of
furniture with the resident asleep in it ("bed asleep") join the objects.
"""

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from hearth.config import PROJECT_ROOT
from hearth.errors import HearthError

ART_DIR = PROJECT_ROOT / "art"
LOOKS_DIR = ART_DIR / "creatures"
TILE = 32
CLEAR = "."
SHADE = "-"
# An object is at most this many tiles wide or high.
MAX_OBJECT_TILES = 8
# What every look draws: a frame to stand in, one to walk in, and its face, shown
# over the place it is in while it is indoors and the town is shown. (The poses the
# map uses, and its bed in use, are checked with the map.)
LOOK_NEEDS = ("resident idle 1", "resident walk 1", "inside")
# The ending of a look's picture of furniture with the resident asleep in it ("bed
# asleep"). A look's own frames are named "resident ..." or "inside" (FRAMES); any
# other picture in it is furniture with the resident in it, asleep or doing
# something (see rooms.toml's in_bed and seats), standing in for that furniture,
# so it joins the objects.
IN_USE = " asleep"
FRAMES = ("resident ", "inside")

_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_HEADING = re.compile(r"== *(.+?) *==")
_SIZED = re.compile(r"(.+?) +(\d+)x(\d+)")
_LOOK_NAME = re.compile(r"[a-z0-9][a-z0-9 _-]*")


class ArtError(HearthError):
    """The art cannot be used as it is."""


@dataclass(frozen=True, slots=True)
class Sprite:
    """An object's picture: `width` by `height` whole tiles, as its rows of
    characters."""

    width: int
    height: int
    rows: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Art:
    """The palette, as each character's color; the tiles by name, each as its rows
    of characters; the objects by name; and the sprites, the resident's frames and
    what shows over it, drawn as the objects are."""

    palette: Mapping[str, str]
    tiles: Mapping[str, tuple[str, ...]]
    objects: Mapping[str, Sprite] = field(default_factory=dict)
    sprites: Mapping[str, Sprite] = field(default_factory=dict)

    def to_json(self) -> bytes:
        """The art as the Town page gets it."""
        return json.dumps(
            {
                "tile": TILE,
                "palette": dict(self.palette),
                "tiles": {name: list(rows) for name, rows in self.tiles.items()},
                "objects": _sprites_json(self.objects),
                "sprites": _sprites_json(self.sprites),
            }
        ).encode("utf-8")


def _sprites_json(sprites: Mapping[str, Sprite]) -> dict[str, object]:
    return {
        name: {"width": s.width, "height": s.height, "rows": list(s.rows)}
        for name, s in sprites.items()
    }


def load_art(look: Path, directory: Path = ART_DIR) -> Art:
    """The art in `directory`: its palette.toml, tiles.txt, objects.txt and
    sprites.txt, with the resident's look, in the file `look` (see find_look)."""
    try:
        with (directory / "palette.toml").open("rb") as file:
            palette = parse_palette(tomllib.load(file))
        tiles = parse_tiles(
            (directory / "tiles.txt").read_text(encoding="utf-8"), palette
        )
        objects = parse_objects(
            (directory / "objects.txt").read_text(encoding="utf-8"), palette
        )
        sprites = parse_objects(
            (directory / "sprites.txt").read_text(encoding="utf-8"), palette
        )
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ArtError(f"Could not read the art in {directory}: {error}") from None
    try:
        drawn = parse_objects(look.read_text(encoding="utf-8"), palette)
    except OSError as error:
        raise ArtError(f"Could not read the look in {look}: {error}") from None
    except ArtError as error:
        raise ArtError(f"In the look {look.name}: {error}") from None
    frames = {name: s for name, s in drawn.items() if name.startswith(FRAMES)}
    in_use = {name: s for name, s in drawn.items() if name not in frames}
    clash = sorted(set(drawn) & (set(sprites) | set(objects)))
    if clash:
        raise ArtError(
            f"The look {look.name} draws {clash}, which the town's art draws already."
        )
    missing = [name for name in LOOK_NEEDS if name not in frames]
    if missing:
        raise ArtError(f"The look {look.name} needs {missing} drawn.")
    return Art(palette, tiles, {**objects, **in_use}, {**sprites, **frames})


def find_look(
    look: str | None,
    species: str,
    beside: Path | None = None,
    looks: Path = LOOKS_DIR,
) -> Path:
    """The file of the resident's look: the one the identity file names (`look`),
    or else the one for its species, as "<name>.txt", in lower case; an owner's own,
    `beside` the identity file, before the ones hearth comes with, in `looks`."""
    name = (look or species).lower()
    # Only a plain name is looked for, so the identity file cannot point elsewhere.
    for folder in (beside, looks) if _LOOK_NAME.fullmatch(name) else ():
        if folder is not None and (folder / f"{name}.txt").is_file():
            return folder / f"{name}.txt"
    have = sorted(path.stem for path in looks.glob("*.txt"))
    wanted = f"the look {look!r}" if look else f"a look for a {species}"
    raise ArtError(
        f"There is no file for {wanted}: draw one as {name}.txt beside the identity "
        f"file, or name one of hearth's looks there (look = ...): {have}."
    )


def parse_palette(data: Mapping[str, object]) -> dict[str, str]:
    """Each palette character's color, from the palette's [colors] table."""
    colors = data.get("colors")
    if not isinstance(colors, dict) or not colors:
        raise ArtError("The palette needs a [colors] table with at least one color.")
    palette = {}
    for char, color in colors.items():
        # "#" starts a comment and "=" a heading in the art files, so neither can
        # stand for a color.
        if len(char) != 1 or char in (CLEAR, SHADE, "#", "=") or char.isspace():
            raise ArtError(
                f"Palette characters are single characters other than {CLEAR!r}, "
                f"{SHADE!r}, '#' and '=', not {char!r}."
            )
        hex_color = color.get("hex") if isinstance(color, dict) else None
        if not isinstance(hex_color, str) or not _HEX.fullmatch(hex_color):
            raise ArtError(f"The color for {char!r} needs a hex like '#2f2a35'.")
        palette[char] = hex_color.lower()
    return palette


def parse_tiles(text: str, palette: Mapping[str, str]) -> dict[str, tuple[str, ...]]:
    """The tiles in a tiles file: each a "== name ==" line, then TILE rows of TILE
    characters, each in the palette, CLEAR or SHADE. Comments ("#") and blank lines
    are skipped."""
    grids = _grids(text, palette, "tile")
    return {name: sprite.rows for name, sprite in grids.items()}


def parse_objects(text: str, palette: Mapping[str, str]) -> dict[str, Sprite]:
    """The objects in an objects file, drawn as tiles are, each after a
    "== name WxH ==" line giving its size in whole tiles."""
    return _grids(text, palette, "object")


def _grids(
    text: str, palette: Mapping[str, str], kind: Literal["tile", "object"]
) -> dict[str, Sprite]:
    """The named grids in a file of tiles, each one tile, or of objects, each
    sized in its heading."""
    grids: dict[str, Sprite] = {}
    rows: dict[str, list[str]] = {}
    name: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        heading = _HEADING.fullmatch(line.strip())
        if heading:
            name, width, height = heading.group(1), 1, 1
            if kind == "object":
                size = _SIZED.fullmatch(name)
                if size is None:
                    raise ArtError(
                        f"Line {number}: an object's name needs its size in tiles, "
                        "like 'den 3x3'."
                    )
                name, width, height = size[1], int(size[2]), int(size[3])
                if not (
                    1 <= width <= MAX_OBJECT_TILES and 1 <= height <= MAX_OBJECT_TILES
                ):
                    raise ArtError(
                        f"Line {number}: an object is 1 to {MAX_OBJECT_TILES} tiles "
                        "wide and high."
                    )
            if name in grids:
                raise ArtError(f"Line {number}: the {kind} {name!r} is drawn twice.")
            grids[name] = Sprite(width, height, ())
            rows[name] = []
            continue
        if name is None:
            raise ArtError(f"Line {number}: a row before any {kind}'s name.")
        pixels = grids[name].width * TILE
        if len(line) != pixels:
            raise ArtError(f"Line {number}: a row is {pixels} pixels, not {len(line)}.")
        strange = sorted(
            {
                char
                for char in line
                if char not in (CLEAR, SHADE) and char not in palette
            }
        )
        if strange:
            raise ArtError(f"Line {number}: {''.join(strange)!r} not in the palette.")
        rows[name].append(line)
    for name, sprite in grids.items():
        high = sprite.height * TILE
        if len(rows[name]) != high:
            raise ArtError(
                f"The {kind} {name!r} has {len(rows[name])} rows, not {high}."
            )
    return {
        name: Sprite(sprite.width, sprite.height, tuple(rows[name]))
        for name, sprite in grids.items()
    }
