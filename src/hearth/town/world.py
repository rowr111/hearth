"""The text world: the source of truth about what is true and which moves are on offer.

The world says what is true and which moves are on offer. The mind chooses one to three
of them, the world carries each out or refuses it with a reason, and the result shows
up in the next observation. Internal ids, such as place keys, never appear in anything
the world writes, so they cannot leak into a prompt.
"""

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from hearth.toml_files import is_number, load_toml, text
from hearth.town.clock import (
    Clock,
    birthday_text,
    clock_text,
    day_number,
    day_text,
    next_dawn,
    part_of_day,
    to_local,
    years_here,
)
from hearth.town.content import parts_of_day
from hearth.town.moves import (
    CONDITIONS,
    NEEDS,
    READINGS,
    REMOVALS,
    SKILLS,
    WITH_FIND,
    WRITINGS,
    Activity,
    Go,
    Move,
)
from hearth.town.weather import Weather
from hearth.words import join, minutes_text

MAX_MOVES_PER_CHOICE = 3


class WorldError(Exception):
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
    """Something that runs down with time unless tended, such as the lamp's oil.
    One go at an activity that tends it keeps it going for `lasts`; `warns` before it
    runs out the resident is told `low`, and once it has run out the feed says
    `out` and the resident is told `gone`. `condition` is true while it is still
    going (an activity can need it); `refused` is why such an activity is not on
    offer once it has run out. While a chore that `hides_time` has run out, the
    resident knows only the day and the part of it."""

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
CHORE_STATES = ("going", "low", "out")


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
        """Everything that can be done in a place: its own activities, then those
        possible anywhere."""
        return place.activities + self.anywhere


def load_town(path: Path) -> Town:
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

    start = data.get("start")
    if start not in places:
        raise WorldError(f"'start' must name one of the places, not {start!r}.")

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

    raw_anywhere = data.get("anywhere", [])
    if not isinstance(raw_anywhere, list):
        raise WorldError("'anywhere' must be a list of [[anywhere]] activities.")
    anywhere = tuple(
        _parse_activity(
            raw, f"anywhere activity {number}", conditions, frozenset(chores)
        )
        for number, raw in enumerate(raw_anywhere, start=1)
    )

    for place in places.values():
        labels = [activity.label for activity in place.activities + anywhere]
        labels += [places[neighbor].go_label for neighbor in place.exits]
        duplicates = sorted({label for label in labels if labels.count(label) > 1})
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
        where = f"chore {key!r}"
        if not isinstance(item, Mapping):
            raise WorldError(f"Chore {key!r} must be a table.")
        hours = {name: item.get(name) for name in ("lasts", "warns")}
        for name, value in hours.items():
            if not is_number(value):
                raise WorldError(f"In {where}, '{name}' must be a number of hours.")
        if not 0 < hours["warns"] < hours["lasts"]:
            raise WorldError(
                f"In {where}, 'warns' must be more than 0 hours and less than 'lasts'."
            )
        hides_time = item.get("hides_time", False)
        if not isinstance(hides_time, bool):
            raise WorldError(f"In {where}, 'hides_time' must be true or false.")
        condition = _text(item, "condition", where)
        if condition in CONDITIONS or condition in (
            c.condition for c in chores.values()
        ):
            raise WorldError(f"In {where}, the condition {condition!r} is taken.")
        chores[key] = Chore(
            key=key,
            lasts=timedelta(hours=hours["lasts"]),
            warns=timedelta(hours=hours["warns"]),
            low=_text(item, "low", where),
            out=_text(item, "out", where),
            gone=_text(item, "gone", where),
            condition=condition,
            refused=_text(item, "refused", where),
            hides_time=hides_time,
        )
    return chores


def _parse_place(
    key: str, raw: Any, conditions: frozenset[str], chores: frozenset[str]
) -> Place:
    if not isinstance(raw, Mapping):
        raise WorldError(f"Place {key!r} must be a table.")
    where = f"place {key!r}"
    name = _text(raw, "name", where)
    exits = raw.get("exits", {})
    if not isinstance(exits, Mapping):
        raise WorldError(f"In {where}, 'exits' must map neighboring places to minutes.")
    for neighbor, minutes in exits.items():
        _minutes(minutes, f"{where}, the path to {neighbor}")
    things = raw.get("things", [])
    if not isinstance(things, list) or not all(
        isinstance(t, str) and t for t in things
    ):
        raise WorldError(f"In {where}, 'things' must be a list of words.")
    activities = raw.get("activities", [])
    if not isinstance(activities, list):
        raise WorldError(f"In {where}, 'activities' must be a list of [[activities]].")
    outdoors = raw.get("outdoors", False)
    if not isinstance(outdoors, bool):
        raise WorldError(f"In {where}, 'outdoors' must be true or false.")
    in_sight = raw.get("in_sight", [])
    if not isinstance(in_sight, list) or not all(
        isinstance(seen, str) and seen for seen in in_sight
    ):
        raise WorldError(f"In {where}, 'in_sight' must be a list of places.")
    return Place(
        key=key,
        name=name,
        where=_text(raw, "where", where),
        go_label=_text(raw, "go", where) if "go" in raw else f"go to {name}",
        going=_text(raw, "going", where) if "going" in raw else f"walking to {name}",
        description=_text(raw, "description", where),
        things=tuple(things),
        exits={neighbor: float(minutes) for neighbor, minutes in exits.items()},
        activities=tuple(
            _parse_activity(item, f"{where}, activity {number}", conditions, chores)
            for number, item in enumerate(activities, start=1)
        ),
        outdoors=outdoors,
        in_sight=tuple(in_sight),
    )


def _parse_activity(
    raw: Any,
    where: str,
    conditions: frozenset[str] = frozenset(CONDITIONS),
    chores: frozenset[str] = frozenset(),
) -> Activity:
    """`conditions` are those it may need, and `chores` the chores it may tend."""
    if not isinstance(raw, Mapping):
        raise WorldError(f"In {where}: an activity must be a table.")
    when = parts_of_day(raw, where, WorldError)
    satisfies = raw.get("satisfies", {})
    if not isinstance(satisfies, Mapping):
        raise WorldError(f"In {where}, 'satisfies' must map needs to amounts.")
    for need, amount in satisfies.items():
        if need not in NEEDS:
            raise WorldError(f"In {where}, {need!r} is not a need; needs are {NEEDS}.")
        if not is_number(amount) or not 0 <= amount <= 1:
            raise WorldError(
                f"In {where}, how much it eases {need} must be from 0 to 1."
            )
    writes = raw.get("writes")
    if writes is not None and writes not in WRITINGS:
        raise WorldError(f"In {where}, 'writes' must be one of {WRITINGS}.")
    reads = raw.get("reads")
    if reads is not None and reads not in READINGS:
        raise WorldError(f"In {where}, 'reads' must be one of {READINGS}.")
    only_when = raw.get("only_when")
    if only_when is not None and only_when not in conditions:
        raise WorldError(
            f"In {where}, 'only_when' must be one of {sorted(conditions)}."
        )
    removes = raw.get("removes")
    if removes is not None and removes not in REMOVALS:
        raise WorldError(f"In {where}, 'removes' must be one of {REMOVALS}.")
    skill = raw.get("skill")
    if skill is not None and skill not in SKILLS:
        raise WorldError(f"In {where}, 'skill' must be one of {SKILLS}.")
    sleep = raw.get("sleep", False)
    if not isinstance(sleep, bool):
        raise WorldError(f"In {where}, 'sleep' must be true or false.")
    may_find = raw.get("may_find", 0.0)
    if not is_number(may_find) or not 0 <= may_find <= 1:
        raise WorldError(f"In {where}, 'may_find' must be a chance from 0 to 1.")
    with_find = raw.get("with_find")
    if with_find is not None and with_find not in WITH_FIND:
        raise WorldError(f"In {where}, 'with_find' must be one of {WITH_FIND}.")
    costs = raw.get("costs", {})
    if not isinstance(costs, Mapping):
        raise WorldError(f"In {where}, 'costs' must map needs to amounts.")
    for need, amount in costs.items():
        if need not in NEEDS:
            raise WorldError(f"In {where}, {need!r} is not a need; needs are {NEEDS}.")
        if need in satisfies:
            raise WorldError(f"In {where}, it cannot both ease and cost {need}.")
        if not is_number(amount) or not 0 <= amount <= 1:
            raise WorldError(
                f"In {where}, how much it costs {need} must be from 0 to 1."
            )
    until_dawn = raw.get("until_dawn", False)
    if not isinstance(until_dawn, bool):
        raise WorldError(f"In {where}, 'until_dawn' must be true or false.")
    tends = raw.get("tends")
    if tends is not None and tends not in chores:
        raise WorldError(f"In {where}, 'tends' must be one of {sorted(chores)}.")
    mends = raw.get("mends", False)
    if not isinstance(mends, bool):
        raise WorldError(f"In {where}, 'mends' must be true or false.")
    # A go at mending is practice at a craft: its note is what it says of the go.
    if mends and skill is None:
        raise WorldError(f"In {where}, an activity that 'mends' needs a 'skill'.")
    return Activity(
        label=_text(raw, "label", where),
        doing=_text(raw, "doing", where),
        minutes=_minutes(raw.get("minutes"), where),
        when=when,
        satisfies={need: float(amount) for need, amount in satisfies.items()},
        writes=writes,
        reads=reads,
        only_when=only_when,
        removes=removes,
        skill=skill,
        sleep=sleep,
        may_find=float(may_find),
        with_find=with_find,
        costs={need: float(amount) for need, amount in costs.items()},
        until_dawn=until_dawn,
        tends=tends,
        mends=mends,
    )


def _text(raw: Mapping[str, Any], key: str, where: str) -> str:
    return text(raw, key, where, WorldError)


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


@dataclass(slots=True)
class WorldState:
    location: str
    underway: Underway | None = None
    plan: list[str] = field(default_factory=list)
    outcomes: list[Outcome] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Observation:
    """What is true right now, in plain words, for the mind and for the page.
    `things` are what is around it where it is (see surroundings), `weather` is
    empty when it is not known, and `notices` are what its chores tell it ("The
    lamp's oil is getting low."), and anything else it notices where it is (what is
    pinned on the noticeboard)."""

    time: str
    place: str
    things: tuple[str, ...]
    paths: str
    doing: str
    outcomes: tuple[str, ...]
    moves: tuple[str, ...]
    weather: str = ""
    notices: tuple[str, ...] = ()
    # For each walk on offer, by its label, what will be on offer on arriving that is
    # not on offer here, so a plan can walk somewhere and then do something there.
    onward: tuple[tuple[str, tuple[str, ...]], ...] = ()

    @property
    def surroundings(self) -> str:
        """What is around it, in a sentence, or "" for nothing."""
        return f"Around you: {join(self.things)}." if self.things else ""

    @property
    def labels(self) -> tuple[str, ...]:
        """Every move a plan may name: those on offer here, then those that can
        follow a walk, each once."""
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
        """The same, with what is around it and the moves on offer in a random
        order, and what can follow each walk too (see thinking.mind, which asks
        with it)."""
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
        if self.outcomes:
            lines.append("What came of your last choices:")
            lines += [f"- {outcome}" for outcome in self.outcomes]
        if self.moves:
            lines.append("You could:")
            lines += self.move_lines()
        return "\n".join(lines)


# --- The world --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Look:
    """What is true right now, for one look at the world, worked out only once
    however many places and moves the look goes over: the conditions that hold, how
    the chores stand, and what the resident has had enough of."""

    conditions: frozenset[str]
    chores: Mapping[str, str]
    enough: frozenset[str]


class World:
    def __init__(
        self,
        town: Town,
        clock: Clock,
        state: WorldState | None = None,
        conditions_source: Callable[[], frozenset[str]] | None = None,
        extras_source: Callable[[str], Sequence[Activity]] | None = None,
        weather_source: Callable[[], Weather | None] | None = None,
        chores_source: Callable[[], Mapping[str, str]] | None = None,
        stale_source: Callable[[], frozenset[str]] | None = None,
        enough_source: Callable[[], frozenset[str]] | None = None,
        notices_source: Callable[[str], Sequence[str]] | None = None,
    ) -> None:
        self.town = town
        self.clock = clock
        self.state = state if state is not None else WorldState(location=town.start)
        # Where to find out which conditions are true, asked each time they matter, so
        # a letter read a moment ago counts at once. Without one, a fixed set is used.
        self._conditions_source = conditions_source
        self._fixed_conditions: frozenset[str] = frozenset()
        # Where to find activities added to a place since the town was loaded (crafts
        # the owner has said yes to), by the place's key, asked each time they matter.
        self._extras_source = extras_source
        # Where to find the weather now, if anywhere: it is told to the mind.
        self._weather_source = weather_source
        # Where to find how each chore stands, by its key ("going", "low", "out").
        # Without one, every chore counts as going.
        self._chores_source = chores_source
        # Where to find which activities feel stale today (told to the resident), and
        # which it has had enough of for now (not on offer), by label.
        self._stale_source = stale_source
        self._enough_source = enough_source
        # Where to find what else it notices at a place, by the place's key, asked
        # each time it looks around (what is pinned on the noticeboard).
        self._notices_source = notices_source
        # When the last move finished, while the next planned one has yet to start,
        # so it starts then, however late it is caught up.
        self._free_since: datetime | None = None

    @property
    def stale(self) -> frozenset[str]:
        """The labels of the activities that feel stale today."""
        return self._stale_source() if self._stale_source else frozenset()

    @property
    def enough(self) -> frozenset[str]:
        """The labels of the activities it has had enough of for now."""
        return self._enough_source() if self._enough_source else frozenset()

    @property
    def chore_states(self) -> Mapping[str, str]:
        """How each of the town's chores stands right now."""
        known = self._chores_source() if self._chores_source else {}
        return {key: known.get(key, "going") for key in self.town.chores}

    @property
    def weather(self) -> Weather | None:
        """The weather now, if it is known."""
        return self._weather_source() if self._weather_source else None

    @property
    def conditions(self) -> frozenset[str]:
        """Which conditions are true right now, those of the chores still going
        among them."""
        return self._conditions_with(self.chore_states)

    def _conditions_with(self, chores: Mapping[str, str]) -> frozenset[str]:
        """The conditions true right now, with the chores standing as `chores`."""
        if self._conditions_source is not None:
            conditions = self._conditions_source()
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
        extras = self._extras_source(place.key) if self._extras_source else ()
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

    def choose(self, labels: Sequence[str]) -> list[Event]:
        """Take the mind's choice of one to three moves, and start the first that
        can."""
        if not self.idle:
            raise RuntimeError("Choices can only be made when nothing is under way.")
        if not 1 <= len(labels) <= MAX_MOVES_PER_CHOICE:
            raise ValueError(f"Choose between 1 and {MAX_MOVES_PER_CHOICE} moves.")
        self.state.outcomes = []
        self.state.plan = list(labels)
        self._free_since = None
        return self._start_next(self.clock.now())

    def possible_plan(self, labels: Sequence[str]) -> tuple[str, ...]:
        """A plan up to its first move that will not be possible: each move judged
        from wherever the ones before it leave the resident, and at the time it would
        start; whether conditions hold is judged by now. The moves after one that
        will not be possible are dropped too, since they were planned around it.

        Until the plan walks anywhere, an activity that is not on offer where the
        resident is, but is one walk away, gets that walk put in front of it (the
        shortest, if more than one place offers it), as the observation lists it
        under the walk. The plan is kept to MAX_MOVES_PER_CHOICE moves even so."""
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
        """The shortest walk from a place after which an activity with this label
        will be on offer on arriving, if any."""
        walks = [
            move
            for move in self._moves_from(place, at, look)
            if isinstance(move, Go)
            and any(
                activity.label == label
                for activity in self.activities_on_offer(
                    self.town.places[move.destination], _ends_at(move, at), look
                )
            )
        ]
        return min(walks, key=lambda walk: walk.minutes, default=None)

    def update(self) -> list[Event]:
        """Move time along by one step: finish what is due, or else start the next
        planned move. One step at a time, so whoever applies what a finished move
        did (the loop: mail read, a pin written) does so before the next move is
        checked: call it until nothing happens.

        After a long pause (the program was stopped, or the machine slept) this
        catches up, finishing and starting moves at the times they would have.
        """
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
        offered = self._moves_at(now, look) if underway is None else []
        here = {move.label for move in offered}
        onward = tuple(
            (
                move.label,
                tuple(
                    activity.label
                    for activity in self.activities_on_offer(
                        self.town.places[move.destination], _ends_at(move, now), look
                    )
                    if activity.label not in here
                ),
            )
            for move in offered
            if isinstance(move, Go)
        )
        return Observation(
            time=self._time_text(local, look.chores),
            place=f"You are {place.where}. {place.description}",
            things=tuple(place.things),
            paths=f"From here you can {join(paths, last=' or ')}." if paths else "",
            doing=doing,
            outcomes=tuple(outcome.describe() for outcome in self.state.outcomes),
            moves=tuple(move.label for move in offered),
            weather=(
                weather.describe(daylight=part_of_day(local) != "night")
                if (weather := self.weather)
                else ""
            ),
            notices=tuple(self._notices(look.chores)),
            onward=onward,
        )

    def _time_text(self, local: datetime, states: Mapping[str, str]) -> str:
        """The day, the part of it and the time, or no time while a chore that
        keeps time has run out (`states` says how each chore stands); and, on the
        resident's birthday in the town, that it is."""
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

    def _notices(self, states: Mapping[str, str]) -> list[str]:
        """What the chores running low or run out tell the resident (`states` says
        how each stands), which activities feel stale after yesterday, and what else
        it notices where it is."""
        notices = []
        for key, state in states.items():
            chore = self.town.chores[key]
            if state == "low":
                notices.append(chore.low)
            elif state == "out":
                notices.append(chore.gone)
        for doing in self._doings(self.stale):
            notices.append(f"After so much {doing} yesterday, it feels stale today.")
        if self._notices_source is not None:
            notices += self._notices_source(self.state.location)
        return notices

    def _doings(self, labels: frozenset[str]) -> list[str]:
        """How the activities with these labels read while under way, each once, in
        the order the town lists them."""
        doings = {}
        for place in self.town.places.values():
            for activity in self.activities_in(place):
                if activity.label in labels:
                    doings.setdefault(activity.label, activity.doing)
        return list(doings.values())

    def _moves_at(self, moment: datetime, look: _Look) -> list[Move]:
        return self._moves_from(self.place, moment, look)

    def _moves_from(self, place: Place, moment: datetime, look: _Look) -> list[Move]:
        """The moves on offer at a place at a moment: its walks, then what can be
        done there."""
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
        """What can be done at a place at a moment: its activities for that part of
        the day (its own crafts among them) whose conditions hold now, and that the
        resident has not had enough of. `look` is what is true now, if already
        worked out."""
        part = part_of_day(to_local(moment))
        look = look or self._look()
        return [
            activity
            for activity in self.activities_in(place)
            if activity.possible_in(part)
            and (activity.only_when is None or activity.only_when in look.conditions)
            and activity.label not in look.enough
        ]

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
    """When a move started at `at` ends: after its minutes, or at dawn for one that
    lasts until dawn, if that comes first."""
    ends_at = at + timedelta(minutes=move.minutes)
    if isinstance(move, Activity) and move.until_dawn:
        ends_at = min(ends_at, next_dawn(at))
    return ends_at


def _when_text(parts: frozenset[str]) -> str:
    order = ["early morning", "morning", "afternoon", "evening", "night"]
    names = [
        ("at night" if part == "night" else f"in the {part}")
        for part in order
        if part in parts
    ]
    return join(names, last=" or ")
