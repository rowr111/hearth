"""The resident's identity: written by the owner in TOML, only ever read by the program.

One TOML file holds its name, species, town, names in other languages and look, as
data rather than code. The lines file (LINES_FILE) beside it is read once, when the
database is new; from then on the lines are the database's.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hearth.errors import HearthError
from hearth.toml_files import entry_list, flag, load_toml, optional_text, text


class IdentityError(HearthError):
    """The identity file is missing or has something hearth cannot read."""


@dataclass(frozen=True, slots=True)
class CharacterLine:
    """A line the owner wrote about the resident; a `locked` one it never changes."""

    text: str
    locked: bool = False


# The file of the owner's character lines, beside the identity file.
LINES_FILE = "lines.toml"
# What the resident calls the owner, if the identity file does not say.
DEFAULT_KEEPER = "the Keeper"
# What the identity file can name in another language.
NAMED = ("name", "species", "keeper", "town")
# A look is named plainly, as its file is: "raccoon", "red panda".
_LOOK = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]*")


@dataclass(frozen=True, slots=True)
class Names:
    """How the resident, the owner and the town are named in one language."""

    name: str
    species: str
    keeper: str
    town: str | None = None


@dataclass(frozen=True, slots=True)
class Identity:
    """`names` are its names in other languages, by code ("ja"), as far as the file
    says; `look` is the look it is drawn with, if not its species'."""

    name: str
    species: str
    keeper: str = DEFAULT_KEEPER
    interests: tuple[str, ...] = ()
    names: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    town: str | None = None
    look: str | None = None

    def names_in(self, language: str) -> Names:
        """Its names in `language` as the file gives them, or else as in English."""
        given = self.names.get(language, {})
        return Names(
            name=given.get("name", self.name),
            species=given.get("species", self.species),
            keeper=given.get("keeper", self.keeper),
            town=given.get("town", self.town) if self.town else None,
        )

    def names_taken(self) -> list[str]:
        """Its and the owner's names in every language: no one may take them, and
        they never count toward the fixation ceilings."""
        taken = [self.name, self.keeper]
        for language in self.names:
            names = self.names_in(language)
            taken += [names.name, names.keeper]
        return taken


def load_resident(identity_dir: Path) -> Identity:
    """Load the one resident's identity from the identity folder."""
    files = sorted(
        path for path in identity_dir.glob("*.toml") if path.name != LINES_FILE
    )
    if not files:
        raise IdentityError(
            f"No identity file in {identity_dir}. Copy content/identity.example.toml "
            "there, and give it the resident's name."
        )
    if len(files) > 1:
        names = ", ".join(file.name for file in files)
        raise IdentityError(
            f"Found {len(files)} identity files in {identity_dir} ({names}). "
            "hearth has one resident, so keep just one."
        )
    return load_identity(files[0])


def load_lines(identity_dir: Path) -> tuple[CharacterLine, ...]:
    """The owner's character lines, from the lines file in the identity folder."""
    path = identity_dir / LINES_FILE
    data = load_toml(
        path,
        IdentityError,
        missing=(
            f"No lines file at {path}. Copy content/lines.example.toml there and "
            "write the resident's lines: hearth reads them once, when its database "
            "is new."
        ),
    )
    return tuple(
        _parse_line(raw, f"{LINES_FILE}, line entry {number}")
        for number, raw in enumerate(
            entry_list(data, "lines", IdentityError, LINES_FILE), start=1
        )
    )


def load_identity(path: Path) -> Identity:
    data = load_toml(path, IdentityError, missing=f"No identity file at {path}.")
    return _parse(data, path.name)


def _parse(data: dict[str, Any], source: str) -> Identity:
    name = text(data, "name", source, IdentityError)
    species = text(data, "species", source, IdentityError)
    keeper = optional_text(data, "keeper", source, IdentityError) or DEFAULT_KEEPER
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
        keeper=keeper,
        interests=tuple(interest.strip() for interest in interests),
        names=_parse_names(data.get("names"), source),
        town=optional_text(data, "town", source, IdentityError),
        look=_parse_look(data, source),
    )


def _parse_look(data: dict[str, Any], source: str) -> str | None:
    """The look the owner chose, if any: a plain name, as its file's."""
    look = optional_text(data, "look", source, IdentityError)
    if look is not None and not _LOOK.fullmatch(look):
        raise IdentityError(
            f"In {source}, 'look' is the plain name of a look, such as \"raccoon\"."
        )
    return look


def _parse_names(value: object, source: str) -> dict[str, dict[str, str]]:
    """Its names in other languages, a [names.<code>] table each; which languages
    the pages have is theirs to check."""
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
        names[language] = {key: text(given, key, where, IdentityError) for key in given}
    return names


def _parse_line(raw: object, where: str) -> CharacterLine:
    if not isinstance(raw, dict):
        raise IdentityError(
            f"In {where}: each entry needs a 'text' and an optional 'locked'."
        )
    return CharacterLine(
        text=text(raw, "text", where, IdentityError),
        locked=flag(raw, "locked", where, IdentityError),
    )
