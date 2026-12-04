"""What the resident does with its own work at the gallery: looks it over, rereading
something of its own, and tidies the cabinet its writing is kept in (see
making.works and thinking.tidying); and sits on the long velvet bench with one of
its paintings hanging there, or one of the tunes in its jukebox, chosen as it sits
down and taken in as it gets up (see BENCH and thinking.revisiting): a memory,
bringing back the day it was made, and a note on its craft, which its next go at
the easel or the keyboard sees."""

import logging
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from hearth.loop.crafts import Crafting
from hearth.loop.life import REREAD_MEMORY_STRENGTH, Life
from hearth.making.paintings import PICTURE_SUFFIX, PICTURE_TYPE
from hearth.making.tunes import TuneError, describe, read_tune
from hearth.making.works import (
    IN_CABINET,
    PAINTING,
    Folder,
    Kept,
    Work,
    WorkError,
    Works,
)
from hearth.state import OnTheBench, on_the_bench
from hearth.storage import transaction
from hearth.thinking.composing import read_back
from hearth.thinking.providers.request import Picture
from hearth.thinking.revisiting import (
    PAINTINGS,
    TUNES,
    ChoosingContext,
    OnShow,
    Revisiter,
    ScriptedRevisiter,
    TakingInContext,
)
from hearth.thinking.tidying import (
    Filing,
    Renaming,
    ScriptedTidier,
    Tidier,
    TidyContext,
    TidyPiece,
)
from hearth.town.clock import reflection_day, when_text
from hearth.town.moves import Activity
from hearth.words import excerpt, join

# How strong the memory of tidying the gallery's cabinet starts.
TIDY_MEMORY_STRENGTH = 0.4

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Bench:
    """Sitting on the gallery's bench with one kind of its work: `on_show`, how
    that kind is told of (see thinking.revisiting); `craft`, the craft its note on
    what it noticed is on; `remembered`, how taking one in reads in its feed and
    memory, with {title}, {when} and {impression}; `noted`, its note, with {title}
    and {impression}; and `nothing`, what the feed says when it chose none."""

    on_show: OnShow
    craft: str
    remembered: str
    noted: str
    nothing: str


# The bench, by what its activities read (see places.toml): one of the paintings
# hanging in the gallery, or one of the tunes in its jukebox.
BENCH = {
    "paintings": Bench(
        PAINTINGS,
        craft="painting",
        remembered=(
            'looked at "{title}" from the bench, painted {when}: "{impression}"'
        ),
        noted='Looking again at "{title}": {impression}',
        nothing="sat on the bench, but none of the paintings caught its eye",
    ),
    "jukebox": Bench(
        TUNES,
        craft="music",
        remembered='put "{title}" on the jukebox, made up {when}: "{impression}"',
        noted='Going over "{title}" again: {impression}',
        nothing="sat by the jukebox, but none of the tunes appealed",
    ),
}


class Gallery:
    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        works: Works | None = None,
        tidier: Tidier | None = None,
        revisiter: Revisiter | None = None,
        paintings_folder: Path | None = None,
    ) -> None:
        """`works` holds what it made. `tidier` tidies the gallery's cabinet as it
        looks over its work; without one, it tidies nothing, and the oldest go to
        the archive past the cabinet's room. `revisiter` chooses what to take in
        from the bench, and takes it in, by simple rules if not given; a painting
        is shown as its picture, kept in `paintings_folder`. `crafting` keeps its
        notes on its crafts."""
        self.life = life
        self.crafting = crafting
        self.works = works
        self.tidier = tidier if tidier is not None else ScriptedTidier()
        self.revisiter = revisiter if revisiter is not None else ScriptedRevisiter()
        self.paintings_folder = paintings_folder
        # What it chose to take in from the bench, as the activity under way
        # began, if it is on the bench: kept with the state, so a restart carries
        # on with it, and the Town page knows which tune plays.
        self.chosen = on_the_bench(life.conn, life.world.state.underway)

    def has_works(self) -> bool:
        """Whether it has made anything to reread."""
        return self.works is not None and bool(self.works.latest(1))

    def shows(self, kind: str) -> bool:
        """Whether any of its works of `kind` are shown at the gallery (see
        making.works' SLOTS), to take in from the bench."""
        return self.works is not None and bool(self.works.shown(kind))

    def saved(self) -> OnTheBench | None:
        """What it chose to take in from the bench, to save with the state, if it
        chose for the activity under way."""
        return self.chosen

    def sit_down(self, at: datetime, activity: Activity) -> None:
        """Sit down on the gallery's bench, for one of its activities (see BENCH):
        choose which of its works shown there to take in (see thinking.revisiting),
        kept until it gets up. If it chooses none, the feed says so, and nothing
        comes of the sitting."""
        bench = BENCH.get(activity.reads or "")
        if bench is None:
            return
        self.chosen = None
        if self.works is None:
            return
        shown = self.works.shown(bench.on_show.kind)
        context = ChoosingContext(
            now=at,
            feelings=self.life.needs.describe(),
            interests=self.life.described_interests(at),
            on_show=bench.on_show,
            works=[shown[slot] for slot in sorted(shown)],
        )
        work = self.revisiter.choose(context)
        if work is None:
            self.life.memory.add_feed(at, "did", bench.nothing)
            return
        self.chosen = OnTheBench(work.id, at)
        log.info('Sat down on the bench with "%s".', work.title)

    def take_in(self, at: datetime, place: str, activity: Activity) -> None:
        """Get up from the gallery's bench, for one of its activities (see BENCH),
        having taken in the work it chose as it sat down (see thinking.revisiting):
        what it noticed in it now is remembered, bringing back the day it was
        made, as rereading does, and kept as a note on its craft, which its next go
        at it sees (see crafts' keep_note); they go in together. If nothing came
        of it, the feed says so."""
        bench = BENCH.get(activity.reads or "")
        chosen, self.chosen = self.chosen, None
        if bench is None or chosen is None or self.works is None:
            return
        work = next(
            (
                shown
                for shown in self.works.shown(bench.on_show.kind).values()
                if shown.id == chosen.work
            ),
            None,
        )
        if work is None:
            log.info("What it sat down with is no longer shown.")
            return
        context = self._taking_in(at, bench.on_show, work)
        impression = self.revisiter.take_in(context) if context is not None else None
        if impression is None:
            self.life.memory.add_feed(
                at, "did", f'sat with "{work.title}", but its mind wandered'
            )
            return
        text = bench.remembered.format(
            title=work.title,
            when=when_text(work.made_at, at),
            impression=impression,
        )
        note = bench.noted.format(title=work.title, impression=impression)
        with transaction(self.life.conn):
            self.life.memory.note(at, "noticed", text, place, REREAD_MEMORY_STRENGTH)
            brought_back = self.life.memory.strengthen_day(
                reflection_day(work.made_at), at
            )
            self.crafting.keep_note(at, bench.craft, note)
        log.info(
            'Took in "%s" from the bench; %d memories from that day came back.',
            work.title,
            brought_back,
        )

    def _taking_in(
        self, at: datetime, on_show: OnShow, work: Work
    ) -> TakingInContext | None:
        """What it has to go on, taking in `work` from the bench: a painting with
        its picture, a tune read back, with how it goes; or None, logged, for a
        painting whose picture is not there, or a tune that cannot be read."""
        context = TakingInContext(
            now=at,
            feelings=self.life.needs.describe(),
            interests=self.life.described_interests(at),
            on_show=on_show,
            work=work,
        )
        if work.kind == PAINTING:
            if self.paintings_folder is None:
                return None
            path = self.paintings_folder / f"{work.id}{PICTURE_SUFFIX}"
            try:
                picture = Picture(path.read_bytes(), PICTURE_TYPE)
            except OSError as error:
                log.info("The picture of a painting could not be read: %s", error)
                return None
            return replace(context, picture=picture)
        try:
            tune, _ = read_tune(work.body)
        except TuneError as error:
            log.info("A tune in the jukebox could not be read: %s", error)
            return None
        return replace(context, read_back=read_back(tune), how_it_goes=describe(tune))

    def look_over_work(self, at: datetime, place: str) -> None:
        """Look over its work at the gallery: reread something of its own (see
        reread_work), then tidy the cabinet (see tidy_cabinet)."""
        self.reread_work(at, place)
        self.tidy_cabinet(at, place)

    def tidy_cabinet(self, at: datetime, place: str) -> None:
        """Tidy the gallery's cabinet, if there is something to tidy: pieces not
        filed yet, or more than it has room for (IN_CABINET). The tidier's moves
        are made as far as the limits allow (see making.works), renaming first, so
        a piece may be filed under a folder's new name; then, if the cabinet is
        still over, the oldest are taken out, and every folder left empty is let
        go. What it did goes in the feed, and is remembered, in a line."""
        if self.works is None:
            return
        works = self.works
        cabinet = works.in_cabinet()
        if len(cabinet) <= IN_CABINET and all(k.folder is not None for k in cabinet):
            return
        before = works.folders()
        names = {folder.id: folder for folder in before}
        context = TidyContext(
            now=at,
            folders=tuple(
                (f.name, names[f.inside].name if f.inside is not None else None)
                for f in before
            ),
            pieces=tuple(_piece(kept, names) for kept in cabinet),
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
                    filed += self._file(cabinet[filing.piece - 1], filing, at)
                for number in tidy.taken_out:
                    works.take_out(cabinet[number - 1])
                    taken_out.append(cabinet[number - 1])
            oldest = works.archive_oldest(IN_CABINET)
            works.drop_empty_folders()
            made = [f.name for f in works.folders() if f.id not in names]
            text = _tidied(filed, made, renamed, len(taken_out) + len(oldest))
            if text is not None:
                self.life.memory.note(at, "did", text, place, TIDY_MEMORY_STRENGTH)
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
        assert self.works is not None
        folder = self.works.folder_named(renaming.folder, renaming.inside)
        if folder is None:
            log.info("No folder %r to rename.", renaming.folder)
            return False
        try:
            self.works.rename_folder(folder, renaming.to)
        except WorkError as error:
            log.info("A folder was not renamed: %s", error)
            return False
        return True

    def _file(self, kept: Kept, filing: Filing, at: datetime) -> bool:
        """File `kept` as `filing` says, if the limits allow it: whether it was
        moved (filed where it was already is no move)."""
        assert self.works is not None
        try:
            folder = self.works.file(kept, filing.folder, filing.inside, at)
        except WorkError as error:
            log.info('"%s" was not filed: %s', kept.title, error)
            return False
        return folder.id != kept.folder

    def reread_work(self, at: datetime, place: str) -> None:
        """Reread something of its own, at random, as the gallery's cabinet keeps
        it: note what it was and what it said, and bring back the day it was
        written."""
        if self.works is None:
            return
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
        with transaction(self.life.conn):
            self.life.memory.note(at, "noticed", text, place, REREAD_MEMORY_STRENGTH)
            brought_back = self.life.memory.strengthen_day(
                reflection_day(work.made_at), at
            )
        log.info(
            "Reread a piece of its own; %d memories from that day came back.",
            brought_back,
        )


def _piece(kept: Kept, folders: dict[int, Folder]) -> TidyPiece:
    """`kept` as the resident is told of it as it tidies: by its title and form, how
    many parts it has, where it is filed, by its folders' names, and how it
    begins."""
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
