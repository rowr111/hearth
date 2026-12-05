"""The kinds of move the world can offer, and the needs that activities ease.

Moves are identified by their label, which is plain words ("tinker at the workbench").
Labels are what the mind sees and picks from, so they never contain internal ids.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from hearth.town.content import fits_part

NEEDS = ("rest", "curiosity", "company", "expression", "quiet", "novelty")

# What an activity can write, or read, when it is finished: a painting or a tune
# counts as something it makes, as a work written at the desk does.
type Making = Literal["work", "painting", "tune"]
MAKINGS: tuple[Making, ...] = ("work", "painting", "tune")
type Writing = Literal["diary", "letter", "pin"] | Making
WRITINGS: tuple[Writing, ...] = ("diary", "letter", "pin", *MAKINGS)
type Reading = Literal[
    "diary",
    "mail",
    "finds",
    "notes",
    "web",
    "works",
    "book",
    "mending",
    "paintings",
    "jukebox",
    "hollow",
]
READINGS: tuple[Reading, ...] = (
    "diary",
    "mail",
    "finds",
    "notes",
    "web",
    "works",
    "book",
    "mending",
    "paintings",
    "jukebox",
    "hollow",
)
type Removal = Literal["pin"]
REMOVALS: tuple[Removal, ...] = ("pin",)

# What an activity can do with something the resident has just found and is holding:
# keep it in its collection, put it back, or put it on the shelf of half-mended
# things; or, if it is food, wash it in the stream and eat it.
type WithFind = Literal["keep", "leave", "mend", "eat"]
WITH_FIND: tuple[WithFind, ...] = ("keep", "leave", "mend", "eat")

# The crafts an activity can be practice at.
type Skill = Literal["tinkering", "writing", "painting", "music"]
SKILLS: tuple[Skill, ...] = ("tinkering", "writing", "painting", "music")

# Things that can be true or not, depending on what has happened, and the reason an
# activity that needs one is refused while it is not true.
CONDITIONS = {
    "older diary": "there is nothing older in the diary to read yet",
    "mail waiting": "there is no mail waiting",
    "letter to answer": "there is no letter to answer",
    "room on the board": "the noticeboard is full",
    "something pinned": "nothing is pinned on the noticeboard",
    "holding a find": "you are not holding anything you found",
    "holding something broken": "you are not holding anything broken",
    "holding something to keep": "you are not holding anything you could keep",
    "holding food": "you are not holding anything to eat",
    "a gift in the hollow": (
        "nothing is waiting in the willow's hollow, or your paws are full"
    ),
    "has finds": "there is nothing in your collection yet",
    "has notes": "there are no notes to reread yet",
    "something to look up": "there is nothing you are wondering about to look up",
    "room to write": "you have written all you can for today",
    "has works": "you have not written anything of your own yet",
    "room to read": "you have read all you can for today",
    "room to paint": "you have painted all you can for today",
    "room to play": "you have made up all the tunes you can for today",
    "paintings hung": "no paintings hang in the gallery yet",
    "tunes in the jukebox": "there are no tunes in the jukebox yet",
    "clear sky": "the sky is not clear",
    "dry": "it is wet out",
}


@dataclass(frozen=True, slots=True)
class Activity:
    """Something to do in a place, such as tinkering at the workbench.

    `writes`, `reads` and `removes` name what finishing it writes, reads or takes
    away, such as the diary or a pin on the noticeboard, if anything. `only_when`
    names a condition it needs, such as there being older diary entries; it is only
    on offer while that is true. `skill` names the craft it is practice at, if any,
    and `sleep` marks sleeping, when the day's reflection happens. `may_find` is the
    chance, from 0 to 1, that finishing it comes across something (see finds), and
    `with_find` what it does with something just found ("keep", "leave", "mend"
    or "eat").
    `costs` says how much one go raises some needs, as a long walk tires, and
    `until_dawn` that it ends at dawn if that comes first, as sleep does. `tends`
    names the chore one go keeps going, such as the lamp, if any. `mends` marks a
    go at the workbench, which works on the next thing on the shelf of half-mended
    things, if there is one (see loop.workbench).
    """

    label: str
    doing: str
    minutes: float
    when: frozenset[str]
    satisfies: Mapping[str, float]
    writes: Writing | None = None
    reads: Reading | None = None
    only_when: str | None = None
    removes: Removal | None = None
    skill: Skill | None = None
    sleep: bool = False
    may_find: float = 0.0
    with_find: WithFind | None = None
    costs: Mapping[str, float] = field(default_factory=dict)
    until_dawn: bool = False
    tends: str | None = None
    mends: bool = False

    def possible_in(self, part_of_day: str) -> bool:
        return fits_part(self.when, part_of_day)


@dataclass(frozen=True, slots=True)
class Go:
    """Walking to a neighboring place."""

    label: str
    doing: str
    minutes: float
    destination: str


type Move = Activity | Go
