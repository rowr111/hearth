"""Needs and mood, worked out by plain code with no model call.

Each need is a level from 0 (satisfied) to 1 (desperate). Needs rise steadily with
time; an activity eases the needs it satisfies, gradually over its length, and a need
that is being eased does not rise meanwhile. An activity can also cost some needs, as
a long walk tires, and things the resident cannot control, such as rain while it is
outdoors, make some needs rise faster. Loneliness, left to itself, grows ever more
slowly and levels off: being alone for a while is not so bad. Repetition raises the
novelty need, and doing something new eases it: Juniper fears boredom.

Only sleep rests fully. Resting while awake eases the rest need only down to a floor,
and awake at night it rises faster and resting does not ease it, so the night pulls
the resident toward sleep however restful its day was.

The mind never sees the numbers, only plain feelings ("quite curious, a little tired").
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Self

from hearth.town.moves import NEEDS, Activity
from hearth.words import join

# How much each need rises per hour of world time.
# Company rises slowly; letters in the mailbox ease it.
RISE_PER_HOUR: Mapping[str, float] = {
    "rest": 0.06,
    "curiosity": 0.05,
    "company": 0.02,
    "expression": 0.04,
    "quiet": 0.03,
    "novelty": 0.02,
}

# Left to itself, a need here rises ever more slowly as it builds, and levels off at
# this level instead of growing without end.
SETTLES_AT: Mapping[str, float] = {"company": 0.6}

# While asleep, needs other than the ones sleep eases rise this much more slowly, so a
# night's sleep leaves the resident better off, not hungrier for everything else.
SLEEP_RISE_FACTOR = 0.25

# Resting while awake eases these needs only down to this level, and never brings one
# already below it back up: only sleep rests fully.
AWAKE_FLOORS: Mapping[str, float] = {"rest": 0.3}

# Awake at night, these needs rise this much faster per hour, and resting does not
# ease them.
NIGHT_RISES: Mapping[str, float] = {"rest": 0.1}

STARTING_LEVELS: Mapping[str, float] = {
    "rest": 0.3,
    "curiosity": 0.5,
    "company": 0.2,
    "expression": 0.4,
    "quiet": 0.2,
    "novelty": 0.3,
}

# Boredom: how many recent activities count, how much a repeat adds to the novelty
# need for each time it was already done recently, and how much something new eases it.
REPEAT_WINDOW = 6
REPEAT_RISE = 0.08
NEW_RELIEF = 0.1

# How each need feels when it is strong, and the words for how strong, strongest first.
FEELINGS: Mapping[str, str] = {
    "rest": "tired",
    "curiosity": "curious",
    "company": "lonely",
    "expression": "eager to make something",
    "quiet": "frazzled",
    "novelty": "bored",
}
STRENGTHS = ((0.8, "very"), (0.6, "quite"), (0.4, "a little"))
MOODS = ((0.7, "cheerful"), (0.5, "content"), (0.3, "a bit low"))
LOWEST_MOOD = "grumpy"


@dataclass(slots=True)
class Needs:
    levels: dict[str, float]
    updated_at: datetime
    recent: list[str] = field(default_factory=list)

    @classmethod
    def start(cls, at: datetime) -> Self:
        return cls(levels=dict(STARTING_LEVELS), updated_at=at)

    def advance(
        self,
        until: datetime,
        activity: Activity | None,
        extra: Mapping[str, float] | None = None,
        night: bool = False,
    ) -> None:
        """Move the needs along to `until`, with `activity` under way the whole time.
        `extra` is how much faster some needs rise, per hour, meanwhile, and `night`
        is whether it is night the whole time.

        The caller splits time at each start and finish, so one call never spans a
        change of activity, and where night begins and ends. Time never runs
        backwards: an earlier `until` does nothing.
        """
        if until <= self.updated_at:
            return
        hours = (until - self.updated_at).total_seconds() / 3600
        eases = activity.satisfies if activity is not None else {}
        costs = activity.costs if activity is not None else {}
        asleep = activity is not None and activity.sleep
        up_at_night = night and not asleep
        for need in NEEDS:
            level = self.levels[need]
            if need in eases and not (up_at_night and need in NIGHT_RISES):
                change = -eases[need] * (hours * 60 / activity.minutes)
                if not asleep and need in AWAKE_FLOORS:
                    change = max(change, min(0.0, AWAKE_FLOORS[need] - level))
            else:
                rate = RISE_PER_HOUR[need] * (SLEEP_RISE_FACTOR if asleep else 1.0)
                change = _rise(level, rate, hours, SETTLES_AT.get(need))
                if up_at_night:
                    change += NIGHT_RISES.get(need, 0.0) * hours
            if need in costs:
                change += costs[need] * (hours * 60 / activity.minutes)
            if extra:
                change += extra.get(need, 0.0) * hours
            self.levels[need] = _clamp(level + change)
        self.updated_at = until

    def nudge(self, changes: Mapping[str, float]) -> None:
        """Raise (or, given less than 0, ease) some needs at once, as being woken in
        the night does."""
        for need, change in changes.items():
            self.levels[need] = _clamp(self.levels[need] + change)

    def finished(self, activity: Activity) -> None:
        """Note that an activity was finished, for boredom."""
        repeats = self.recent.count(activity.label)
        if repeats:
            change = REPEAT_RISE * repeats
        else:
            change = -NEW_RELIEF
        self.levels["novelty"] = _clamp(self.levels["novelty"] + change)
        self.recent = [*self.recent, activity.label][-REPEAT_WINDOW:]

    @property
    def mood(self) -> float:
        """From 0 (grumpy) to 1 (cheerful): lower when needs are strong, overall and
        especially the strongest one."""
        values = [self.levels[need] for need in NEEDS]
        return _clamp(1 - (0.5 * sum(values) / len(values) + 0.5 * max(values)))

    def strongest(self) -> list[str]:
        """Need names from strongest to weakest."""
        return sorted(NEEDS, key=lambda need: self.levels[need], reverse=True)

    def describe(self) -> str:
        """How Juniper feels, in plain words, for the observation."""
        felt = []
        for need in self.strongest():
            strength = _first_at_or_above(self.levels[need], STRENGTHS)
            if strength is not None:
                felt.append(f"{strength} {FEELINGS[need]}")
        mood = _first_at_or_above(self.mood, MOODS) or LOWEST_MOOD
        feelings = f"You feel {join(felt)}." if felt else "You feel at ease."
        return f"{feelings} On the whole you are {mood}."


def _first_at_or_above(
    value: float, scale: tuple[tuple[float, str], ...]
) -> str | None:
    return next((word for threshold, word in scale if value >= threshold), None)


def _rise(level: float, rate: float, hours: float, settles_at: float | None) -> float:
    """How much a need rises in `hours` on its own, at `rate` an hour: steadily, or,
    with `settles_at`, ever more slowly towards that level (worked out exactly, so a
    long stretch comes out the same as many short ones), and not at all from above
    it."""
    if settles_at is None:
        return rate * hours
    if level >= settles_at:
        return 0.0
    settled = settles_at - (settles_at - level) * math.exp(-rate * hours / settles_at)
    return settled - level


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))
