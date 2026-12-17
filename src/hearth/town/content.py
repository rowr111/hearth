"""The parts of the day an entry in the town's content files is for."""

from collections.abc import Collection

from hearth.toml_files import Entry
from hearth.town.clock import PARTS_OF_DAY


def parts_of_day(entry: Entry) -> frozenset[str]:
    """An entry's `when`: the parts of the day it is for (none for any time)."""
    return entry.choices("when", PARTS_OF_DAY, "parts of the day")


def fits_part(when: Collection[str], part: str) -> bool:
    """Whether an entry for the parts of the day `when` (none for any time) is for
    `part`."""
    return not when or part in when
