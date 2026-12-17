"""The kinds of move the world can offer, and the needs that activities ease. A move
is known by its label, plain words the mind picks from ("tinker at the workbench"),
so labels never hold internal ids.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from hearth.toml_files import Entry, is_number
from hearth.town.content import fits_part

NEEDS = ("rest", "curiosity", "company", "expression", "quiet", "novelty")


def need_amounts(
    entry: Entry, key: str, verb: str, *, lowest: int = 0, required: bool = False
) -> dict[str, float]:
    """An entry's `key`, a table of needs and how much it `verb` each, from `lowest`
    to 1; none if it is not there, unless it is `required`."""
    value = entry.raw.get(key, None if required else {})
    if not isinstance(value, Mapping) or (required and not value):
        raise entry.mistake(f"'{key}' must map needs to amounts.")
    for need, amount in value.items():
        if need not in NEEDS:
            raise entry.mistake(f"{need!r} is not a need; needs are {NEEDS}.")
        if not (is_number(amount) and lowest <= amount <= 1):
            raise entry.mistake(
                f"how much it {verb} {need} must be from {lowest} to 1."
            )
    return {need: float(amount) for need, amount in value.items()}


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

# What an activity can do with a find it is holding: keep it, put it back, put it on
# the shelf of half-mended things, or, if it is food, eat it.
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
    away (the diary, a pin); `only_when` a condition it is on offer only while true;
    `skill` the craft it practices; `sleep` marks sleeping, when reflection happens.
    `may_find` is the chance finishing it comes across something, and `with_find`
    what it does with a find. `costs` is how much one go raises some needs;
    `until_dawn` ends it at dawn if that is sooner; `tends` names the chore it keeps
    going; `mends` works on the next half-mended thing (see loop.workbench).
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
