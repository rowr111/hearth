"""The town seen from above: which tile is where, the bigger things standing on it, and
the spot where the resident stands at each place.

The map is read from content/map.toml (which says how it is laid out) and checked
against the art and the town when hearth starts: every character a known tile, every
object drawn in the art and inside the map with no walkable tile hidden under it,
every place's spot on a walkable tile, and, above all, a walkable route between the
spots of every two places the town joins by a path, so the map can never strand the
resident. It is handed to the Town page as JSON.
"""

import json
import tomllib
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hearth.config import PROJECT_ROOT
from hearth.site.art import Art
from hearth.town.world import Town

MAP_FILE = PROJECT_ROOT / "content" / "map.toml"

type Tile = tuple[int, int]


class MapError(ValueError):
    """The map cannot be used as it is."""


@dataclass(frozen=True, slots=True)
class Placed:
    """An object standing on the map, by its top-left tile."""

    name: str
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class TownMap:
    """`rows` are the map, one character per tile; `legend` names the tile each
    character is, and `walkable` holds the characters that can be walked on. `spots`
    are where the resident stands at each place, by the place's key, and `routes`
    the walk along each path between two places, by "from>to"."""

    rows: tuple[str, ...]
    legend: Mapping[str, str]
    walkable: frozenset[str]
    objects: tuple[Placed, ...]
    spots: Mapping[str, Tile]
    routes: Mapping[str, tuple[Tile, ...]] = field(default_factory=dict)

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    def can_walk(self, tile: Tile) -> bool:
        x, y = tile
        return (
            0 <= x < self.width
            and 0 <= y < self.height
            and (self.rows[y][x] in self.walkable)
        )

    def route(self, start: Tile, end: Tile) -> list[Tile] | None:
        """The shortest walk from one tile to another over walkable tiles, both ends
        included, or None if there is none."""
        came_from: dict[Tile, Tile | None] = {start: None}
        waiting = deque([start])
        while waiting:
            here = waiting.popleft()
            if here == end:
                walk = [here]
                while (previous := came_from[walk[-1]]) is not None:
                    walk.append(previous)
                return walk[::-1]
            x, y = here
            for step in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if step not in came_from and self.can_walk(step):
                    came_from[step] = here
                    waiting.append(step)
        return None

    def to_json(self) -> bytes:
        """The map as the Town page gets it."""
        return json.dumps(
            {
                "width": self.width,
                "height": self.height,
                "rows": list(self.rows),
                "legend": dict(self.legend),
                "objects": [{"name": o.name, "x": o.x, "y": o.y} for o in self.objects],
                "spots": {key: list(spot) for key, spot in self.spots.items()},
                "routes": {
                    key: [list(tile) for tile in walk]
                    for key, walk in self.routes.items()
                },
            }
        ).encode("utf-8")


def load_map(art: Art, town: Town, path: Path = MAP_FILE) -> TownMap:
    """The map in `path`, checked against the art and the town."""
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise MapError(f"Could not read the map in {path}: {error}") from None
    return parse_map(data, art, town)


def parse_map(data: Mapping[str, object], art: Art, town: Town) -> TownMap:
    """A map from its parsed TOML, checked against the art and the town."""
    legend, walkable = _legend(data.get("legend"), art)
    rows = _rows(data.get("map"), legend)
    town_map = TownMap(
        rows=rows,
        legend=legend,
        walkable=walkable,
        objects=(),
        spots={},
    )
    objects = _objects(data.get("objects"), art, town_map)
    spots = _spots(data.get("spots"), town, town_map)
    town_map = TownMap(rows, legend, walkable, objects, spots)
    routes = {}
    for key, place in town.places.items():
        for other in place.exits:
            walk = town_map.route(spots[key], spots[other])
            if walk is None:
                raise MapError(
                    f"No walkable route on the map from {key!r} to {other!r}, "
                    "though the town joins them by a path."
                )
            routes[f"{key}>{other}"] = tuple(walk)
    return TownMap(rows, legend, walkable, objects, spots, routes)


def _legend(value: object, art: Art) -> tuple[dict[str, str], frozenset[str]]:
    if not isinstance(value, dict) or not value:
        raise MapError("The map needs a [legend] saying which tile each character is.")
    legend, walkable = {}, set()
    for char, entry in value.items():
        if len(char) != 1 or char.isspace():
            raise MapError(f"Map characters are single characters, not {char!r}.")
        tile = entry.get("tile") if isinstance(entry, dict) else None
        if tile not in art.tiles:
            raise MapError(f"The map's {char!r} is not a tile in the art: {tile!r}.")
        walk = entry.get("walk", False)
        if not isinstance(walk, bool):
            raise MapError(f"The map's {char!r} says walk = {walk!r}; true or false.")
        legend[char] = tile
        if walk:
            walkable.add(char)
    if not walkable:
        raise MapError("Nothing on the map can be walked on.")
    return legend, frozenset(walkable)


def _rows(value: object, legend: Mapping[str, str]) -> tuple[str, ...]:
    text = value.get("rows") if isinstance(value, dict) else None
    if not isinstance(text, str):
        raise MapError("The map needs [map] rows, one character per tile.")
    rows = tuple(text.splitlines())
    if not rows or not rows[0]:
        raise MapError("The map has no rows.")
    for number, row in enumerate(rows, start=1):
        if len(row) != len(rows[0]):
            raise MapError(
                f"Map row {number} is {len(row)} tiles long, not {len(rows[0])}."
            )
        strange = sorted(set(row) - set(legend))
        if strange:
            raise MapError(f"Map row {number}: {''.join(strange)!r} not in the legend.")
    return rows


def _tile(value: object, what: str) -> Tile:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(n, int) and not isinstance(n, bool) for n in value)
    ):
        raise MapError(f"{what} needs a tile, as [x, y].")
    return value[0], value[1]


def _objects(value: object, art: Art, town_map: TownMap) -> tuple[Placed, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise MapError("The map's objects are a list of [[objects]].")
    placed = []
    for entry in value:
        name = entry.get("name") if isinstance(entry, dict) else None
        if name not in art.objects:
            raise MapError(f"The map's object {name!r} is not drawn in the art.")
        x, y = _tile(entry.get("at"), f"The object {name!r}")
        sprite = art.objects[name]
        if not (
            0 <= x
            and 0 <= y
            and x + sprite.width <= town_map.width
            and y + sprite.height <= town_map.height
        ):
            raise MapError(f"The object {name!r} at [{x}, {y}] does not fit the map.")
        for under_y in range(y, y + sprite.height):
            for under_x in range(x, x + sprite.width):
                if town_map.can_walk((under_x, under_y)):
                    raise MapError(
                        f"The object {name!r} hides the walkable tile "
                        f"[{under_x}, {under_y}]."
                    )
        placed.append(Placed(name, x, y))
    return tuple(placed)


def _spots(value: object, town: Town, town_map: TownMap) -> dict[str, Tile]:
    """Each place's spot. A spot is walkable, so no object can stand on it."""
    if not isinstance(value, dict):
        raise MapError("The map needs [spots], where it stands at each place.")
    missing = sorted(set(town.places) - set(value))
    unknown = sorted(set(value) - set(town.places))
    if missing or unknown:
        raise MapError(
            f"The map's spots must be the town's places: missing {missing}, "
            f"unknown {unknown}."
        )
    spots = {}
    for key, tile in value.items():
        spot = _tile(tile, f"The spot for {key!r}")
        if not town_map.can_walk(spot):
            raise MapError(f"The spot for {key!r} at {list(spot)} cannot be walked on.")
        spots[key] = spot
    return spots
