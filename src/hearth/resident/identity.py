"""The resident's identity: written by the owner in TOML, only ever read by the program.

The identity folder holds one TOML file for the resident. Its name, species and the
owner's character lines live there as data, not in code, and so do the name of the
town it lives in, if the owner gives one, how it, the owner and the town are named in
the pages' other languages ([names.ja]), if the owner says, and the look it is drawn
with, if the owner chooses one other than its species' (see site.art.find_look).
"""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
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
# What the identity file can say of each other language: the resident's name and
# species in it, what it calls the owner in it, and the town's name in it.
NAMED = ("name", "species", "keeper", "town")
# A look is named plainly, as its file is: "raccoon", "red panda".
_LOOK = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]*")


@dataclass(frozen=True, slots=True)
class Names:
    """How the resident, the owner and the town are named in one language: its name
    and species, what it calls the owner, and the town's name (None for a town the
    identity file does not name)."""

    name: str
    species: str
    keeper: str
    town: str | None = None


@dataclass(frozen=True, slots=True)
class Identity:
    """`town` is the name of the town it lives in, if the owner gives one. `names`
    are how it is named in languages other than English, by the language's code
    ("ja"), as far as the identity file says (see names_in). `look` names the look
    it is drawn with, if the owner chooses one; without it, its species' look."""

    name: str
    species: str
    lines: tuple[CharacterLine, ...]
    keeper: str = DEFAULT_KEEPER
    interests: tuple[str, ...] = ()
    names: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    town: str | None = None
    look: str | None = None

    def names_in(self, language: str) -> Names:
        """Its names in `language` (by its code), each as the identity file gives
        it for that language, or else as in English."""
        given = self.names.get(language, {})
        return Names(
            name=given.get("name", self.name),
            species=given.get("species", self.species),
            keeper=given.get("keeper", self.keeper),
            town=given.get("town", self.town) if self.town else None,
        )

    def names_taken(self) -> list[str]:
        """The names no one may take as their own: the resident's and the owner's, in
        every language it is named in."""
        taken = [self.name, self.keeper]
        for language in self.names:
            names = self.names_in(language)
            taken += [names.name, names.keeper]
        return taken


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
        names=_parse_names(data.get("names"), source),
        town=_required_text(data, "town", source) if "town" in data else None,
        look=_parse_look(data, source),
    )


def _parse_look(data: dict[str, Any], source: str) -> str | None:
    """The look the owner chose, if any: a plain name, as its file's."""
    if "look" not in data:
        return None
    look = _required_text(data, "look", source)
    if not _LOOK.fullmatch(look):
        raise IdentityError(
            f"In {source}, 'look' is the plain name of a look, such as \"raccoon\"."
        )
    return look


def _parse_names(value: object, source: str) -> dict[str, dict[str, str]]:
    """How it is named in other languages: a [names.<language>] table for each,
    giving any of its name, its species, what it calls the owner and the town's
    name. Which languages the pages have is the pages' to check."""
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(
        isinstance(given, dict) for given in value.values()
    ):
        raise IdentityError(
            f"In {source}, 'names' must be a table for each language, as [names.ja]."
        )
    names = {}
    for language, given in value.items():
        where = f"{source}, [names.{language}]"
        unknown = sorted(set(given) - set(NAMED))
        if unknown:
            raise IdentityError(
                f"In {where}: it can give {list(NAMED)}, not {unknown}."
            )
        names[language] = {key: _required_text(given, key, where) for key in given}
    return names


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
