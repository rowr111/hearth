"""The kinds of move the world can offer, and the needs that activities ease.

Moves are identified by their label, which is plain words ("tinker at the workbench").
Labels are what the mind sees and picks from, so they never contain internal ids.
"""

from collections.abc import Mapping
from dataclasses import dataclass

NEEDS = ("rest", "curiosity", "company", "expression", "quiet", "novelty")

# What an activity can write, or read, when it is finished.
WRITINGS = ("diary", "letter")
READINGS = ("diary", "mail")

# Things that can be true or not, depending on what has happened, and the reason an
# activity that needs one is refused while it is not true.
CONDITIONS = {
    "older diary": "there is nothing older in the diary to read yet",
    "mail waiting": "there is no mail waiting",
    "letter to answer": "there is no letter to answer",
}


@dataclass(frozen=True, slots=True)
class Activity:
    """Something to do in a place, such as tinkering at the workbench.

    `writes` and `reads` name what finishing it writes or reads, such as the diary,
    if anything. `only_when` names a condition it needs, such as there being older
    diary entries; it is only on offer while that is true.
    """

    label: str
    doing: str
    minutes: float
    when: frozenset[str]
    satisfies: Mapping[str, float]
    writes: str | None = None
    reads: str | None = None
    only_when: str | None = None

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
