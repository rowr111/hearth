"""Reading the town's content files (its places, finds and happenings): loading one,
and the checks their entries share. Each check takes the error to raise, so a mistake
is reported as that file's own kind of error, saying where it is.
"""

import math
import tomllib
from pathlib import Path
from typing import Any

from hearth.town.clock import PARTS_OF_DAY


def load_toml(
    path: Path, error: type[Exception], missing: str | None = None
) -> dict[str, Any]:
    """A content file's data. Raises `error` if it is not valid TOML, and, with
    `missing` given, with that message if there is no such file."""
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except FileNotFoundError:
        if missing is None:
            raise
        raise error(missing) from None
    except tomllib.TOMLDecodeError as problem:
        raise error(f"{path.name} is not valid TOML: {problem}") from problem


def text(raw: Any, key: str, where: str, error: type[Exception]) -> str:
    """An entry's `key`, which must be some text, trimmed."""
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise error(f"In {where}, '{key}' must be some text.")
    return value.strip()


def parts_of_day(raw: Any, where: str, error: type[Exception]) -> frozenset[str]:
    """An entry's `when`: the parts of the day it is for (none for any time)."""
    when = raw.get("when", [])
    if (
        not isinstance(when, list)
        or not all(isinstance(part, str) for part in when)
        or not set(when) <= PARTS_OF_DAY
    ):
        raise error(
            f"In {where}, 'when' must list parts of the day from {sorted(PARTS_OF_DAY)}."
        )
    return frozenset(when)


def is_number(value: Any) -> bool:
    """A real number: not true or false, and not NaN or infinite, which TOML and JSON
    can both carry."""
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )
