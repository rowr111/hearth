"""Needs and mood, worked out by plain code with no model call.

Each need is a level from 0 (satisfied) to 1 (desperate). Needs rise with time; an
activity eases those it satisfies over its length, and may cost others, as a long walk
tires. Only sleep rests fully, and the night pulls toward sleep. The mind never sees
the numbers, only plain feelings ("quite curious, a little tired").
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Self

from hearth.storage import db_time, parse_db_time
from hearth.town.moves import NEEDS, Activity
from hearth.words import join


@dataclass(frozen=True, slots=True)
class NeedRule:
    """How one need behaves: the level it `starts_at`, how much it `rises` per hour of
    world time, and how it `feels` when strong ("tired"). Some level off, rising ever
    more slowly toward `settles_at`; some ease only down to an `awake_floor` while
    awake, as only sleep rests fully; and some rise `night_rise` faster per hour awake
    at night, when resting does not ease them."""

    starts_at: float
    rises: float
    feels: str
    settles_at: float | None = None
    awake_floor: float | None = None
    night_rise: float = 0.0


# Each need's rules. Company rises slowly; letters in the mailbox ease it.
NEED_RULES: Mapping[str, NeedRule] = {
    "rest": NeedRule(
        starts_at=0.3, rises=0.06, feels="tired", awake_floor=0.3, night_rise=0.1
    ),
    "curiosity": NeedRule(starts_at=0.5, rises=0.05, feels="curious"),
    "company": NeedRule(starts_at=0.2, rises=0.02, feels="lonely", settles_at=0.6),
    "expression": NeedRule(starts_at=0.4, rises=0.04, feels="eager to make something"),
    "quiet": NeedRule(starts_at=0.2, rises=0.03, feels="frazzled"),
    "novelty": NeedRule(starts_at=0.3, rises=0.02, feels="bored"),
}

# While asleep, needs other than those sleep eases rise at this fraction of the rate.
SLEEP_RISE_FACTOR = 0.25

# Boredom: recent activities counted, novelty added per repeat, eased by something new.
REPEAT_WINDOW = 6
REPEAT_RISE = 0.08
NEW_RELIEF = 0.1

# The words for how strongly a need is felt, strongest first.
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
        levels = {need: rule.starts_at for need, rule in NEED_RULES.items()}
        return cls(levels=levels, updated_at=at)

    def to_json(self) -> dict[str, Any]:
        return {
            "levels": dict(self.levels),
            "updated_at": db_time(self.updated_at),
            "recent": list(self.recent),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        """As saved; a need added since starts at its starting level."""
        saved = data["levels"]
        return cls(
            levels={
                need: float(saved.get(need, rule.starts_at))
                for need, rule in NEED_RULES.items()
            },
            updated_at=parse_db_time(data["updated_at"]),
            recent=list(data["recent"]),
        )

    def advance(
        self,
        until: datetime,
        activity: Activity | None,
        extra: Mapping[str, float] | None = None,
        night: bool = False,
    ) -> None:
        """Move the needs along to `until`, with `activity` under way and `night` the
        same the whole time (the caller splits time where either changes); `extra` is
        how much faster some needs rise per hour. An earlier `until` does nothing."""
        if until <= self.updated_at:
            return
        hours = (until - self.updated_at).total_seconds() / 3600
        eases = activity.satisfies if activity is not None else {}
        costs = activity.costs if activity is not None else {}
        asleep = activity is not None and activity.sleep
        up_at_night = night and not asleep
        for need, rule in NEED_RULES.items():
            level = self.levels[need]
            if need in eases and not (up_at_night and rule.night_rise > 0):
                change = -eases[need] * (hours * 60 / activity.minutes)
                if not asleep and rule.awake_floor is not None:
                    change = max(change, min(0.0, rule.awake_floor - level))
            else:
                rate = rule.rises * (SLEEP_RISE_FACTOR if asleep else 1.0)
                change = _rise(level, rate, hours, rule.settles_at)
                if up_at_night:
                    change += rule.night_rise * hours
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
                felt.append(f"{strength} {NEED_RULES[need].feels}")
        mood = _first_at_or_above(self.mood, MOODS) or LOWEST_MOOD
        feelings = f"You feel {join(felt)}." if felt else "You feel at ease."
        return f"{feelings} On the whole you are {mood}."


def _first_at_or_above(
    value: float, scale: tuple[tuple[float, str], ...]
) -> str | None:
    return next((word for threshold, word in scale if value >= threshold), None)


def _rise(level: float, rate: float, hours: float, settles_at: float | None) -> float:
    """How much a need rises in `hours` at `rate` an hour: steadily, or with
    `settles_at` ever more slowly toward that level (exactly, so a long stretch comes
    out as many short ones do), and not at all from above it."""
    if settles_at is None:
        return rate * hours
    if level >= settles_at:
        return 0.0
    settled = settles_at - (settles_at - level) * math.exp(-rate * hours / settles_at)
    return settled - level


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))
