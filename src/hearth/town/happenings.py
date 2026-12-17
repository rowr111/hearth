"""Small happenings: things the resident cannot control, such as an owl in the night.

About MEAN_GAP of town time apart, something small happens, made up by the model or
picked by weight from content/happenings.toml. It moves some needs, goes in the feed
and may make a memory; none much like it comes again within REPEAT_WITHIN.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from hearth.config import CONTENT_DIR
from hearth.errors import HearthError
from hearth.remembering.fixation import too_close
from hearth.toml_files import (
    Entry,
    entries,
    is_fraction,
    is_number,
    load_toml,
    repeated,
)
from hearth.town.content import fits_part, parts_of_day
from hearth.town.moves import NEEDS, need_amounts
from hearth.town.world import Town

# The town's happenings.
HAPPENINGS_FILE = CONTENT_DIR / "happenings.toml"
# How often something happens, on average, and how soon after the last at the
# soonest, in town time.
MEAN_GAP = timedelta(hours=10)
MIN_GAP = timedelta(minutes=30)
# How long a happening is not repeated, nor one much like it.
REPEAT_WITHIN = timedelta(days=3)
# A made-up happening: how much it may move each need it touches, how many needs at
# most, and how strong a memory it makes when it is worth remembering.
type Size = Literal["small", "noticeable"]
SIZES: dict[Size, float] = {"small": 0.05, "noticeable": 0.1}
MAX_NEEDS = 2
MEMORY = 0.4


class HappeningsError(HearthError):
    """content/happenings.toml has a mistake in it."""


@dataclass(frozen=True, slots=True)
class Happening:
    """`changes` say how much it moves each need (above 0 stronger, below 0 eased),
    and `memory` how strong a memory it makes. A listed one is picked by `weight`,
    only at `where` and `when` (empty for any), and only asleep or awake if `asleep`."""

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
            and fits_part(self.when, part)
            and (self.asleep is None or self.asleep == asleep)
        )


def next_moment(after: datetime, rng: random.Random) -> datetime:
    """When the next happening comes, after `after`: a random wait, MEAN_GAP on
    average and never shorter than MIN_GAP, as unforeseeable as can be (each moment
    as likely as the next to be the one)."""
    rest = (MEAN_GAP - MIN_GAP).total_seconds()
    return after + MIN_GAP + timedelta(seconds=rng.expovariate(1 / rest))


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
    happenings = tuple(
        _parse(entry, town)
        for entry in entries(data, "happenings", HappeningsError, "happening")
    )
    duplicates = repeated(happening.text for happening in happenings)
    if duplicates:
        raise HappeningsError(f"These happenings are listed twice: {duplicates}.")
    return happenings


def _parse(entry: Entry, town: Town) -> Happening:
    words = entry.text("text")
    weight = entry.raw.get("weight")
    if not is_number(weight) or weight <= 0:
        raise entry.mistake("'weight' must be a number above 0.")
    changes = need_amounts(entry, "changes", "moves", lowest=-1, required=True)
    places = entry.choices("where", sorted(town.places), "places")
    when = parts_of_day(entry)
    asleep = entry.raw.get("asleep")
    if asleep is not None and not isinstance(asleep, bool):
        raise entry.mistake("'asleep' must be true or false.")
    memory = entry.raw.get("memory")
    if memory is not None and not is_fraction(memory):
        raise entry.mistake("'memory' must be from 0 to 1.")
    return Happening(
        text=words,
        changes=changes,
        memory=float(memory) if memory is not None else None,
        weight=float(weight),
        where=places,
        when=when,
        asleep=asleep,
    )
