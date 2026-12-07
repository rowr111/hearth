"""The resident's identity: written by the owner in TOML, only ever read by the program.

The identity folder holds one TOML file for the resident. Its name and species live
there as data, not in code, and so do the name of the town it lives in, if the owner
gives one, how it, the owner and the town are named in the pages' other languages
([names.ja]), if the owner says, and the look it is drawn with, if the owner chooses
one other than its species' (see site.art.find_look).

Beside it, the lines file (LINES_FILE) holds the owner's character lines. It is read
once, when the database is new, and its lines written into it (see
resident.character); from then on they are the database's, and the file is never read
again.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hearth.toml_files import entry_list, flag, load_toml, optional_text, text


class IdentityError(Exception):
    """The identity file is missing or has something hearth cannot read."""


@dataclass(frozen=True, slots=True)
class CharacterLine:
    """A line the owner wrote about who the resident is, as the lines file gives it.
    A `locked` line the resident never changes."""

    text: str
    locked: bool = False


# The file of the owner's character lines, beside the identity file.
LINES_FILE = "lines.toml"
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
