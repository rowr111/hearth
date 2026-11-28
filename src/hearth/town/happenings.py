"""Small happenings: things the resident cannot control, such as an owl in the night.

They are listed in content/happenings.toml. Every hour, at most one of those that
could happen right then (here, at this time of day, asleep or awake) does, each by its
own chance. A happening pushes some needs up or down at once, goes in the feed, and
may make a memory, so the resident's days never settle into one pattern.
"""

import random
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from hearth.town.clock import part_of_day
from hearth.town.moves import NEEDS
from hearth.town.world import PARTS_OF_DAY, Town


class HappeningsError(Exception):
    """content/happenings.toml has a mistake in it."""


@dataclass(frozen=True, slots=True)
class Happening:
    """`where` are place keys (empty for anywhere), `when` parts of the day (empty
    for any time), and `asleep` True or False if it only happens asleep or awake.
    `memory` is the strength of the memory it makes, if any."""

    text: str
    chance: float
    changes: Mapping[str, float]
    where: frozenset[str] = frozenset()
    when: frozenset[str] = frozenset()
    asleep: bool | None = None
    memory: float | None = None

    def could_happen(self, place: str, part: str, asleep: bool) -> bool:
        return (
            (not self.where or place in self.where)
            and (not self.when or part in self.when)
            and (self.asleep is None or self.asleep == asleep)
        )


def load_happenings(path: Path, town: Town) -> tuple[Happening, ...]:
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except tomllib.TOMLDecodeError as error:
        raise HappeningsError(f"{path.name} is not valid TOML: {error}") from error
    return parse_happenings(data, town)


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


def pick(
    happenings: Sequence[Happening],
    place: str,
    local: datetime,
    asleep: bool,
    rng: random.Random,
) -> Happening | None:
    """At most one happening for this hour: of those that could happen here and now
    (`local` is the local time), in a random order, the first whose chance comes up."""
    part = part_of_day(local)
    could = [h for h in happenings if h.could_happen(place, part, asleep)]
    rng.shuffle(could)
    return next((h for h in could if rng.random() < h.chance), None)


def _parse(raw: Any, where: str, town: Town) -> Happening:
    if not isinstance(raw, Mapping):
        raise HappeningsError(f"In {where}: a happening must be a table.")
    text = raw.get("text")
    if not isinstance(text, str) or not text.strip():
        raise HappeningsError(f"In {where}, 'text' must be some text.")
    chance = raw.get("chance")
    if not _fraction(chance):
        raise HappeningsError(f"In {where}, 'chance' must be from 0 to 1.")
    changes = raw.get("changes")
    if not isinstance(changes, Mapping) or not changes:
        raise HappeningsError(f"In {where}, 'changes' must map needs to amounts.")
    for need, amount in changes.items():
        if need not in NEEDS:
            raise HappeningsError(
                f"In {where}, {need!r} is not a need; needs are {NEEDS}."
            )
        if not (_number(amount) and -1 <= amount <= 1):
            raise HappeningsError(
                f"In {where}, how much it moves {need} must be from -1 to 1."
            )
    places = raw.get("where", [])
    if not isinstance(places, list) or not set(places) <= set(town.places):
        raise HappeningsError(
            f"In {where}, 'where' must list places from {sorted(town.places)}."
        )
    when = raw.get("when", [])
    if not isinstance(when, list) or not set(when) <= PARTS_OF_DAY:
        raise HappeningsError(
            f"In {where}, 'when' must list parts of the day from {sorted(PARTS_OF_DAY)}."
        )
    asleep = raw.get("asleep")
    if asleep is not None and not isinstance(asleep, bool):
        raise HappeningsError(f"In {where}, 'asleep' must be true or false.")
    memory = raw.get("memory")
    if memory is not None and not _fraction(memory):
        raise HappeningsError(f"In {where}, 'memory' must be from 0 to 1.")
    return Happening(
        text=text.strip(),
        chance=float(chance),
        changes={need: float(amount) for need, amount in changes.items()},
        where=frozenset(places),
        when=frozenset(when),
        asleep=asleep,
        memory=float(memory) if memory is not None else None,
    )


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _fraction(value: Any) -> bool:
    return _number(value) and 0 <= value <= 1
