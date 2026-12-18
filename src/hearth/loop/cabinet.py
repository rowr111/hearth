"""Looking over its writing at the gallery: rereading something of its own, and tidying
the writing cabinet, the tidier's moves as the limits allow, then the oldest out to
the archive."""

import logging
from datetime import datetime

from hearth.loop.life import Life
from hearth.making.cabinet import IN_CABINET, Cabinet, Folder, Kept
from hearth.making.works import WorkError, Works
from hearth.storage import transaction
from hearth.thinking.crafts.tidying import (
    Filing,
    Renaming,
    Tidier,
    TidyContext,
    TidyPiece,
)
from hearth.town.clock import when_text
from hearth.words import excerpt, join

# How strong the memory of tidying the gallery's cabinet starts.
TIDY_MEMORY_STRENGTH = 0.4

log = logging.getLogger(__name__)


class WritingCabinet:
    def __init__(self, life: Life, works: Works, tidier: Tidier) -> None:
        """`works` holds its writing, kept in the cabinet; `tidier` tidies it."""
        self.life = life
        self.works = works
        self.cabinet = Cabinet(works.conn)
        self.tidier = tidier

    def look_over(self, at: datetime, place: str) -> None:
        """Look over its writing: reread something of its own, then tidy."""
        self.reread(at, place)
        self.tidy(at, place)

    def reread(self, at: datetime, place: str) -> None:
        """Reread something of its own, at random: note what it was and what it said,
        and bring back the day it was written."""
        work = self.works.one_older(self.life.rng, skip=0)
        if work is None:
            return
        serial = self.works.serial(work.serial) if work.serial is not None else None
        if serial is not None:
            what = f'part {work.part} of "{serial.title}", "{work.title}"'
        else:
            what = f'{work.form}, "{work.title}"'
        text = (
            f"reread {what}, written {when_text(work.made_at, at)}: "
            f'"{excerpt(work.body)}"'
        )
        brought_back = self.life.reread(at, place, text, work.made_at)
        log.info(
            "Reread a piece of its own; %d memories from that day came back.",
            brought_back,
        )

    def tidy(self, at: datetime, place: str) -> None:
        """Tidy the cabinet if anything is unfiled or past IN_CABINET: the tidier's
        moves as the limits allow, then the oldest out and empty folders let go."""
        cabinet = self.cabinet
        pieces = cabinet.in_cabinet()
        if len(pieces) <= IN_CABINET and all(k.folder is not None for k in pieces):
            return
        before = cabinet.folders()
        names = {folder.id: folder for folder in before}
        context = TidyContext(
            now=at,
            folders=tuple(
                (f.name, names[f.inside].name if f.inside is not None else None)
                for f in before
            ),
            pieces=tuple(_piece(kept, names) for kept in pieces),
            room=IN_CABINET,
        )
        tidy = self.tidier.tidy(context)
        renamed = filed = 0
        taken_out: list[Kept] = []
        with transaction(self.life.conn):
            if tidy is not None:
                for renaming in tidy.renamed:
                    renamed += self._rename(renaming)
                for filing in tidy.filed:
                    filed += self._file(pieces[filing.piece - 1], filing, at)
                for number in tidy.taken_out:
                    cabinet.take_out(pieces[number - 1])
                    taken_out.append(pieces[number - 1])
            oldest = cabinet.archive_oldest(IN_CABINET)
            cabinet.drop_empty_folders()
            made = [f.name for f in cabinet.folders() if f.id not in names]
            text = _tidied(filed, made, renamed, len(taken_out) + len(oldest))
            if text is not None:
                self.life.memory.note(at, "did", place, text, TIDY_MEMORY_STRENGTH)
        log.info(
            "Tidied the cabinet: %d filed, %d folders made, %d renamed, %d taken "
            "out, %d oldest taken out.",
            filed,
            len(made),
            renamed,
            len(taken_out),
            len(oldest),
        )

    def _rename(self, renaming: Renaming) -> bool:
        """Rename the folder `renaming` names, if there is one by that name where it
        says and the new name is free beside it: whether it was."""
        folder = self.cabinet.folder_named(renaming.folder, renaming.inside)
        if folder is None:
            log.info("No folder %r to rename.", renaming.folder)
            return False
        try:
            self.cabinet.rename_folder(folder, renaming.to)
        except WorkError as error:
            log.info("A folder was not renamed: %s", error)
            return False
        return True

    def _file(self, kept: Kept, filing: Filing, at: datetime) -> bool:
        """File `kept` as `filing` says, if the limits allow it: whether it was
        moved (filed where it was already is no move)."""
        try:
            folder = self.cabinet.file(kept, filing.folder, filing.inside, at)
        except WorkError as error:
            log.info('"%s" was not filed: %s', kept.title, error)
            return False
        return folder.id != kept.folder


def _piece(kept: Kept, folders: dict[int, Folder]) -> TidyPiece:
    """`kept` as it is told of it as it tidies: its title and form, how many parts,
    its folder and the folder that is in, by name, and how it begins."""
    folder = folders.get(kept.folder) if kept.folder is not None else None
    outer = (
        folders.get(folder.inside)
        if folder is not None and folder.inside is not None
        else None
    )
    first = kept.parts[0]
    return TidyPiece(
        title=kept.title,
        form=kept.serial.form if kept.serial is not None else first.form,
        parts=len(kept.parts),
        folder=folder.name if folder is not None else None,
        inside=outer.name if outer is not None else None,
        start=excerpt(first.body, max_words=12),
    )


def _tidied(filed: int, made: list[str], renamed: int, taken_out: int) -> str | None:
    """What it did, tidying the cabinet, in a line for the feed and its memory; None
    if it did nothing."""
    done = []
    if filed:
        done.append(f"filed {_count(filed, 'a piece', 'pieces')} in its folders")
    if made:
        named = join(f'"{name}"' for name in made)
        done.append(
            f"made {'a new folder' if len(made) == 1 else 'new folders'} called {named}"
        )
    if renamed:
        done.append(f"renamed {_count(renamed, 'a folder', 'folders')}")
    if taken_out:
        done.append(f"took {_count(taken_out, 'a piece', 'pieces')} out to the archive")
    return f"tidied the writing cabinet: {join(done)}" if done else None


def _count(count: int, one: str, many: str) -> str:
    """`one` for a single thing ("a piece"), or how many of `many` ("3 pieces")."""
    return one if count == 1 else f"{count} {many}"
