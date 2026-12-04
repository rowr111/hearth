"""Tidying the gallery's cabinet: the resident, looking over its work, files what it
wrote into folders it names and arranges itself, with the small model.

Plain code decides when it tidies (see loop.reading) and keeps the limits on the
folders as the moves are made (see making.works). The resident is told how the
cabinet stands: its folders, and those inside them; every piece in it, newest
first, numbered, with where it is filed, and how a piece not filed yet begins; and,
when the cabinet holds more than it has room for, how many to take out to the
archive. It answers with its moves: pieces to file, each by its number into a
folder by name (inside one at the top, by that one's name, or at the top itself),
which is made if new, a piece filed already being moved; folders to rename; and
pieces to take out. What it answers is read here, and anything that names no piece,
or is not a name, is left out (see parse_tidy). When it cannot be asked, it tidies
nothing, and the cabinet is kept to its room by taking the oldest out.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from hearth.making.works import MOST_FOLDER_CHARS, MOST_IN_FOLDER, MOST_TOP_FOLDERS
from hearth.resident.character import Character
from hearth.resident.identity import Identity
from hearth.thinking.budget import Budget
from hearth.thinking.calls import allowed, ask_or_none
from hearth.thinking.prompts import introduction, own_texts
from hearth.thinking.providers.request import Provider, Request
from hearth.toml_files import is_whole
from hearth.town.clock import town_moment
from hearth.words import one_line

log = logging.getLogger(__name__)

MAX_TOKENS = 8000

TIDY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "file": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "piece": {"type": "integer"},
                    "folder": {"type": "string"},
                    "inside": {"type": "string"},
                },
                "required": ["piece", "folder", "inside"],
                "additionalProperties": False,
            },
        },
        "rename": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "folder": {"type": "string"},
                    "inside": {"type": "string"},
                    "to": {"type": "string"},
                },
                "required": ["folder", "inside", "to"],
                "additionalProperties": False,
            },
        },
        "take_out": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["file", "rename", "take_out"],
    "additionalProperties": False,
}


@dataclass(frozen=True, slots=True)
class TidyPiece:
    """A piece in the cabinet, as the resident is told of it: its title and form,
    how many parts it has (a serial's; 1 for a piece on its own), the folder it is
    filed in, by its name and the name of the one it is inside, if any (None,
    loose), and how it begins."""

    title: str
    form: str
    parts: int
    folder: str | None
    inside: str | None
    start: str


@dataclass(frozen=True, slots=True)
class TidyContext:
    """How the cabinet stands, as the resident looks it over at `now`: its folders,
    each by its name and the name of the one it is inside, if any; its pieces,
    newest first; and how many it has room for."""

    now: datetime
    folders: tuple[tuple[str, str | None], ...]
    pieces: tuple[TidyPiece, ...]
    room: int


@dataclass(frozen=True, slots=True)
class Filing:
    """A piece, by its number in the cabinet (from 1), to file in the folder named
    `folder`, inside the one at the top named `inside` (None, at the top)."""

    piece: int
    folder: str
    inside: str | None


@dataclass(frozen=True, slots=True)
class Renaming:
    """The folder named `folder`, inside the one named `inside` (None, at the top),
    to be called `to`."""

    folder: str
    inside: str | None
    to: str


@dataclass(frozen=True, slots=True)
class Tidy:
    """The resident's moves: folders to rename, pieces to file, and pieces, by their
    numbers, to take out to the archive."""

    renamed: tuple[Renaming, ...]
    filed: tuple[Filing, ...]
    taken_out: tuple[int, ...]


class Tidier(Protocol):
    def tidy(self, context: TidyContext) -> Tidy | None:
        """The resident's moves, or None if it makes none."""
        ...


class ScriptedTidier:
    """With simple rules: it makes no moves, so its pieces stay loose, and the
    oldest go to the archive past the cabinet's room."""

    def tidy(self, context: TidyContext) -> Tidy | None:
        return None


class ModelTidier:
    """Tidying with the small model, so it never uses the big one."""

    def __init__(
        self,
        provider: Provider,
        identity: Identity,
        budget: Budget,
        character: Character | None = None,
    ) -> None:
        self.provider = provider
        self.identity = identity
        self.budget = budget
        self.character = character

    def tidy(self, context: TidyContext) -> Tidy | None:
        model = self.provider.routine_model
        if not allowed(self.budget, model, "tidy the cabinet"):
            return None
        request = Request(
            model=model,
            system=tidy_system_prompt(self.identity, own_texts(self.character)),
            prompt=tidy_prompt(context),
            max_tokens=MAX_TOKENS,
            effort="low",
            schema=TIDY_SCHEMA,
        )
        text = ask_or_none(self.provider, self.budget, request, "tidy the cabinet")
        return parse_tidy(text, len(context.pieces)) if text is not None else None


def tidy_system_prompt(identity: Identity, own_lines: Sequence[str] = ()) -> str:
    """The limits on folders are told as making.works keeps them, so it can keep
    to them."""
    return (
        f"{introduction(identity, own_lines)}\n\n"
        "You are in the gallery, looking over your writing in its wooden cabinet of "
        "drawers, where anyone who visits your town may read it. You keep it in "
        "folders you name and arrange yourself: up to "
        f"{MOST_TOP_FOLDERS} at the top of the cabinet, and up to {MOST_IN_FOLDER} "
        "inside each of those, never deeper, each name a few words, at most "
        f"{MOST_FOLDER_CHARS} characters. Name and arrange them however suits you: "
        "by what the pieces are about, their form, a season, a feeling.\n\n"
        "Tidy as you like: file each piece not filed yet in a folder, a new one if "
        "none suits; move a piece to another folder; rename a folder. A folder left "
        "empty is let go. When the cabinet holds more than it has room for, choose "
        "which pieces to take out to the archive, where anyone may still read them. "
        "A serial is filed, moved or taken out whole.\n\n"
        "Anyone of any age may see your folders' names, so keep them right for "
        "that, and never write links or anyone's personal details in them."
    )


def tidy_prompt(context: TidyContext) -> str:
    parts = [f"It is {town_moment(context.now)}.", ""]
    if context.folders:
        parts.append("Your folders:")
        for name, inside in context.folders:
            if inside is None:
                parts.append(f"- {name}")
                parts += [
                    f"  - {inner}" for inner, outer in context.folders if outer == name
                ]
    else:
        parts.append("You have no folders yet.")
    parts += ["", "In the cabinet, newest first:"]
    for number, piece in enumerate(context.pieces, start=1):
        what = (
            piece.form if piece.parts == 1 else f"{piece.form} in {piece.parts} parts"
        )
        if piece.folder is None:
            where = f'not filed yet; it begins "{piece.start}"'
        elif piece.inside is None:
            where = f"in {piece.folder}"
        else:
            where = f"in {piece.folder}, inside {piece.inside}"
        parts.append(f'{number}. "{piece.title}", {what}, {where}')
    loose = sum(piece.folder is None for piece in context.pieces)
    if loose:
        parts += ["", f"File each piece not filed yet ({loose} of them) in a folder."]
    over = len(context.pieces) - context.room
    if over > 0:
        parts += [
            "",
            (
                f"The cabinet has room for {context.room} and holds "
                f"{len(context.pieces)}: take out at least {over}. If you take out "
                "too few, the oldest go."
            ),
        ]
    parts += [
        "",
        (
            "Answer with: as file, each piece to file or move, by its number, with "
            "the name of its folder as folder, and as inside the name of the folder "
            'at the top it is inside, or "" for a folder at the top itself; as '
            "rename, each folder to rename, by its name, with inside as for file, "
            "and its new name as to; and as take_out, the numbers of the pieces to "
            "take out to the archive. Leave any of them empty if you have nothing "
            "of that to do."
        ),
    ]
    return "\n".join(parts)


def parse_tidy(text: str, pieces: int) -> Tidy | None:
    """The resident's moves, from its answer `text` (as TIDY_SCHEMA asks), for a
    cabinet of `pieces`; or None, logged, if it cannot be read. A move naming no
    piece, or no folder, is left out; a piece is moved once, the first time it is
    named, and one taken out is not filed too."""
    try:
        data = json.loads(text)
        filing, renaming, taking = data["file"], data["rename"], data["take_out"]
        if not all(isinstance(x, list) for x in (filing, renaming, taking)):
            raise TypeError("the moves are not lists")
    except (ValueError, KeyError, TypeError) as error:
        log.warning("The tidy could not be read: %s", error)
        return None
    taken_out = tuple(
        dict.fromkeys(n for n in taking if is_whole(n) and 1 <= n <= pieces)
    )
    filed: dict[int, Filing] = {}
    for move in filing:
        if not isinstance(move, dict):
            continue
        piece, folder = move.get("piece"), _name(move.get("folder"))
        if not is_whole(piece) or not 1 <= piece <= pieces or folder is None:
            continue
        if piece not in filed and piece not in taken_out:
            filed[piece] = Filing(piece, folder, _name(move.get("inside")))
    renamed = tuple(
        Renaming(folder, _name(move.get("inside")), to)
        for move in renaming
        if isinstance(move, dict)
        and (folder := _name(move.get("folder"))) is not None
        and (to := _name(move.get("to"))) is not None
    )
    return Tidy(renamed, tuple(filed.values()), taken_out)


def _name(value: object) -> str | None:
    """A folder's name as answered, on one line, or None for none."""
    if not isinstance(value, str):
        return None
    name = one_line(value)
    return name or None
