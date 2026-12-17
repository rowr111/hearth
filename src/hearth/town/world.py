"""The text world: what is true and which moves are on offer. The mind chooses one
to three; the world carries each out or refuses it with a reason. Internal ids, such
as place keys, never appear in what it writes, so none reach a prompt.
"""

import logging
import random
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol, Self

from hearth.config import CONTENT_DIR
from hearth.errors import HearthError
from hearth.storage import db_time, parse_db_time
from hearth.toml_files import (
    Entry,
    entries,
    is_fraction,
    is_number,
    load_toml,
    repeated,
)
from hearth.town.clock import (
    PARTS_OF_DAY,
    Clock,
    birthday_text,
    clock_text,
    day_number,
    day_text,
    is_night,
    next_dawn,
    part_of_day,
    to_local,
    years_here,
)
from hearth.town.content import parts_of_day
from hearth.town.moves import (
    CONDITIONS,
    READINGS,
    REMOVALS,
    SKILLS,
    WITH_FIND,
    WRITINGS,
    Activity,
    Go,
    Move,
    move_from_json,
    move_to_json,
    need_amounts,
)
from hearth.town.weather import Weather
from hearth.words import join, listed, minutes_text

log = logging.getLogger(__name__)

# The town's places and what can be done in them.
TOWN_FILE = CONTENT_DIR / "places.toml"
MAX_MOVES_PER_CHOICE = 3


class WorldError(HearthError):
    """The world's definition (content/places.toml) has a mistake in it."""


# --- The town's definition --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Place:
    """`outdoors` places are out in the weather. `in_sight` are the keys of the
    other places that can be seen from it."""

    key: str
    name: str
    where: str
    go_label: str
    going: str
    description: str
    things: tuple[str, ...]
    exits: Mapping[str, float]
    activities: tuple[Activity, ...]
    outdoors: bool = False
    in_sight: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Chore:
    """Something that runs down unless tended (the lamp's oil): a tending lasts
    `lasts`; `low` is told `warns` before it runs out, then `out` to the feed and
    `gone` to the resident. `condition` holds while it is going."""

    key: str
    lasts: timedelta
    warns: timedelta
    low: str
    out: str
    gone: str
    condition: str
    refused: str
    hides_time: bool = False


# How a chore stands: still going, low (told so), or run out.
type ChoreState = Literal["going", "low", "out"]


@dataclass(frozen=True, slots=True)
class Town:
    """The places, where the resident starts, and the activities that are possible
    anywhere (`anywhere`), such as keeping something it has just found."""

    places: Mapping[str, Place]
    start: str
    anywhere: tuple[Activity, ...] = ()
    chores: Mapping[str, Chore] = field(default_factory=dict)

    def refusal(self, condition: str) -> str:
        """Why an activity needing `condition` is not on offer while it is false."""
        if condition in CONDITIONS:
            return CONDITIONS[condition]
        return next(c.refused for c in self.chores.values() if c.condition == condition)

    def activities_in(self, place: Place) -> tuple[Activity, ...]:
        """A place's own activities, then those possible anywhere."""
        return place.activities + self.anywhere

    def sleep_labels(self) -> frozenset[str]:
        """The labels of the activities that are sleep, wherever they are done."""
        return frozenset(
            activity.label
            for place in self.places.values()
            for activity in self.activities_in(place)
            if activity.sleep
        )


def load_town(path: Path = TOWN_FILE) -> Town:
    return parse_town(load_toml(path, WorldError))


def parse_town(data: Mapping[str, Any]) -> Town:
    chores = _parse_chores(data.get("chores", {}))
    conditions = frozenset(CONDITIONS) | {chore.condition for chore in chores.values()}
    raw_places = data.get("places")
    if not isinstance(raw_places, Mapping) or not raw_places:
        raise WorldError("The town needs at least one place under [places].")
    places = {
        key: _parse_place(key, raw, conditions, frozenset(chores))
        for key, raw in raw_places.items()
    }

    start = Entry(data, "the town", WorldError).choice("start", places)

    for place in places.values():
        for neighbor, minutes in place.exits.items():
            if neighbor not in places:
                raise WorldError(
                    f"A path from {place.key} leads to unknown place {neighbor!r}."
                )
            if place.key not in places[neighbor].exits:
                raise WorldError(
                    f"The path from {place.key} to {neighbor} has no way back: "
                    f"list {place.key} in the exits of {neighbor} too."
                )
            if places[neighbor].exits[place.key] != minutes:
                raise WorldError(
                    f"The path between {place.key} and {neighbor} takes a different "
                    "number of minutes in each direction."
                )
        for seen in place.in_sight:
            if seen not in places or seen == place.key:
                raise WorldError(
                    f"In place {place.key!r}, 'in_sight' must name other places, "
                    f"not {seen!r}."
                )

    anywhere = tuple(
        _parse_activity(entry, conditions, frozenset(chores))
        for entry in entries(data, "anywhere", WorldError, "anywhere activity")
    )

    for place in places.values():
        labels = [activity.label for activity in place.activities + anywhere]
        labels += [places[neighbor].go_label for neighbor in place.exits]
        duplicates = repeated(labels)
        if duplicates:
            raise WorldError(
                f"In {place.key}, these moves share a label: {duplicates}."
            )

    return Town(places=places, start=start, anywhere=anywhere, chores=chores)


def _parse_chores(raw: Any) -> dict[str, Chore]:
    if not isinstance(raw, Mapping):
        raise WorldError("'chores' must be a table of [chores.<name>] tables.")
    chores = {}
    for key, item in raw.items():
        if not isinstance(item, Mapping):
            raise WorldError(f"Chore {key!r} must be a table.")
        entry = Entry(item, f"chore {key!r}", WorldError)
        hours = {name: item.get(name) for name in ("lasts", "warns")}
        for name, value in hours.items():
            if not is_number(value):
                raise entry.mistake(f"'{name}' must be a number of hours.")
        if not 0 < hours["warns"] < hours["lasts"]:
            raise entry.mistake(
                "'warns' must be more than 0 hours and less than 'lasts'."
            )
        hides_time = entry.flag("hides_time")
        condition = entry.text("condition")
        if condition in CONDITIONS or condition in (
            c.condition for c in chores.values()
        ):
            raise entry.mistake(f"the condition {condition!r} is taken.")
        chores[key] = Chore(
            key=key,
            lasts=timedelta(hours=hours["lasts"]),
            warns=timedelta(hours=hours["warns"]),
            low=entry.text("low"),
            out=entry.text("out"),
            gone=entry.text("gone"),
            condition=condition,
            refused=entry.text("refused"),
            hides_time=hides_time,
        )
    return chores


def _parse_place(
    key: str, raw: Any, conditions: frozenset[str], chores: frozenset[str]
) -> Place:
    if not isinstance(raw, Mapping):
        raise WorldError(f"Place {key!r} must be a table.")
    entry = Entry(raw, f"place {key!r}", WorldError)
    name = entry.text("name")
    exits = raw.get("exits", {})
    if not isinstance(exits, Mapping):
        raise entry.mistake("'exits' must map neighboring places to minutes.")
    for neighbor, minutes in exits.items():
        _minutes(minutes, f"{entry.where}, the path to {neighbor}")
    things = entry.words("things", "words")
    outdoors = entry.flag("outdoors")
    in_sight = entry.words("in_sight", "places")
    return Place(
        key=key,
        name=name,
        where=entry.text("where"),
        go_label=entry.optional_text("go") or f"go to {name}",
        going=entry.optional_text("going") or f"walking to {name}",
        description=entry.text("description"),
        things=things,
        exits={neighbor: float(minutes) for neighbor, minutes in exits.items()},
        activities=tuple(
            _parse_activity(activity, conditions, chores)
            for activity in entry.entries("activities", "activity")
        ),
        outdoors=outdoors,
        in_sight=in_sight,
    )


def _parse_activity(
    entry: Entry, conditions: frozenset[str], chores: frozenset[str]
) -> Activity:
    """`conditions` are those it may need, and `chores` the chores it may tend."""
    satisfies = need_amounts(entry, "satisfies", "eases")
    costs = need_amounts(entry, "costs", "costs")
    both = [need for need in costs if need in satisfies]
    if both:
        raise entry.mistake(f"it cannot both ease and cost {both[0]}.")
    may_find = entry.raw.get("may_find", 0.0)
    if not is_fraction(may_find):
        raise entry.mistake("'may_find' must be a chance from 0 to 1.")
    skill = entry.optional_choice("skill", SKILLS)
    mends = entry.flag("mends")
    # A go at mending is practice, so it needs a skill.
    if mends and skill is None:
        raise entry.mistake("an activity that 'mends' needs a 'skill'.")
    return Activity(
        label=entry.text("label"),
        doing=entry.text("doing"),
        minutes=_minutes(entry.raw.get("minutes"), entry.where),
        when=parts_of_day(entry),
        satisfies=satisfies,
        writes=entry.optional_choice("writes", WRITINGS),
        reads=entry.optional_choice("reads", READINGS),
        only_when=entry.optional_choice("only_when", conditions),
        removes=entry.optional_choice("removes", REMOVALS),
        skill=skill,
        sleep=entry.flag("sleep"),
        may_find=float(may_find),
        with_find=entry.optional_choice("with_find", WITH_FIND),
        costs=costs,
        until_dawn=entry.flag("until_dawn"),
        tends=entry.optional_choice("tends", chores),
        mends=mends,
    )


def _minutes(value: Any, where: str) -> float:
    if not is_number(value) or not value > 0:
        raise WorldError(f"In {where}, minutes must be a number more than 0.")
    return float(value)


# --- What is happening ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Outcome:
    """What came of one chosen move: it started, or it was refused with a reason."""

    label: str
    started: bool
    reason: str = ""

    def describe(self) -> str:
        if self.started:
            return f"{self.label}: started"
        return f"{self.label}: not possible, {self.reason}"


@dataclass(frozen=True, slots=True)
class Event:
    """Something that happened in the world, for the feed and for memory."""

    at: datetime
    kind: Literal["started", "finished", "arrived", "refused"]
    text: str
    move: Move | None = None


@dataclass(frozen=True, slots=True)
class Underway:
    move: Move
    started_at: datetime
    ends_at: datetime

    def to_json(self) -> dict[str, Any]:
        return {
            "move": move_to_json(self.move),
            "started_at": db_time(self.started_at),
            "ends_at": db_time(self.ends_at),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        return cls(
            move_from_json(data["move"]),
            parse_db_time(data["started_at"]),
            parse_db_time(data["ends_at"]),
        )


@dataclass(slots=True)
class WorldState:
    location: str
    underway: Underway | None = None
    plan: list[str] = field(default_factory=list)
    outcomes: list[Outcome] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        underway = self.underway
        return {
            "location": self.location,
            "underway": underway.to_json() if underway is not None else None,
            "plan": list(self.plan),
            "outcomes": [asdict(outcome) for outcome in self.outcomes],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        underway = data["underway"]
        return cls(
            location=data["location"],
            underway=Underway.from_json(underway) if underway is not None else None,
            plan=list(data["plan"]),
            outcomes=[Outcome(**outcome) for outcome in data["outcomes"]],
        )

    def within(self, town: Town) -> WorldState:
        """This state in `town` as it is now: from the start if its place is gone,
        and without a walk to a place that is gone."""
        if self.location not in town.places:
            log.warning(
                "The saved place is no longer in the town; starting from the start."
            )
            return WorldState(location=town.start)
        move = self.underway.move if self.underway is not None else None
        if isinstance(move, Go) and move.destination not in town.places:
            log.warning("A saved walk leads to a place no longer in the town; dropped.")
            return replace(self, underway=None)
        return self


@dataclass(frozen=True, slots=True)
class Observation:
    """What is true right now, in plain words, for the mind and the page. `weather`
    is "" when not known; `notices` are what its chores and its place tell it."""

    time: str
    place: str
    things: tuple[str, ...]
    paths: str
    doing: str
    outcomes: tuple[str, ...]
    moves: tuple[str, ...]
    weather: str = ""
    notices: tuple[str, ...] = ()
    # What each walk leads to that is not on offer here, by the walk's label.
    onward: tuple[tuple[str, tuple[str, ...]], ...] = ()

    @property
    def surroundings(self) -> str:
        """What is around it, in a sentence, or "" for nothing."""
        return f"Around you: {join(self.things)}." if self.things else ""

    @property
    def labels(self) -> tuple[str, ...]:
        """Every move a plan may name, each once: here, then after a walk."""
        after = [label for _, then in self.onward for label in then]
        return tuple(dict.fromkeys([*self.moves, *after]))

    def move_lines(self) -> list[str]:
        """The moves on offer as a list, with what can follow each walk under it."""
        after = dict(self.onward)
        lines = []
        for move in self.moves:
            if after.get(move):
                lines.append(f"- {move}, and then there:")
                lines += [f"  - {label}" for label in after[move]]
            else:
                lines.append(f"- {move}")
        return lines

    def shuffled(self, rng: random.Random) -> Observation:
        """The same, with its things, moves and what follows each walk shuffled."""
        moves = rng.sample(self.moves, len(self.moves))
        after = dict(self.onward)
        onward = tuple(
            (move, tuple(rng.sample(after[move], len(after[move]))))
            for move in moves
            if move in after
        )
        return replace(
            self,
            things=tuple(rng.sample(self.things, len(self.things))),
            moves=tuple(moves),
            onward=onward,
        )

    def render(self) -> str:
        lines = [self.time, self.place]
        lines += [line for line in (self.weather, self.surroundings) if line]
        lines += self.notices
        lines += [self.paths] if self.paths else []
        lines.append(self.doing)
        lines += listed("What came of your last choices:", self.outcomes)
        if self.moves:
            lines.append("You could:")
            lines += self.move_lines()
        return "\n".join(lines)


# --- The world --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Look:
    """What is true right now, worked out once for a whole look: the conditions, the
    chores, and what it has had enough of."""

    conditions: frozenset[str]
    chores: Mapping[str, ChoreState]
    enough: frozenset[str]


@dataclass(frozen=True, slots=True)
class OnOffer:
    """The moves on offer right now, and what each walk among them leads to: the
    activities on offer on arriving, by the walk's label."""

    moves: tuple[Move, ...]
    after: Mapping[str, tuple[Activity, ...]]


class Circumstances(Protocol):
    """What the world asks of things beyond it, each time it matters (see
    Situation)."""

    def conditions(self) -> frozenset[str]:
        """Which conditions are true, so a letter just read counts at once."""
        ...

    def extras(self, place: str) -> Sequence[Activity]:
        """What its crafts add to a place, by the place's key."""
        ...

    def weather(self) -> Weather | None:
        """The weather now, if it is known."""
        ...

    def chores(self) -> Mapping[str, ChoreState]:
        """How each chore stands, by its key."""
        ...

    def stale(self) -> frozenset[str]:
        """Which activities feel stale today (told to the resident), by label."""
        ...

    def enough(self) -> frozenset[str]:
        """Which activities it has had enough of for now, by label."""
        ...

    def notices(self, place: str) -> Sequence[str]:
        """What else it notices at a place, by key (what is on the noticeboard)."""
        ...


class World:
    def __init__(
        self,
        town: Town,
        clock: Clock,
        state: WorldState | None = None,
        circumstances: Circumstances | None = None,
    ) -> None:
        self.town = town
        self.clock = clock
        self.state = state if state is not None else WorldState(location=town.start)
        # Without them: fixed conditions, every chore going, nothing else known.
        self._circumstances = circumstances
        self._fixed_conditions: frozenset[str] = frozenset()
        # When the last move finished, so the next planned one starts then.
        self._free_since: datetime | None = None

    @property
    def stale(self) -> frozenset[str]:
        """The labels of the activities that feel stale today."""
        around = self._circumstances
        return around.stale() if around is not None else frozenset()

    @property
    def enough(self) -> frozenset[str]:
        """The labels of the activities it has had enough of for now."""
        around = self._circumstances
        return around.enough() if around is not None else frozenset()

    @property
    def chore_states(self) -> Mapping[str, ChoreState]:
        """How each of the town's chores stands right now."""
        around = self._circumstances
        known = around.chores() if around is not None else {}
        return {key: known.get(key, "going") for key in self.town.chores}

    @property
    def weather(self) -> Weather | None:
        """The weather now, if it is known."""
        around = self._circumstances
        return around.weather() if around is not None else None

    @property
    def conditions(self) -> frozenset[str]:
        """Which conditions are true right now, the going chores' among them."""
        return self._conditions_with(self.chore_states)

    def _conditions_with(self, chores: Mapping[str, ChoreState]) -> frozenset[str]:
        """The conditions true right now, with the chores standing as `chores`."""
        if self._circumstances is not None:
            conditions = self._circumstances.conditions()
        else:
            conditions = self._fixed_conditions
        going = {
            self.town.chores[key].condition
            for key, state in chores.items()
            if state != "out"
        }
        return conditions | going

    def _look(self) -> _Look:
        """What is true right now, worked out once for one look at the world."""
        chores = self.chore_states
        return _Look(self._conditions_with(chores), chores, self.enough)

    @conditions.setter
    def conditions(self, value: frozenset[str]) -> None:
        self._fixed_conditions = frozenset(value)

    @property
    def place(self) -> Place:
        return self.town.places[self.state.location]

    def activities_in(self, place: Place) -> tuple[Activity, ...]:
        """Everything that can be done in a place: the town's, then any added since."""
        around = self._circumstances
        extras = around.extras(place.key) if around is not None else ()
        return self.town.activities_in(place) + tuple(extras)

    @property
    def idle(self) -> bool:
        """True when nothing is under way or planned, so the mind should choose."""
        return self.state.underway is None and not self.state.plan

    def offered_moves(self) -> list[Move]:
        """The moves on offer right now. Nothing is on offer while busy."""
        if self.state.underway is not None:
            return []
        return self._moves_at(self.clock.now(), self._look())

    def on_offer(self) -> OnOffer:
        """The moves on offer right now and what follows each walk, from one look.
        Nothing is on offer while busy."""
        return self._on_offer(self.clock.now(), self._look())

    def _on_offer(self, now: datetime, look: _Look) -> OnOffer:
        moves = self._moves_at(now, look) if self.state.underway is None else []
        after = {
            move.label: tuple(self._arriving(move, now, look))
            for move in moves
            if isinstance(move, Go)
        }
        return OnOffer(tuple(moves), after)

    def choose(self, labels: Sequence[str]) -> list[Event]:
        """Take the mind's choice of one to three moves; start the first that can."""
        if not self.idle:
            raise RuntimeError("Choices can only be made when nothing is under way.")
        if not 1 <= len(labels) <= MAX_MOVES_PER_CHOICE:
            raise ValueError(f"Choose between 1 and {MAX_MOVES_PER_CHOICE} moves.")
        self.state.outcomes = []
        self.state.plan = list(labels)
        self._free_since = None
        return self._start_next(self.clock.now())

    def possible_plan(self, labels: Sequence[str]) -> tuple[str, ...]:
        """The plan up to its first impossible move, each judged where and when the
        moves before leave it (conditions as now). Before it walks, an activity one
        walk away gets that walk put in front. At most MAX_MOVES_PER_CHOICE moves."""
        place, at, kept = self.place, self.clock.now(), []
        look = self._look()
        walked = False
        for label in labels:
            move = self._move_from(place, at, look, label)
            if move is None and not walked:
                walk = self._walk_offering(label, place, at, look)
                if walk is not None:
                    kept.append(walk.label)
                    at = _ends_at(walk, at)
                    place = self.town.places[walk.destination]
                    walked = True
                    move = self._move_from(place, at, look, label)
            if move is None:
                break
            kept.append(label)
            at = _ends_at(move, at)
            if isinstance(move, Go):
                place = self.town.places[move.destination]
                walked = True
        return tuple(kept[:MAX_MOVES_PER_CHOICE])

    def _move_from(
        self, place: Place, at: datetime, look: _Look, label: str
    ) -> Move | None:
        """The move on offer at a place at a moment with this label, if any."""
        return next(
            (m for m in self._moves_from(place, at, look) if m.label == label), None
        )

    def _walk_offering(
        self, label: str, place: Place, at: datetime, look: _Look
    ) -> Go | None:
        """The shortest walk from a place to where `label` will be on offer, if any."""
        walks = [
            move
            for move in self._moves_from(place, at, look)
            if isinstance(move, Go)
            and any(
                activity.label == label for activity in self._arriving(move, at, look)
            )
        ]
        return min(walks, key=lambda walk: walk.minutes, default=None)

    def update(self) -> list[Event]:
        """Move time a step: finish what is due, or else start the next planned move.
        Call it until nothing happens, so each is applied before the next starts."""
        now = self.clock.now()
        underway = self.state.underway
        if underway is not None and now >= underway.ends_at:
            self._free_since = underway.ends_at
            return self._finish(underway)
        if underway is None and self.state.plan:
            at, self._free_since = self._free_since or now, None
            return self._start_next(at)
        return []

    def observe(self) -> Observation:
        now = self.clock.now()
        local = to_local(now)
        place = self.place
        underway = self.state.underway
        if underway is None:
            doing = "You are not doing anything in particular."
        else:
            left = (underway.ends_at - now).total_seconds() / 60
            doing = f"You are {underway.move.doing}, with {minutes_text(left)} to go."
        paths = [
            f"{self.town.places[key].go_label} ({minutes_text(minutes)})"
            for key, minutes in place.exits.items()
        ]
        look = self._look()
        offered = self._on_offer(now, look)
        here = {move.label for move in offered.moves}
        onward = tuple(
            (walk, tuple(move.label for move in then if move.label not in here))
            for walk, then in offered.after.items()
        )
        return Observation(
            time=self._time_text(local, look.chores),
            place=f"You are {place.where}. {place.description}",
            things=tuple(place.things),
            paths=f"From here you can {join(paths, last=' or ')}." if paths else "",
            doing=doing,
            outcomes=tuple(outcome.describe() for outcome in self.state.outcomes),
            moves=tuple(move.label for move in offered.moves),
            weather=(
                weather.describe(daylight=not is_night(local))
                if (weather := self.weather)
                else ""
            ),
            notices=tuple(self._notices(look.chores)),
            onward=onward,
        )

    def _time_text(self, local: datetime, states: Mapping[str, ChoreState]) -> str:
        """The day, its part and the time (none while a chore that keeps time is out,
        by `states`), and its birthday in the town, if it is."""
        number = day_number(local)
        day = f"It is {part_of_day(local)} on {day_text(number)}"
        if any(
            chore.hides_time and states[key] == "out"
            for key, chore in self.town.chores.items()
        ):
            told = f"{day}, but you are not sure of the time."
        else:
            told = f"{day}, {clock_text(local)}."
        years = years_here(number)
        return f"{told} {birthday_text(years)}" if years else told

    def _notices(self, states: Mapping[str, ChoreState]) -> list[str]:
        """What the chores running low or out tell it (by `states`), what feels
        stale, and what else it notices here."""
        notices = []
        for key, state in states.items():
            chore = self.town.chores[key]
            if state == "low":
                notices.append(chore.low)
            elif state == "out":
                notices.append(chore.gone)
        for doing in self._doings(self.stale):
            notices.append(f"After so much {doing} yesterday, it feels stale today.")
        if self._circumstances is not None:
            notices += self._circumstances.notices(self.state.location)
        return notices

    def _doings(self, labels: frozenset[str]) -> list[str]:
        """How these activities read under way, each once, in the town's order."""
        doings = {}
        for place in self.town.places.values():
            for activity in self.activities_in(place):
                if activity.label in labels:
                    doings.setdefault(activity.label, activity.doing)
        return list(doings.values())

    def _moves_at(self, moment: datetime, look: _Look) -> list[Move]:
        return self._moves_from(self.place, moment, look)

    def _moves_from(self, place: Place, moment: datetime, look: _Look) -> list[Move]:
        """The moves on offer at a place at a moment: its walks, then its activities."""
        moves: list[Move] = []
        for key, minutes in place.exits.items():
            destination = self.town.places[key]
            moves.append(
                Go(
                    label=destination.go_label,
                    doing=destination.going,
                    minutes=minutes,
                    destination=key,
                )
            )
        return moves + self.activities_on_offer(place, moment, look)

    def activities_on_offer(
        self, place: Place, moment: datetime, look: _Look | None = None
    ) -> list[Activity]:
        """What can be done at a place at a moment: its activities (its crafts too)
        for that part of the day whose conditions hold, but what it had enough of.
        `look` is what is true now, if worked out already."""
        part = part_of_day(moment)
        look = look or self._look()
        return [
            activity
            for activity in self.activities_in(place)
            if activity.possible_in(part)
            and (activity.only_when is None or activity.only_when in look.conditions)
            and activity.label not in look.enough
        ]

    def _arriving(self, walk: Go, at: datetime, look: _Look) -> list[Activity]:
        """What will be on offer on arriving, by a walk started at `at`."""
        destination = self.town.places[walk.destination]
        return self.activities_on_offer(destination, _ends_at(walk, at), look)

    def _start_next(self, at: datetime) -> list[Event]:
        events: list[Event] = []
        look = self._look()
        while self.state.plan and self.state.underway is None:
            label = self.state.plan.pop(0)
            move = next((m for m in self._moves_at(at, look) if m.label == label), None)
            if move is None:
                reason = self._why_not(label, look)
                self.state.outcomes.append(Outcome(label, started=False, reason=reason))
                events.append(Event(at, "refused", f"could not {label}: {reason}"))
                continue
            ends_at = _ends_at(move, at)
            self.state.underway = Underway(move, started_at=at, ends_at=ends_at)
            self.state.outcomes.append(Outcome(label, started=True))
            events.append(Event(at, "started", f"started {move.doing}", move))
        return events

    def _finish(self, underway: Underway) -> list[Event]:
        self.state.underway = None
        move = underway.move
        if isinstance(move, Go):
            self.state.location = move.destination
            return [
                Event(underway.ends_at, "arrived", f"arrived {self.place.where}", move)
            ]
        return [Event(underway.ends_at, "finished", f"finished {move.doing}", move)]

    def _why_not(self, label: str, look: _Look) -> str:
        """A plain reason a move is not on offer, so the mind learns from refusals."""
        here = self.place
        if label == here.go_label:
            return f"you are already {here.where}"
        for activity in self.activities_in(here):
            if activity.label == label:
                if label in look.enough:
                    return f"you have had enough of {activity.doing} for now"
                if activity.only_when is not None and (
                    activity.only_when not in look.conditions
                ):
                    return self.town.refusal(activity.only_when)
                return f"you can only {label} {_when_text(activity.when)}"
        for place in self.town.places.values():
            if label == place.go_label:
                return f"no path leads from here to {place.name}"
            if any(activity.label == label for activity in self.activities_in(place)):
                return f"you can only do that {place.where}"
        return "that is not something you can do right now"


def _ends_at(move: Move, at: datetime) -> datetime:
    """When a move started at `at` ends (at dawn, if sooner, for one until dawn)."""
    ends_at = at + timedelta(minutes=move.minutes)
    if isinstance(move, Activity) and move.until_dawn:
        ends_at = min(ends_at, next_dawn(at))
    return ends_at


def _when_text(parts: frozenset[str]) -> str:
    names = [
        ("at night" if part == "night" else f"in the {part}")
        for part in PARTS_OF_DAY
        if part in parts
    ]
    return join(names, last=" or ")
