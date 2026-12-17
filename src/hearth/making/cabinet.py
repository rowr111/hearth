"""The gallery's cabinet, where the resident's writing is kept for anyone to read:
loose, or filed in folders it names itself (see file), at most MOST_TOP_FOLDERS at
the top and MOST_IN_FOLDER inside each, never deeper. It holds IN_CABINET, a serial
counting as one; past that, what it takes out goes to the archive (see take_out),
the oldest if it takes out too few. A serial taken out that goes on comes back
loose, and an emptied folder is let go.
"""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from operator import attrgetter

from hearth import storage
from hearth.making.works import Serial, Work, WorkError, Works, fitted
from hearth.storage import db_time, exists, parse_db_time
from hearth.words import fold

IN_CABINET = 50
# The cabinet's folders: how many at its top, how many inside each of those, and
# how long a name.
MOST_TOP_FOLDERS = 8
MOST_IN_FOLDER = 5
MOST_FOLDER_CHARS = 24


@dataclass(frozen=True, slots=True)
class Folder:
    """A folder of the cabinet: its name, the folder at the top of the cabinet it
    is inside (None, at the top itself), and when it was made."""

    id: int
    name: str
    inside: int | None
    made_at: datetime


@dataclass(frozen=True, slots=True)
class Kept:
    """Something in the gallery's cabinet, or its archive: a piece on its own (no
    `serial`, and `parts` the piece alone), or a serial with its parts so far, in
    order."""

    serial: Serial | None
    parts: tuple[Work, ...]

    @property
    def folder(self) -> int | None:
        """The folder it is filed in, if any (a serial's parts are kept together)."""
        return self.parts[0].folder

    @property
    def at(self) -> datetime:
        """When it was written: a serial when its newest part was."""
        return self.parts[-1].made_at

    @property
    def title(self) -> str:
        """Its title: a serial's own, or the piece's."""
        return self.serial.title if self.serial is not None else self.parts[0].title


class Cabinet:
    """Its writing as the gallery's cabinet keeps it, and the cabinet's folders (the
    works table's folder and archived columns, and the folders table)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.works = Works(conn)

    def in_cabinet(self) -> list[Kept]:
        """Its writing as the gallery's cabinet keeps it, loose or filed, not taken
        out to the archive: newest first, by when a piece, or a serial's newest
        part, was written; a serial once, with all its parts. It may be over
        IN_CABINET until the resident next tidies it (see archive_oldest)."""
        return self._kept(archived=False)

    def archived(self) -> list[Kept]:
        """Its writing taken out to the archive, as in_cabinet lists the cabinet's."""
        return self._kept(archived=True)

    def folders(self) -> list[Folder]:
        """The cabinet's folders, by name: those at its top, and those inside
        them."""
        rows = self.conn.execute(
            "SELECT id, name, inside, made_at FROM folders ORDER BY name, id"
        )
        return [_folder(row) for row in rows]

    def file(self, kept: Kept, name: str, inside: str | None, at: datetime) -> Folder:
        """File `kept` (a serial whole) in the folder named `name`, at the top or, with
        `inside`, in that top folder; made at `at` if there is none (names match but
        for case, spaces and marks), and a piece in the archive brought back. Returns
        the folder; raises WorkError for one that cannot be made."""
        with storage.transaction(self.conn):
            top = None
            if inside is not None:
                top = self._folder_named(inside, None, at)
            folder = self._folder_named(name, top.id if top else None, at)
            where, which = _whole(kept)
            self.conn.execute(
                f"UPDATE works SET folder = ?, archived = 0 WHERE {where}",
                (folder.id, which),
            )
        return folder

    def folder_named(self, name: str, inside: str | None = None) -> Folder | None:
        """The folder named `name` (but for case, spaces and marks, cut to fit as a
        name is), at the top of the cabinet or, with `inside`, inside the one at its
        top named that; None if there is none."""
        top = None
        if inside is not None:
            top = _named(inside, self._beside(None))
            if top is None:
                return None
        return _named(name, self._beside(top.id if top else None))

    def rename_folder(self, folder: Folder, name: str) -> Folder:
        """Call `folder` `name`, cut at a word to fit: the folder renamed. Raises
        WorkError if another beside it has that name."""
        name = fitted(name, MOST_FOLDER_CHARS, "A folder's name")
        with storage.transaction(self.conn):
            other = _named(name, self._beside(folder.inside))
            if other is not None and other.id != folder.id:
                raise WorkError(f'There is a folder called "{name}" there already.')
            self.conn.execute(
                "UPDATE folders SET name = ? WHERE id = ?", (name, folder.id)
            )
        return Folder(folder.id, name, folder.inside, folder.made_at)

    def take_out(self, kept: Kept) -> None:
        """Take `kept` (a serial whole) out of the cabinet, to the archive."""
        where, which = _whole(kept)
        with storage.transaction(self.conn):
            self.conn.execute(
                f"UPDATE works SET folder = NULL, archived = 1 WHERE {where}", (which,)
            )

    def archive_oldest(self, most: int = IN_CABINET) -> list[Kept]:
        """Take out to the archive whatever in the cabinet is past its newest
        `most`, the oldest first: those taken out."""
        with storage.transaction(self.conn):
            past = self.in_cabinet()[most:]
            for kept in past:
                self.take_out(kept)
        return past

    def drop_empty_folders(self) -> list[Folder]:
        """Let go of every folder with nothing in it, nor in any folder inside it:
        those let go."""
        dropped: list[Folder] = []
        with storage.transaction(self.conn):
            # Those inside others first, so a folder at the top emptied by it goes.
            for folder in sorted(self.folders(), key=lambda f: f.inside is None):
                filed = exists(self.conn, "works", "folder = ?", (folder.id,))
                within = exists(self.conn, "folders", "inside = ?", (folder.id,))
                if not filed and not within:
                    self.conn.execute("DELETE FROM folders WHERE id = ?", (folder.id,))
                    dropped.append(folder)
        return dropped

    def _kept(self, archived: bool) -> list[Kept]:
        """Its writing in the cabinet, or the archive (`archived`), as in_cabinet
        lists it. A serial always moves whole, so all its parts are in `writing`."""
        writing = self.works.writing(archived)
        serials = self.works.writing_serials(archived)
        parts: dict[int, list[Work]] = {}
        for work in writing:
            if work.serial is not None:
                parts.setdefault(work.serial, []).append(work)
        kept: list[Kept] = []
        for work in writing:
            if work.serial is None:
                kept.append(Kept(None, (work,)))
            elif (its := parts.pop(work.serial, None)) is not None:
                in_order = tuple(sorted(its, key=attrgetter("part")))
                kept.append(Kept(serials[work.serial], in_order))
        return kept

    def _beside(self, inside: int | None) -> list[Folder]:
        """The folders at the top of the cabinet (`inside` None), or inside the
        folder `inside`."""
        rows = self.conn.execute(
            "SELECT id, name, inside, made_at FROM folders WHERE inside IS ? "
            "ORDER BY name, id",
            (inside,),
        )
        return [_folder(row) for row in rows]

    def _folder_named(self, name: str, inside: int | None, at: datetime) -> Folder:
        """The folder named `name` (but for case, spaces and marks) at the top of
        the cabinet, or inside the folder `inside`; made at `at` if there is none,
        cut at a word to fit. Raises WorkError if it cannot be made: there are as
        many there as there may be, or `inside` is inside another already."""
        name = fitted(name, MOST_FOLDER_CHARS, "A folder's name")
        beside = self._beside(inside)
        found = _named(name, beside)
        if found is not None:
            return found
        if inside is None and len(beside) >= MOST_TOP_FOLDERS:
            raise WorkError(f"There are {MOST_TOP_FOLDERS} folders already.")
        if inside is not None:
            row = self.conn.execute(
                "SELECT inside FROM folders WHERE id = ?", (inside,)
            ).fetchone()
            if row is None or row["inside"] is not None:
                raise WorkError("A folder can only be inside one at the top.")
            if len(beside) >= MOST_IN_FOLDER:
                raise WorkError(
                    f"There are {MOST_IN_FOLDER} folders in that one already."
                )
        folder_id = self.conn.execute(
            "INSERT INTO folders (name, inside, made_at) VALUES (?, ?, ?)",
            (name, inside, db_time(at)),
        ).lastrowid
        assert folder_id is not None
        return Folder(folder_id, name, inside, at)


def _folder(row: sqlite3.Row) -> Folder:
    return Folder(
        id=row["id"],
        name=row["name"],
        inside=row["inside"],
        made_at=parse_db_time(row["made_at"]),
    )


def _named(name: str, folders: Sequence[Folder]) -> Folder | None:
    """The one of `folders` named `name`, but for case, spaces and marks, once cut
    to fit as a name is; None if none is (or `name` is empty)."""
    if not name.strip():
        return None
    wanted = fold(fitted(name, MOST_FOLDER_CHARS, "A folder's name"))
    return next((f for f in folders if fold(f.name) == wanted), None)


def _whole(kept: Kept) -> tuple[str, int]:
    """Which works `kept` is, for a query's WHERE and its value: a serial's every
    part, or the piece."""
    if kept.serial is not None:
        return "serial = ?", kept.serial.id
    return "id = ?", kept.parts[0].id
