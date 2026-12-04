"""Reading the town's content files (its places, finds and happenings): loading one,
and the checks their entries share. Each check takes the error to raise, so a mistake
is reported as that file's own kind of error, saying where it is. Loading a file, and
the checks any of hearth's TOML files share, are in toml_files; the town's own check,
for the parts of the day an entry is for, is here.
"""

from collections.abc import Collection
from typing import Any

from hearth.town.clock import PARTS_OF_DAY


def parts_of_day(raw: Any, where: str, error: type[Exception]) -> frozenset[str]:
    """An entry's `when`: the parts of the day it is for (none for any time)."""
    when = raw.get("when", [])
    if (
        not isinstance(when, list)
        or not all(isinstance(part, str) for part in when)
        or not set(when) <= set(PARTS_OF_DAY)
    ):
        raise error(
            f"In {where}, 'when' must list parts of the day from {list(PARTS_OF_DAY)}."
        )
    return frozenset(when)


def fits_part(when: Collection[str], part: str) -> bool:
    """Whether an entry for the parts of the day `when` (none for any time) is for
    `part`."""
    return not when or part in when
