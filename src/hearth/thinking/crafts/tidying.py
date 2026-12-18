"""Tidying the gallery's cabinet with the small model: it files what it wrote into
folders it names. Plain code keeps the folders' limits (see making.cabinet), and
when it cannot be asked, takes out the oldest pieces to keep the cabinet to its room.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from hearth.making.cabinet import MOST_FOLDER_CHARS, MOST_IN_FOLDER, MOST_TOP_FOLDERS
from hearth.resident.identity import Identity
from hearth.thinking.answers import (
    INTEGER,
    STRING,
    array_of,
    json_object,
    list_number,
    list_of,
    object_schema,
    objects,
)
from hearth.thinking.brain import ModelThinker, Question
from hearth.thinking.prompts import introduction
from hearth.town.clock import town_moment
from hearth.words import numbered, one_line

log = logging.getLogger(__name__)

MAX_TOKENS = 8000

TIDY_SCHEMA = object_schema(
    {
        "file": list_of({"piece": INTEGER, "folder": STRING, "inside": STRING}),
        "rename": list_of({"folder": STRING, "inside": STRING, "to": STRING}),
        "take_out": array_of(INTEGER),
    }
)


@dataclass(frozen=True, slots=True)
class TidyPiece:
    """A piece in the cabinet as it is told; `parts` is 1 for a piece on its own, and
    `folder` None for a loose one."""

    title: str
    form: str
    parts: int
    folder: str | None
    inside: str | None
    start: str


@dataclass(frozen=True, slots=True)
class TidyContext:
    """How the cabinet stands at `now`; its `pieces` are newest first."""

    now: datetime
    folders: tuple[tuple[str, str | None], ...]
    pieces: tuple[TidyPiece, ...]
    room: int


@dataclass(frozen=True, slots=True)
class Filing:
    """Piece `piece` (from 1) to file in `folder`; `inside` None is at the top."""

    piece: int
    folder: str
    inside: str | None


@dataclass(frozen=True, slots=True)
class Renaming:
    """The folder `folder` (in `inside`, None at the top), to be called `to`."""

    folder: str
    inside: str | None
    to: str


@dataclass(frozen=True, slots=True)
class Tidy:
    """Its moves; `taken_out` are pieces, by number, to take out to the archive."""

    renamed: tuple[Renaming, ...]
    filed: tuple[Filing, ...]
    taken_out: tuple[int, ...]


class Tidier(Protocol):
    def tidy(self, context: TidyContext) -> Tidy | None:
        """The resident's moves, or None if it makes none."""
        ...


class ScriptedTidier:
    """No moves: pieces stay loose, and the oldest go to the archive past its room."""

    def tidy(self, context: TidyContext) -> Tidy | None:
        return None


@dataclass(frozen=True, slots=True)
class ModelTidier(ModelThinker):
    """Tidies with the small model only."""

    def tidy(self, context: TidyContext) -> Tidy | None:
        text = self.brain.ask_small_model(
            Question(
                system=tidy_system_prompt(self.identity, self.held_texts),
                prompt=tidy_prompt(context),
                max_tokens=MAX_TOKENS,
                schema=TIDY_SCHEMA,
                doing="tidy the cabinet",
                to="tidy the cabinet",
            )
        )
        return parse_tidy(text, len(context.pieces)) if text is not None else None


def tidy_system_prompt(identity: Identity, lines: Sequence[str] = ()) -> str:
    """The folders' limits are told as making.cabinet keeps them."""
    return (
        f"{introduction(identity, lines)}\n\n"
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
    pieces = map(_piece_line, context.pieces)
    parts += ["", *numbered("In the cabinet, newest first:", pieces)]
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


def _piece_line(piece: TidyPiece) -> str:
    what = piece.form if piece.parts == 1 else f"{piece.form} in {piece.parts} parts"
    if piece.folder is None:
        where = f'not filed yet; it begins "{piece.start}"'
    elif piece.inside is None:
        where = f"in {piece.folder}"
    else:
        where = f"in {piece.folder}, inside {piece.inside}"
    return f'"{piece.title}", {what}, {where}'


def parse_tidy(text: str, pieces: int) -> Tidy | None:
    """Its moves for `pieces` pieces, or None, logged, if unreadable. A piece moves
    once, as first named, and one taken out is not filed too."""
    data = json_object(text, "tidy")
    if data is None:
        return None
    filing, renaming, taking = (
        data.get("file"),
        data.get("rename"),
        data.get("take_out"),
    )
    if not all(isinstance(moves, list) for moves in (filing, renaming, taking)):
        log.warning("The tidy could not be read: the moves are not lists.")
        return None
    numbers = (list_number(n, pieces) for n in taking)
    taken_out = tuple(dict.fromkeys(n for n in numbers if n is not None))
    filed: dict[int, Filing] = {}
    for move in objects(filing):
        piece, folder = (
            list_number(move.get("piece"), pieces),
            _name(move.get("folder")),
        )
        if piece is None or folder is None:
            continue
        if piece not in filed and piece not in taken_out:
            filed[piece] = Filing(piece, folder, _name(move.get("inside")))
    renamed = tuple(
        Renaming(folder, _name(move.get("inside")), to)
        for move in objects(renaming)
        if (folder := _name(move.get("folder"))) is not None
        and (to := _name(move.get("to"))) is not None
    )
    return Tidy(renamed, tuple(filed.values()), taken_out)


def _name(value: object) -> str | None:
    """A folder's name as answered, on one line, or None for none."""
    if not isinstance(value, str):
        return None
    name = one_line(value)
    return name or None
