"""The town seen from above: which tile is where, the bigger things standing on it, and
the spot where the resident stands at each place.

The map is read from content/map.toml (which says how it is laid out) and checked
against the art and the town when hearth starts: every character a known tile, every
object drawn in the art and inside the map with no walkable tile hidden under it,
every place's spot on a walkable tile, and, above all, a walkable route between the
spots of every two places the town joins by a path, so the map can never strand the
resident. It is handed to the Town page as JSON.

The rooms inside the indoor places are read from content/rooms.toml and checked the
same way, with the same code: every indoor place has a room and only they do, and
in each room the resident has a spot for every activity of the place, one by the
door, and one in the middle for anything else, each on a walkable tile, but for the
activities done in the room's bed (sleeping, napping), which happen in the bed
instead. They go to the Town page with the town's map.

The map may also give an outdoor activity a spot of its own, anywhere on the map,
and any activity, indoors or out, a pose, whose frames must be in the art.
"""

import json
import tomllib
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from hearth.config import PROJECT_ROOT
from hearth.site.art import Art
from hearth.town.world import Town

MAP_FILE = PROJECT_ROOT / "content" / "map.toml"
ROOMS_FILE = PROJECT_ROOT / "content" / "rooms.toml"
# The spots every room has besides one for each of its place's activities: where the
# resident comes in, and where it stands for anything without a spot of its own.
DOOR = "door"
MIDDLE = "middle"
# The object a room's in_bed activities happen in, and its picture while they do.
BED = "bed"
BED_IN_USE = "bed asleep"
# The cards an object can show when it is clicked on the Town page (see panels).
CARDS = ("mail", "board", "finds", "diary")

type Tile = tuple[int, int]


class MapError(ValueError):
    """The map cannot be used as it is."""


@dataclass(frozen=True, slots=True)
class Placed:
    """An object standing on the map, by its top-left tile. A building may say which
    `place` it is, and `lit_by` which chore lights its window, and an object which
    `card` it shows when clicked (see map.toml)."""

    name: str
    x: int
    y: int
    place: str | None = None
    lit_by: str | None = None
    card: str | None = None

    def as_data(self) -> dict[str, object]:
        """The object as the Town page gets it: where it stands, and which place it
        is, what lights it and which card it shows, if it says."""
        data: dict[str, object] = {"name": self.name, "x": self.x, "y": self.y}
        if self.place is not None:
            data["place"] = self.place
        if self.lit_by is not None:
            data["lit_by"] = self.lit_by
        if self.card is not None:
            data["card"] = self.card
        return data


@dataclass(frozen=True, slots=True)
class TownMap:
    """`rows` are the map, one character per tile; `legend` names the tile each
    character is, and `walkable` holds the characters that can be walked on. `spots`
    are where the resident stands at each place, by the place's key, and `routes`
    the walk along each path between two places, by "from>to". `rooms` are the
    indoor places' rooms, by the place's key, each a map of its own whose spots are
    by activity (see parse_rooms), and `in_bed` a room's activities done in its
    bed. `activity_spots` are where it is while doing an outdoor activity, and
    `poses` how it looks doing an activity, indoors or out, each by the activity's
    label (see map.toml)."""

    rows: tuple[str, ...]
    legend: Mapping[str, str]
    walkable: frozenset[str]
    objects: tuple[Placed, ...]
    spots: Mapping[str, Tile]
    routes: Mapping[str, tuple[Tile, ...]] = field(default_factory=dict)
    rooms: Mapping[str, TownMap] = field(default_factory=dict)
    in_bed: tuple[str, ...] = ()
    activity_spots: Mapping[str, Tile] = field(default_factory=dict)
    poses: Mapping[str, str] = field(default_factory=dict)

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
        """The map as the Town page gets it, its rooms with it."""
        return json.dumps(self.as_data()).encode("utf-8")

    def as_data(self) -> dict[str, object]:
        """The map as plain data, the same for the town and each of its rooms."""
        return {
            "width": self.width,
            "height": self.height,
            "rows": list(self.rows),
            "legend": dict(self.legend),
            "objects": [placed.as_data() for placed in self.objects],
            "spots": {key: list(spot) for key, spot in self.spots.items()},
            "routes": {
                key: [list(tile) for tile in walk] for key, walk in self.routes.items()
            },
            "rooms": {key: room.as_data() for key, room in self.rooms.items()},
            "in_bed": list(self.in_bed),
            "activity_spots": {
                label: list(spot) for label, spot in self.activity_spots.items()
            },
            "poses": dict(self.poses),
        }


def load_map(
    art: Art, town: Town, path: Path = MAP_FILE, rooms_path: Path = ROOMS_FILE
) -> TownMap:
    """The map in `path`, with the rooms in `rooms_path`, checked against the art
    and the town."""
    town_map = parse_map(_read(path, "the map"), art, town)
    rooms = parse_rooms(_read(rooms_path, "the rooms"), art, town)
    return replace(town_map, rooms=rooms)


def _read(path: Path, what: str) -> dict[str, object]:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise MapError(f"Could not read {what} in {path}: {error}") from None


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
    objects = _objects(data.get("objects"), art, town_map, town)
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
    return TownMap(
        rows,
        legend,
        walkable,
        objects,
        spots,
        routes,
        activity_spots=_activity_spots(data.get("activity_spots"), town, town_map),
        poses=_poses(data.get("poses"), town, art),
    )


def parse_rooms(data: Mapping[str, object], art: Art, town: Town) -> dict[str, TownMap]:
    """Each indoor place's room, by the place's key, from the rooms' parsed TOML:
    one [legend] for them all, then each room's rows, objects and spots, read and
    checked as the town map's are, and the activities done in its bed, if any (see
    _in_bed), which need no spot. Its spots are by activity (see _room_spots)."""
    legend, walkable = _legend(data.get("legend"), art)
    raw = data.get("rooms")
    if not isinstance(raw, dict):
        raise MapError(
            "The rooms are [rooms.<place>] tables, one for each indoor place."
        )
    indoor = {key for key, place in town.places.items() if not place.outdoors}
    missing, unknown = sorted(indoor - set(raw)), sorted(set(raw) - indoor)
    if missing or unknown:
        raise MapError(
            f"The rooms must be the indoor places': missing {missing}, "
            f"unknown {unknown}."
        )
    rooms = {}
    for key, room in raw.items():
        try:
            if not isinstance(room, dict):
                raise MapError("a room is a table of rows, objects and spots.")
            rows = _rows(room, legend)
            bare = TownMap(rows, legend, walkable, (), {})
            objects = _objects(room.get("objects"), art, bare, town)
            furnished = TownMap(rows, legend, walkable, objects, {})
            labels = {activity.label for activity in town.places[key].activities}
            in_bed = _in_bed(room.get("in_bed"), labels, objects, art)
            spots = _room_spots(room.get("spots"), labels - set(in_bed), furnished)
        except MapError as error:
            raise MapError(f"In the room for {key!r}: {error}") from None
        rooms[key] = TownMap(rows, legend, walkable, objects, spots, in_bed=in_bed)
    return rooms


def _in_bed(
    value: object, labels: set[str], objects: Sequence[Placed], art: Art
) -> tuple[str, ...]:
    """The activities done in a room's bed: each one of the place's (`labels`), with
    a bed in the room to do them in, and its picture in use in the art."""
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise MapError("in_bed is a list of the place's activities.")
    unknown = sorted(set(value) - labels)
    if unknown:
        raise MapError(f"in_bed names activities the place does not have: {unknown}.")
    if value and not any(placed.name == BED for placed in objects):
        raise MapError(f"in_bed needs a {BED!r} in the room to do them in.")
    if value and BED_IN_USE not in art.objects:
        raise MapError(f"in_bed needs {BED_IN_USE!r} drawn in the art.")
    return tuple(value)


def _room_spots(value: object, labels: set[str], room: TownMap) -> dict[str, Tile]:
    """Where the resident stands in a room: by the door, in the middle, and for each
    of the place's activities (`labels`), each on a walkable tile, so never under
    the furniture."""
    if not isinstance(value, dict):
        raise MapError("the room needs [spots], where it stands for each activity.")
    wanted = labels | {DOOR, MIDDLE}
    missing, unknown = sorted(wanted - set(value)), sorted(set(value) - wanted)
    if missing or unknown:
        raise MapError(
            f"the spots must be {DOOR!r}, {MIDDLE!r} and the place's activities: "
            f"missing {missing}, unknown {unknown}."
        )
    spots = {}
    for label, tile in value.items():
        spot = _tile(tile, f"The spot for {label!r}")
        if not room.can_walk(spot):
            raise MapError(
                f"the spot for {label!r} at {list(spot)} cannot be walked on."
            )
        spots[label] = spot
    return spots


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


def _objects(
    value: object, art: Art, town_map: TownMap, town: Town
) -> tuple[Placed, ...]:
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
        place, lit_by = entry.get("place"), entry.get("lit_by")
        if place is not None and place not in town.places:
            raise MapError(f"The object {name!r} is the place {place!r}, not a place.")
        if lit_by is not None and lit_by not in town.chores:
            raise MapError(f"The object {name!r} is lit by {lit_by!r}, not a chore.")
        card = entry.get("card")
        if card is not None and card not in CARDS:
            raise MapError(f"The object {name!r} shows {card!r}; cards are {CARDS}.")
        placed.append(Placed(name, x, y, place, lit_by, card))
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


def _activity_spots(value: object, town: Town, town_map: TownMap) -> dict[str, Tile]:
    """Where it is while doing an outdoor activity that has a spot of its own: any
    tile on the map, walkable or not, since it does not walk there."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise MapError("The map's [activity_spots] are tiles, by activity.")
    outdoor = {
        activity.label
        for place in town.places.values()
        if place.outdoors
        for activity in place.activities
    }
    unknown = sorted(set(value) - outdoor)
    if unknown:
        raise MapError(
            "Activity spots are for the outdoor places' activities (indoors, the "
            f"rooms have the spots), not {unknown}."
        )
    spots = {}
    for label, tile in value.items():
        x, y = _tile(tile, f"The spot for {label!r}")
        if not (0 <= x < town_map.width and 0 <= y < town_map.height):
            raise MapError(f"The spot for {label!r} at [{x}, {y}] is off the map.")
        spots[label] = (x, y)
    return spots


def _poses(value: object, town: Town, art: Art) -> dict[str, str]:
    """How it looks doing an activity that has a pose: a pose whose first frame,
    "resident <pose> 1", is in the art."""
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(
        isinstance(pose, str) for pose in value.values()
    ):
        raise MapError("The map's [poses] name a pose, by activity.")
    labels = {
        activity.label
        for place in town.places.values()
        for activity in town.activities_in(place)
    }
    unknown = sorted(set(value) - labels)
    if unknown:
        raise MapError(f"The map's [poses] name activities the town lacks: {unknown}.")
    for label, pose in value.items():
        if f"resident {pose} 1" not in art.sprites:
            raise MapError(
                f"The pose {pose!r} for {label!r} has no frames in the art "
                f'("resident {pose} 1", ...).'
            )
    return dict(value)
