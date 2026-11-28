"""The town's art: a fixed palette, and tiles drawn as grids of the palette's
characters.

Every color the town shows is one of the palette's, so art from anywhere else is
recolored into it first. A tile is TILE pixels square, one character per pixel: a
palette character, or CLEAR for a clear pixel. The art is read and checked here, so a
mistake in a grid is caught when hearth starts rather than in the browser, and it is
handed to the Town page as JSON.
"""

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from hearth.config import PROJECT_ROOT

ART_DIR = PROJECT_ROOT / "art"
TILE = 32
CLEAR = "."

_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_HEADING = re.compile(r"== *(.+?) *==")


class ArtError(ValueError):
    """The art cannot be used as it is."""


@dataclass(frozen=True, slots=True)
class Art:
    """The palette, as each character's color, and the tiles by name, each as its
    rows of characters."""

    palette: Mapping[str, str]
    tiles: Mapping[str, tuple[str, ...]]

    def to_json(self) -> bytes:
        """The art as the Town page gets it."""
        return json.dumps(
            {
                "tile": TILE,
                "palette": dict(self.palette),
                "tiles": {name: list(rows) for name, rows in self.tiles.items()},
            }
        ).encode("utf-8")


def load_art(directory: Path = ART_DIR) -> Art:
    """The art in `directory`: its palette.toml and tiles.txt."""
    try:
        with (directory / "palette.toml").open("rb") as file:
            palette = parse_palette(tomllib.load(file))
        tiles = parse_tiles(
            (directory / "tiles.txt").read_text(encoding="utf-8"), palette
        )
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ArtError(f"Could not read the art in {directory}: {error}") from None
    return Art(palette, tiles)


def parse_palette(data: Mapping[str, object]) -> dict[str, str]:
    """Each palette character's color, from the palette's [colors] table."""
    colors = data.get("colors")
    if not isinstance(colors, dict) or not colors:
        raise ArtError("The palette needs a [colors] table with at least one color.")
    palette = {}
    for char, color in colors.items():
        if len(char) != 1 or char == CLEAR or char.isspace():
            raise ArtError(
                f"Palette characters are single characters other than {CLEAR!r}, "
                f"not {char!r}."
            )
        hex_color = color.get("hex") if isinstance(color, dict) else None
        if not isinstance(hex_color, str) or not _HEX.fullmatch(hex_color):
            raise ArtError(f"The color for {char!r} needs a hex like '#2f2a35'.")
        palette[char] = hex_color.lower()
    return palette


def parse_tiles(text: str, palette: Mapping[str, str]) -> dict[str, tuple[str, ...]]:
    """The tiles in a tiles file: each a "== name ==" line, then TILE rows of TILE
    characters, each in the palette or CLEAR. Comments ("#") and blank lines are
    skipped."""
    tiles: dict[str, list[str]] = {}
    current: list[str] | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        heading = _HEADING.fullmatch(line.strip())
        if heading:
            name = heading.group(1)
            if name in tiles:
                raise ArtError(f"Line {number}: the tile {name!r} is drawn twice.")
            current = tiles[name] = []
            continue
        if current is None:
            raise ArtError(f"Line {number}: a row before any tile's name.")
        if len(line) != TILE:
            raise ArtError(f"Line {number}: a row is {TILE} pixels, not {len(line)}.")
        strange = sorted(
            {char for char in line if char != CLEAR and char not in palette}
        )
        if strange:
            raise ArtError(f"Line {number}: {''.join(strange)!r} not in the palette.")
        current.append(line)
    for name, rows in tiles.items():
        if len(rows) != TILE:
            raise ArtError(f"The tile {name!r} has {len(rows)} rows, not {TILE}.")
    return {name: tuple(rows) for name, rows in tiles.items()}
