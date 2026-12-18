"""The town seen from above, and each indoor room: its tiles, the things standing on
them, and where the resident stands. The map and rooms are checked against the art
and the town when hearth starts, so the map never strands the resident.
"""

import json
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from hearth.config import CONTENT_DIR
from hearth.errors import HearthError
from hearth.site.art import IN_USE, Art
from hearth.toml_files import Entry, is_whole, read_toml, same_keys
from hearth.town.world import Town

MAP_FILE = CONTENT_DIR / "map.toml"
ROOMS_FILE = CONTENT_DIR / "rooms.toml"
# The spots every room has besides one for each of its place's activities: where the
# resident comes in, and where it stands for anything without a spot of its own.
DOOR = "door"
MIDDLE = "middle"
# The object a room's in_bed activities happen in, unless the room names another
# (`bed`); its picture while they do is its name and IN_USE ("bed asleep").
BED = "bed"
# How many frames a seat, or an object animated, may have (see Animated).
MOST_ANIMATED_FRAMES = 8
# The cards an object can show when it is clicked on the Town page (see api.town),
# each titled in the wording files ([cards.<card>]).
CARDS = (
    "mail",
    "board",
    "finds",
    "diary",
    "terminal",
    "mending",
    "writing",
    "jukebox",
    "books",
    "frame",
    "storage",
    "crate",
    "hollow",
)
# The sides of a cell, by the step to the neighbor on that side, and its corners,
# each between two sides.
SIDES = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
CORNERS = (("north", "east"), ("south", "east"), ("south", "west"), ("north", "west"))

type Tile = tuple[int, int]


def edge_pieces(edges: str) -> tuple[str, ...]:
    """The tiles a set of edges is drawn with."""
    return (
        *(f"{edges} edge {side}" for side in SIDES),
        *(f"{edges} corner {a} {b}" for a, b in CORNERS),
        *(f"{edges} inner corner {a} {b}" for a, b in CORNERS),
    )


def pick(x: int, y: int, count: int) -> int:
    """Which of `count` variants a cell gets: scattered, but the same every time."""
    mixed = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
    mixed = ((mixed ^ (mixed >> 13)) * 1274126177) & 0xFFFFFFFF
    return (mixed ^ (mixed >> 16)) % count


@dataclass(frozen=True, slots=True)
class Ground:
    """How a map character's cells are drawn: one of `tiles` (its tile, then variants),
    and its set of `edges` where it meets other ground, each piece from `pieces`."""

    tiles: tuple[str, ...]
    edges: str | None = None
    pieces: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def piece(self, name: str, x: int, y: int) -> str:
        """The variant of the piece `name` drawn in the cell at (x, y)."""
        variants = self.pieces.get(name, (name,))
        return variants[pick(x, y, len(variants))]


class MapError(HearthError):
    """The map cannot be used as it is."""


@dataclass(frozen=True, slots=True)
class Placed:
    """An object on the map, by its top-left tile; `lit_by` is the chore that lights its
    window, `card` the card it shows when clicked."""

    name: str
    x: int
    y: int
    place: str | None = None
    lit_by: str | None = None
    card: str | None = None

    def as_data(self) -> dict[str, object]:
        """The object as the Town page gets it, leaving out what it does not say."""
        data: dict[str, object] = {"name": self.name, "x": self.x, "y": self.y}
        if self.place is not None:
            data["place"] = self.place
        if self.lit_by is not None:
            data["lit_by"] = self.lit_by
        if self.card is not None:
            data["card"] = self.card
        return data


@dataclass(frozen=True, slots=True)
class Animated:
    """Furniture shown in frames while some of its place's `activities` are under way:
    a seat it does them in ("beanbag reading 1", in the look), or an object that comes
    to life ("jukebox playing 1", in the objects)."""

    object: str
    activities: tuple[str, ...]
    frames: tuple[str, ...]

    def as_data(self) -> dict[str, object]:
        return {
            "object": self.object,
            "activities": list(self.activities),
            "frames": list(self.frames),
        }


@dataclass(frozen=True, slots=True)
class TownMap:
    """The town's map, or one indoor room's."""

    # One character per tile.
    rows: tuple[str, ...]
    legend: Mapping[str, str]
    walkable: frozenset[str]
    objects: tuple[Placed, ...]
    # Where the resident stands at each place, by the place's key.
    spots: Mapping[str, Tile]
    # The walk along each path between two places, by "from>to".
    routes: Mapping[str, tuple[Tile, ...]] = field(default_factory=dict)
    # The indoor places' rooms, by key, each a map whose spots are by activity.
    rooms: Mapping[str, TownMap] = field(default_factory=dict)
    # A room's activities done in its bed, and which object the bed is.
    in_bed: tuple[str, ...] = ()
    bed: str = BED
    # The furniture it does its other activities in.
    seats: tuple[Animated, ...] = ()
    # The objects that come to life as it does some activities.
    animated: tuple[Animated, ...] = ()
    # Where it is during an outdoor activity, by the activity's label.
    activity_spots: Mapping[str, Tile] = field(default_factory=dict)
    # How it looks doing an activity, indoors or out, by the activity's label.
    poses: Mapping[str, str] = field(default_factory=dict)
    # How each character's cells are drawn; one not named is just its legend's tile.
    ground: Mapping[str, Ground] = field(default_factory=dict)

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
        """The shortest walk over walkable tiles, both ends included, or None."""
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

    def cells(self) -> tuple[tuple[tuple[str, ...], ...], ...]:
        """The tiles drawn in each cell, row by row, in drawing order."""
        return tuple(
            tuple(self._cell(x, y) for x in range(self.width))
            for y in range(self.height)
        )

    def _cell(self, x: int, y: int) -> tuple[str, ...]:
        char = self.rows[y][x]
        ground = self.ground.get(char) or Ground((self.legend[char],))
        drawn = [ground.tiles[pick(x, y, len(ground.tiles))]]
        if ground.edges is None:
            return tuple(drawn)

        def joined(step: Tile) -> bool:
            # Past the map's edge counts as joined, so a stream runs off the map.
            there = (x + step[0], y + step[1])
            if not (0 <= there[0] < self.width and 0 <= there[1] < self.height):
                return True
            other = self.ground.get(self.rows[there[1]][there[0]])
            return other is not None and other.edges == ground.edges

        open_sides = {side for side, step in SIDES.items() if not joined(step)}
        pieces = [f"{ground.edges} edge {side}" for side in SIDES if side in open_sides]
        for a, b in CORNERS:
            corner = (SIDES[a][0] + SIDES[b][0], SIDES[a][1] + SIDES[b][1])
            if a in open_sides and b in open_sides:
                pieces.append(f"{ground.edges} corner {a} {b}")
            elif a not in open_sides and b not in open_sides and not joined(corner):
                pieces.append(f"{ground.edges} inner corner {a} {b}")
        return (*drawn, *(ground.piece(name, x, y) for name in pieces))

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
            "cells": [[list(drawn) for drawn in row] for row in self.cells()],
            "objects": [placed.as_data() for placed in self.objects],
            "spots": {key: list(spot) for key, spot in self.spots.items()},
            "routes": {
                key: [list(tile) for tile in walk] for key, walk in self.routes.items()
            },
            "rooms": {key: room.as_data() for key, room in self.rooms.items()},
            "in_bed": list(self.in_bed),
            "bed": self.bed,
            "seats": [seat.as_data() for seat in self.seats],
            "animated": [animated.as_data() for animated in self.animated],
            "activity_spots": {
                label: list(spot) for label, spot in self.activity_spots.items()
            },
            "poses": dict(self.poses),
        }


def load_map(
    art: Art, town: Town, path: Path = MAP_FILE, rooms_path: Path = ROOMS_FILE
) -> TownMap:
    """The map and its rooms, checked against the art and the town."""
    town_map = parse_map(read_toml(path, MapError, "the map"), art, town)
    rooms = parse_rooms(read_toml(rooms_path, MapError, "the rooms"), art, town)
    return replace(town_map, rooms=rooms)


def parse_map(data: Mapping[str, object], art: Art, town: Town) -> TownMap:
    """A map from its parsed TOML, checked against the art and the town."""
    legend, walkable, ground = _legend(data.get("legend"), art)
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
        ground=ground,
    )


def parse_rooms(data: Mapping[str, object], art: Art, town: Town) -> dict[str, TownMap]:
    """Each indoor place's room by key, checked as the map is, one [legend] for all.
    Activities in its bed or a seat need no spot; animated objects still do."""
    legend, walkable, ground = _legend(data.get("legend"), art)
    raw = data.get("rooms")
    if not isinstance(raw, dict):
        raise MapError(
            "The rooms are [rooms.<place>] tables, one for each indoor place."
        )
    indoor = {key for key, place in town.places.items() if not place.outdoors}
    same_keys(raw, indoor, MapError, "The rooms must be the indoor places'")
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
            bed = room.get("bed", BED)
            if not isinstance(bed, str) or not bed:
                raise MapError("bed is the name of the object its in_bed happen in.")
            in_bed = _in_bed(room.get("in_bed"), labels, objects, art, bed)
            seats = _animated(room.get("seats"), labels - set(in_bed), objects, art)
            seated = {label for seat in seats for label in seat.activities}
            spots = _room_spots(
                room.get("spots"), labels - set(in_bed) - seated, furnished
            )
            animated = _animated(
                room.get("animated"),
                labels,
                objects,
                art,
                table="animated",
                what="animated object",
            )
        except MapError as error:
            raise MapError(f"In the room for {key!r}: {error}") from None
        rooms[key] = TownMap(
            rows,
            legend,
            walkable,
            objects,
            spots,
            in_bed=in_bed,
            bed=bed,
            seats=seats,
            animated=animated,
            ground=ground,
        )
    return rooms


def _animated(
    value: object,
    labels: set[str],
    objects: Sequence[Placed],
    art: Art,
    table: str = "seats",
    what: str = "seat",
) -> tuple[Animated, ...]:
    """A room's seats, or its animated objects (`table`), each an object, what it is
    `doing` there as its frames are named, and activities of `labels` done nowhere else;
    `what` names it in errors."""
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise MapError(
            f"{table} are [[{table}]] tables, each an object and activities."
        )
    animated, taken = [], set()
    for entry in value:
        name, doing = entry.get("object"), entry.get("doing")
        activities = entry.get("activities")
        if not any(placed.name == name for placed in objects):
            raise MapError(f"the {what} {name!r} must be an object in the room.")
        if not isinstance(doing, str) or not doing.strip():
            raise MapError(f"the {what} {name!r} needs what it is doing there.")
        if (
            not isinstance(activities, list)
            or not activities
            or not all(isinstance(a, str) for a in activities)
        ):
            raise MapError(f"the {what} {name!r} needs a list of activities.")
        wrong = sorted((set(activities) - labels) | (set(activities) & taken))
        if wrong:
            raise MapError(
                f"the {what} {name!r} names activities the place does not have, or "
                f"that are done elsewhere: {wrong}."
            )
        taken |= set(activities)
        frames: list[str] = []
        while len(frames) < MOST_ANIMATED_FRAMES:
            frame = f"{name} {doing} {len(frames) + 1}"
            if frame not in art.objects:
                break
            frames.append(frame)
        if not frames:
            raise MapError(
                f"the {what} {name!r} needs {name} {doing} 1 drawn in the art."
            )
        animated.append(Animated(name, tuple(activities), tuple(frames)))
    return tuple(animated)


def _in_bed(
    value: object,
    labels: set[str],
    objects: Sequence[Placed],
    art: Art,
    bed: str = BED,
) -> tuple[str, ...]:
    """The activities done in a room's `bed`, which must be there and drawn in use."""
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise MapError("in_bed is a list of the place's activities.")
    unknown = sorted(set(value) - labels)
    if unknown:
        raise MapError(f"in_bed names activities the place does not have: {unknown}.")
    if value and not any(placed.name == bed for placed in objects):
        raise MapError(f"in_bed needs a {bed!r} in the room to do them in.")
    if value and bed + IN_USE not in art.objects:
        raise MapError(f"in_bed needs {bed + IN_USE!r} drawn in the art.")
    return tuple(value)


def _room_spots(value: object, labels: set[str], room: TownMap) -> dict[str, Tile]:
    """Where it stands in a room: by the door, in the middle, and for each of `labels`,
    each walkable, so never under the furniture."""
    if not isinstance(value, dict):
        raise MapError("the room needs [spots], where it stands for each activity.")
    same_keys(
        value,
        labels | {DOOR, MIDDLE},
        MapError,
        f"the spots must be {DOOR!r}, {MIDDLE!r} and the place's activities",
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


def _legend(
    value: object, art: Art
) -> tuple[dict[str, str], frozenset[str], dict[str, Ground]]:
    if not isinstance(value, dict) or not value:
        raise MapError("The map needs a [legend] saying which tile each character is.")
    legend, walkable, ground = {}, set(), {}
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
        ground[char] = _ground(char, tile, entry, art)
    if not walkable:
        raise MapError("Nothing on the map can be walked on.")
    return legend, frozenset(walkable), ground


def _ground(char: str, tile: str, entry: Mapping[str, object], art: Art) -> Ground:
    """How a legend character's cells are drawn; every tile named must be in the art."""
    variants = entry.get("variants", [])
    if not isinstance(variants, list) or not all(
        isinstance(name, str) for name in variants
    ):
        raise MapError(f"The map's {char!r} variants are a list of tiles.")
    undrawn = sorted(name for name in variants if name not in art.tiles)
    if undrawn:
        raise MapError(
            f"The map's {char!r} variants are not tiles in the art: {undrawn}."
        )
    edges = entry.get("edges")
    if edges is None:
        return Ground((tile, *variants))
    if not isinstance(edges, str) or not edges:
        raise MapError(f"The map's {char!r} edges are the name of a set of tiles.")
    missing = [name for name in edge_pieces(edges) if name not in art.tiles]
    if missing:
        raise MapError(
            f"The map's {char!r} edges need these tiles drawn in the art: {missing}."
        )
    pieces = {}
    for name in edge_pieces(edges):
        drawn = [name]
        while f"{name} {len(drawn) + 1}" in art.tiles:
            drawn.append(f"{name} {len(drawn) + 1}")
        pieces[name] = tuple(drawn)
    return Ground((tile, *variants), edges, pieces)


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
        or not all(is_whole(n) for n in value)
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
        checked = Entry(entry, f"the object {name!r}", MapError)
        placed.append(
            Placed(
                name,
                x,
                y,
                place=checked.optional_choice("place", town.places),
                lit_by=checked.optional_choice("lit_by", town.chores),
                card=checked.optional_choice("card", CARDS),
            )
        )
    return tuple(placed)


def _spots(value: object, town: Town, town_map: TownMap) -> dict[str, Tile]:
    """Each place's spot. A spot is walkable, so no object can stand on it."""
    if not isinstance(value, dict):
        raise MapError("The map needs [spots], where it stands at each place.")
    same_keys(value, town.places, MapError, "The map's spots must be the town's places")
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
    """Poses by activity, each with its first frame ("resident <pose> 1") in the art."""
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
