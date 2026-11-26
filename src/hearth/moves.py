"""The kinds of move the world can offer, and the needs that activities ease.

Moves are identified by their label, which is plain words ("tinker at the workbench").
Labels are what the mind sees and picks from, so they never contain internal ids.
"""

from collections.abc import Mapping
from dataclasses import dataclass

NEEDS = ("rest", "curiosity", "company", "expression", "quiet", "novelty")

# What an activity can write when it is finished.
WRITINGS = ("diary",)


@dataclass(frozen=True, slots=True)
class Activity:
    """Something to do in a place, such as tinkering at the workbench.

    `writes` names what finishing it writes, such as a diary entry, if anything.
    """

    label: str
    doing: str
    minutes: float
    when: frozenset[str]
    satisfies: Mapping[str, float]
    writes: str | None = None

    def possible_in(self, part_of_day: str) -> bool:
        return not self.when or part_of_day in self.when


@dataclass(frozen=True, slots=True)
class Go:
    """Walking to a neighbouring place."""

    label: str
    doing: str
    minutes: float
    destination: str


type Move = Activity | Go
