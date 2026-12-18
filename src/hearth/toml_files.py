"""Reading hearth's TOML files, and checking their entries: a mistake is reported as
that file's own kind of error, saying where it is.
"""

import math
import tomllib
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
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
    """A file's data, for a file the pages need. Raises `error`, saying it could not
    read `what` ("the map"), if the file cannot be opened or is not valid TOML."""
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as problem:
        raise error(f"Could not read {what} in {path}: {problem}") from None


@dataclass(frozen=True, slots=True)
class Entry:
    """A table in a TOML file, being checked: its fields, where it is ("find 3"), and
    the error its file raises."""

    raw: Mapping[str, Any]
    where: str
    error: type[Exception]

    def mistake(self, says: str) -> Exception:
        """The error for a mistake in the entry, saying where it is."""
        return self.error(f"In {self.where}, {says}")

    def text(self, key: str) -> str:
        """Its `key`, which must be some text, trimmed."""
        value = self.raw.get(key)
        if not isinstance(value, str) or not value.strip():
            raise self.mistake(f"'{key}' must be some text.")
        return value.strip()

    def optional_text(self, key: str) -> str | None:
        """Its `key` as text, if it is there; None if it is not. Never empty, so a
        default can follow it with `or`."""
        return self.text(key) if key in self.raw else None

    def choice[T: str](self, key: str, choices: Collection[T]) -> T:
        """Its `key`, which must be one of `choices`."""
        value = self.raw.get(key)
        if not is_one_of(value, choices):
            raise self.mistake(f"'{key}' must be one of {sorted(choices)}.")
        return value

    def optional_choice[T: str](self, key: str, choices: Collection[T]) -> T | None:
        """Its `key` as one of `choices`, if it is there; None if it is not."""
        return self.choice(key, choices) if key in self.raw else None

    def choices[T: str](
        self, key: str, choices: Collection[T], what: str
    ) -> frozenset[T]:
        """Its `key`, a list of some of `choices` (`what` they are, for the mistake);
        none if it is not there."""
        value = self.raw.get(key, [])
        if not isinstance(value, list) or not all(
            is_one_of(item, choices) for item in value
        ):
            raise self.mistake(f"'{key}' must list {what} from {list(choices)}.")
        return frozenset(value)

    def flag(self, key: str, default: bool = False) -> bool:
        """Its `key`, which must be true or false; `default` if it is not there."""
        value = self.raw.get(key, default)
        if not isinstance(value, bool):
            raise self.mistake(f"'{key}' must be true or false.")
        return value

    def words(self, key: str, of: str) -> tuple[str, ...]:
        """Its `key`, a list of some text each, trimmed (`of` what, for the mistake);
        none if it is not there."""
        value = self.raw.get(key, [])
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item.strip() for item in value
        ):
            raise self.mistake(f"'{key}' must be a list of {of}.")
        return tuple(item.strip() for item in value)

    def entries(self, key: str, noun: str) -> Iterator[Entry]:
        """The [[`key`]] entries in it (see entries)."""
        return entries(self.raw, key, self.error, noun, self.where)


def entries(
    data: Mapping[str, Any],
    key: str,
    error: type[Exception],
    noun: str,
    within: str = "",
) -> Iterator[Entry]:
    """The [[`key`]] entries in `data` (in `within`, if that is not the file itself),
    each a table, named `noun` and its number; none if there are none."""
    value = data.get(key, [])
    if not isinstance(value, list):
        where = f"In {within}, " if within else ""
        raise error(f"{where}'{key}' must be a list of [[{key}]] entries.")
    for number, raw in enumerate(value, start=1):
        where = f"{within}, {noun} {number}" if within else f"{noun} {number}"
        if not isinstance(raw, Mapping):
            raise error(f"In {where}: each [[{key}]] entry must be a table.")
        yield Entry(raw, where, error)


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


def is_one_of[T: str](value: object, choices: Collection[T]) -> TypeIs[T]:
    """A text among `choices`. A list or object never is, even where `choices` is a
    dict or set, which cannot look one up."""
    return isinstance(value, str) and value in choices
