"""Small happenings: things the resident cannot control, such as an owl in the night.

Now and then, at a random moment, something small happens: about every
MEAN_GAP of town time on average, never sooner than MIN_GAP after the last, so they
cannot be foreseen (see next_moment). What happens is made up by the model for that
moment (see thinking.happener), or, with simple rules or when the model cannot be
asked, picked from the list in content/happenings.toml, of those that could happen
right then (here, at this time of day, asleep or awake), by weight. A happening
pushes some needs up or down at once, goes in the feed, and may make a memory, so the
resident's days never settle into one pattern. None comes again, or one much like it,
within REPEAT_WITHIN (see too_close).

A happening the model makes up moves at most MAX_NEEDS needs, each by one of SIZES,
and is remembered at MEMORY when it is worth remembering, so whatever it says, it
never moves the resident far.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from hearth.remembering.fixation import content_words
from hearth.toml_files import is_number, load_toml, text
from hearth.town.content import parts_of_day
from hearth.town.moves import NEEDS
from hearth.town.world import Town

# How often something happens, on average, and how soon after the last at the
# soonest, in town time.
MEAN_GAP = timedelta(hours=10)
MIN_GAP = timedelta(minutes=30)
# How long a happening is not repeated, nor one much like it, and how much of their
# content words two happenings may share before they count as much alike.
REPEAT_WITHIN = timedelta(days=3)
ALIKE_SHARE = 0.6
# A made-up happening: how much it may move each need it touches, how many needs at
# most, and how strong a memory it makes when it is worth remembering.
type Size = Literal["small", "noticeable"]
SIZES: dict[Size, float] = {"small": 0.05, "noticeable": 0.1}
MAX_NEEDS = 2
MEMORY = 0.4


class HappeningsError(Exception):
    """content/happenings.toml has a mistake in it."""


@dataclass(frozen=True, slots=True)
class Happening:
    """`changes` say how much it moves each need (above 0 stronger, below 0 eased),
    and `memory` is the strength of the memory it makes, if any. For one from the
    list, `weight` is how likely it is to be picked, `where` are place keys (empty
    for anywhere), `when` parts of the day (empty for any time), and `asleep` True
    or False if it only happens asleep or awake."""

    text: str
    changes: Mapping[str, float]
    memory: float | None = None
    weight: float = 1.0
    where: frozenset[str] = frozenset()
    when: frozenset[str] = frozenset()
    asleep: bool | None = None

    def could_happen(self, place: str, part: str, asleep: bool) -> bool:
        return (
            (not self.where or place in self.where)
            and (not self.when or part in self.when)
            and (self.asleep is None or self.asleep == asleep)
        )


def next_moment(after: datetime, rng: random.Random) -> datetime:
    """When the next happening comes, after `after`: a random wait, MEAN_GAP on
    average and never shorter than MIN_GAP, as unforeseeable as can be (each moment
    as likely as the next to be the one)."""
    rest = (MEAN_GAP - MIN_GAP).total_seconds()
    return after + MIN_GAP + timedelta(seconds=rng.expovariate(1 / rest))


def too_close(words: str, recent: Sequence[str]) -> bool:
    """Whether a happening is one of the recent ones, or reads much like one: they
    share most of their content words."""
    mine = content_words(words)
    for other in recent:
        if words == other:
            return True
        theirs = content_words(other)
        shared = len(mine & theirs) / max(1, min(len(mine), len(theirs)))
        if mine and theirs and shared >= ALIKE_SHARE:
            return True
    return False


def made_up(
    words: str, needs: Mapping[str, bool], size: Size, memorable: bool
) -> Happening:
    """A happening the model made up: `needs` maps each need it touches to whether
    it makes it stronger (True) or eases it (False)."""
    if not 1 <= len(needs) <= MAX_NEEDS or not set(needs) <= set(NEEDS):
        raise ValueError(f"A happening moves 1 to {MAX_NEEDS} of the needs {NEEDS}.")
    amount = SIZES[size]
    return Happening(
        text=words,
        changes={
            need: amount if stronger else -amount for need, stronger in needs.items()
        },
        memory=MEMORY if memorable else None,
    )


def pick_listed(
    happenings: Sequence[Happening],
    place: str,
    part: str,
    asleep: bool,
    recent: Sequence[str],
    rng: random.Random,
) -> Happening | None:
    """One of the listed happenings that could happen here and now, and is not too
    close to a recent one, picked by weight; or None if none could."""
    could = [
        h
        for h in happenings
        if h.could_happen(place, part, asleep) and not too_close(h.text, recent)
    ]
    if not could:
        return None
    return rng.choices(could, weights=[h.weight for h in could])[0]


def load_happenings(path: Path, town: Town) -> tuple[Happening, ...]:
    return parse_happenings(load_toml(path, HappeningsError), town)


def parse_happenings(data: Mapping[str, Any], town: Town) -> tuple[Happening, ...]:
    raw = data.get("happenings", [])
    if not isinstance(raw, list):
        raise HappeningsError("'happenings' must be a list of [[happenings]].")
    happenings = tuple(
        _parse(item, f"happening {number}", town)
        for number, item in enumerate(raw, start=1)
    )
    texts = [happening.text for happening in happenings]
    duplicates = sorted({text for text in texts if texts.count(text) > 1})
    if duplicates:
        raise HappeningsError(f"These happenings are listed twice: {duplicates}.")
    return happenings


def _parse(raw: Any, where: str, town: Town) -> Happening:
    if not isinstance(raw, Mapping):
        raise HappeningsError(f"In {where}: a happening must be a table.")
    words = text(raw, "text", where, HappeningsError)
    weight = raw.get("weight")
    if not is_number(weight) or weight <= 0:
        raise HappeningsError(f"In {where}, 'weight' must be a number above 0.")
    changes = raw.get("changes")
    if not isinstance(changes, Mapping) or not changes:
        raise HappeningsError(f"In {where}, 'changes' must map needs to amounts.")
    for need, amount in changes.items():
        if need not in NEEDS:
            raise HappeningsError(
                f"In {where}, {need!r} is not a need; needs are {NEEDS}."
            )
        if not (is_number(amount) and -1 <= amount <= 1):
            raise HappeningsError(
                f"In {where}, how much it moves {need} must be from -1 to 1."
            )
    places = raw.get("where", [])
    if not isinstance(places, list) or not set(places) <= set(town.places):
        raise HappeningsError(
            f"In {where}, 'where' must list places from {sorted(town.places)}."
        )
    when = parts_of_day(raw, where, HappeningsError)
    asleep = raw.get("asleep")
    if asleep is not None and not isinstance(asleep, bool):
        raise HappeningsError(f"In {where}, 'asleep' must be true or false.")
    memory = raw.get("memory")
    if memory is not None and not _fraction(memory):
        raise HappeningsError(f"In {where}, 'memory' must be from 0 to 1.")
    return Happening(
        text=words,
        changes={need: float(amount) for need, amount in changes.items()},
        memory=float(memory) if memory is not None else None,
        weight=float(weight),
        where=frozenset(places),
        when=when,
        asleep=asleep,
    )


def _fraction(value: Any) -> bool:
    return is_number(value) and 0 <= value <= 1
