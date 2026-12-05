"""Reading hearth's TOML files (the town's content, the list of models, the identity,
the pages' wording and map): loading one, and the checks their entries share. Each check takes the error to raise, so a mistake
is reported as that file's own kind of error, saying where it is.
"""

import math
import tomllib
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any, TypeIs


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


def read_toml(path: Path, error: type[Exception], what: str) -> dict[str, Any]:
    """A file's data, for a file the pages cannot be shown without. Raises `error`,
    saying it could not read `what` ("the map"), if the file cannot be opened, for
    any reason, or is not valid TOML."""
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as problem:
        raise error(f"Could not read {what} in {path}: {problem}") from None


def text(raw: Any, key: str, where: str, error: type[Exception]) -> str:
    """An entry's `key`, which must be some text, trimmed."""
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise error(f"In {where}, '{key}' must be some text.")
    return value.strip()


def optional_text(raw: Any, key: str, where: str, error: type[Exception]) -> str | None:
    """An entry's `key`, which must be some text, trimmed, if it is there; None if it
    is not. Never empty, so a default can follow it with `or`."""
    return text(raw, key, where, error) if key in raw else None


def choice[T: str](
    raw: Mapping[str, Any],
    key: str,
    where: str,
    error: type[Exception],
    choices: Collection[T],
) -> T:
    """An entry's `key`, which must be one of `choices`."""
    value = raw.get(key)
    if not isinstance(value, str) or value not in choices:
        raise error(f"In {where}, '{key}' must be one of {sorted(choices)}.")
    return value


def optional_choice[T: str](
    raw: Mapping[str, Any],
    key: str,
    where: str,
    error: type[Exception],
    choices: Collection[T],
) -> T | None:
    """An entry's `key`, which must be one of `choices`, if it is there; None if it
    is not."""
    return choice(raw, key, where, error, choices) if key in raw else None


def flag(
    raw: Mapping[str, Any],
    key: str,
    where: str,
    error: type[Exception],
    default: bool = False,
) -> bool:
    """An entry's `key`, which must be true or false; `default` if it is not there."""
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise error(f"In {where}, '{key}' must be true or false.")
    return value


def entry_list(
    data: Mapping[str, Any], key: str, error: type[Exception], where: str = ""
) -> list[Any]:
    """The [[`key`]] entries in `data` (in `where`, if that is not the file itself),
    as a list, each still to be checked; none if there are none."""
    value = data.get(key, [])
    if not isinstance(value, list):
        within = f"In {where}, " if where else ""
        raise error(f"{within}'{key}' must be a list of [[{key}]] entries.")
    return value


def same_keys(
    given: Iterable[str], wanted: Iterable[str], error: type[Exception], what: str
) -> None:
    """Raises `error` unless `given` is exactly `wanted`, saying what is missing and
    what is unknown, after `what` ("The map's spots must be the town's places")."""
    given, wanted = set(given), set(wanted)
    missing, unknown = sorted(wanted - given), sorted(given - wanted)
    if missing or unknown:
        raise error(f"{what}: missing {missing}, unknown {unknown}.")


def repeated(values: Iterable[str]) -> list[str]:
    """The values that come more than once, each once, in order."""
    return sorted(value for value, count in Counter(values).items() if count > 1)


def is_number(value: Any) -> bool:
    """A real number: not true or false, and not NaN or infinite, which TOML and JSON
    can both carry."""
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def is_fraction(value: Any) -> bool:
    """A real number from 0 to 1."""
    return is_number(value) and 0 <= value <= 1


def is_whole(value: object) -> TypeIs[int]:
    """A whole number: not true or false, which TOML and JSON can both carry, and
    which Python counts as whole numbers."""
    return isinstance(value, int) and not isinstance(value, bool)
