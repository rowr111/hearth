"""The resident's identity: written by the owner in TOML, only ever read by the program.

The identity folder holds one TOML file for the resident. Its name, species and the
owner's character lines live there as data, not in code.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class IdentityError(Exception):
    """The identity file is missing or has something hearth cannot read."""


@dataclass(frozen=True, slots=True)
class CharacterLine:
    text: str
    locked: bool = False


# What the resident calls the owner, if the identity file does not say.
DEFAULT_KEEPER = "the Keeper"


@dataclass(frozen=True, slots=True)
class Identity:
    name: str
    species: str
    lines: tuple[CharacterLine, ...]
    keeper: str = DEFAULT_KEEPER
    interests: tuple[str, ...] = ()


def load_resident(identity_dir: Path) -> Identity:
    """Load the one resident's identity from the identity folder."""
    files = sorted(identity_dir.glob("*.toml"))
    if not files:
        raise IdentityError(
            f"No identity file in {identity_dir}. Copy content/identity.example.toml "
            "there, give it the resident's name, and write its lines."
        )
    if len(files) > 1:
        names = ", ".join(file.name for file in files)
        raise IdentityError(
            f"Found {len(files)} identity files in {identity_dir} ({names}). "
            "hearth has one resident, so keep just one."
        )
    return load_identity(files[0])


def load_identity(path: Path) -> Identity:
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        raise IdentityError(f"No identity file at {path}.") from None
    except tomllib.TOMLDecodeError as error:
        raise IdentityError(f"{path.name} is not valid TOML: {error}") from error
    return _parse(data, path.name)


def _parse(data: dict[str, Any], source: str) -> Identity:
    name = _required_text(data, "name", source)
    species = _required_text(data, "species", source)
    raw_lines = data.get("lines", [])
    if not isinstance(raw_lines, list):
        raise IdentityError(
            f"In {source}, 'lines' must be a list of [[lines]] entries."
        )
    lines = tuple(
        _parse_line(raw, f"{source}, line entry {number}")
        for number, raw in enumerate(raw_lines, start=1)
    )
    keeper = (
        _required_text(data, "keeper", source) if "keeper" in data else DEFAULT_KEEPER
    )
    interests = data.get("interests", [])
    if not isinstance(interests, list) or not all(
        isinstance(interest, str) and interest.strip() for interest in interests
    ):
        raise IdentityError(
            f"In {source}, 'interests' must be a list of words, such as "
            '["old clocks", "the moon"].'
        )
    return Identity(
        name=name,
        species=species,
        lines=lines,
        keeper=keeper,
        interests=tuple(interest.strip() for interest in interests),
    )


def _parse_line(raw: object, where: str) -> CharacterLine:
    if not isinstance(raw, dict):
        raise IdentityError(
            f"In {where}: each entry needs a 'text' and an optional 'locked'."
        )
    text = _required_text(raw, "text", where)
    locked = raw.get("locked", False)
    if not isinstance(locked, bool):
        raise IdentityError(f"In {where}: 'locked' must be true or false.")
    return CharacterLine(text=text, locked=locked)


def _required_text(data: dict[str, Any], key: str, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise IdentityError(f"In {where}: '{key}' must be some text.")
    return value.strip()
