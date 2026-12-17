"""The kinds of move the world can offer, and the needs that activities ease. A move
is known by its label, plain words the mind picks from ("tinker at the workbench"),
so labels never hold internal ids.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Literal, get_origin

from hearth.literals import literal_values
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
MAKINGS: tuple[Making, ...] = literal_values(Making)
type Writing = Literal["diary", "letter", "pin"] | Making
WRITINGS: tuple[Writing, ...] = literal_values(Writing)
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
READINGS: tuple[Reading, ...] = literal_values(Reading)
type Removal = Literal["pin"]
REMOVALS: tuple[Removal, ...] = literal_values(Removal)

# What an activity can do with a find it is holding: keep it, put it back, put it on
# the shelf of half-mended things, or, if it is food, eat it.
type WithFind = Literal["keep", "leave", "mend", "eat"]
WITH_FIND: tuple[WithFind, ...] = literal_values(WithFind)

# The crafts an activity can be practice at.
type Skill = Literal["tinkering", "writing", "painting", "music"]
SKILLS: tuple[Skill, ...] = literal_values(Skill)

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
    """Something to do in a place, such as tinkering at the workbench. `writes`,
    `reads` and `removes` name what finishing it writes, reads or takes away;
    `only_when`, a condition it needs; `skill`, the craft it practices; `sleep`, that
    it is sleep; `may_find`, the chance of a find, and `with_find`, what it does with
    one; `costs`, what one go raises; `until_dawn`, ending at dawn if sooner; `tends`,
    the chore it keeps going; `mends`, working on the next half-mended thing."""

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


# A move is saved whole, every field, so something under way finishes as it began even
# if the town changes; a field missing from an older save keeps its default.
def move_to_json(move: Move) -> dict[str, Any]:
    data: dict[str, Any] = {"kind": "go" if isinstance(move, Go) else "activity"}
    for each in fields(move):
        value = getattr(move, each.name)
        if isinstance(value, frozenset):
            value = sorted(value)
        elif isinstance(value, Mapping):
            value = dict(value)
        data[each.name] = value
    return data


def move_from_json(data: dict[str, Any]) -> Move:
    kind = Go if data["kind"] == "go" else Activity
    values = {}
    for each in fields(kind):
        if each.name not in data:
            continue
        value = data[each.name]
        if get_origin(each.type) is frozenset:
            value = frozenset(value)
        values[each.name] = value
    return kind(**values)
