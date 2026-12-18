"""Sitting on the gallery's bench with one of its own paintings or tunes."""

import logging
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life
from hearth.making.paintings import PICTURE_TYPE, picture_file
from hearth.making.tunes import TuneError, read_tune
from hearth.making.works import PAINTING, Work, Works
from hearth.state import OnTheBench, on_the_bench
from hearth.storage import transaction
from hearth.thinking.crafts.composing import read_back
from hearth.thinking.crafts.revisiting import (
    PAINTINGS,
    TUNES,
    ChoosingContext,
    OnShow,
    Revisiter,
    TakingInContext,
)
from hearth.thinking.providers.request import Picture
from hearth.town.clock import when_text
from hearth.town.moves import Reading

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BenchSitting:
    """One kind of work on the bench. `remembered` and `noted` are formats ({title},
    {impression}, and {when} if remembered); `nothing` is the feed's line for none."""

    on_show: OnShow
    craft: str
    remembered: str
    noted: str
    nothing: str


# The bench, by what its activities read: one of the paintings hanging in the
# gallery, or one of the tunes in its jukebox.
BENCH: dict[Reading, BenchSitting] = {
    "paintings": BenchSitting(
        PAINTINGS,
        craft="painting",
        remembered=(
            'looked at "{title}" from the bench, painted {when}: "{impression}"'
        ),
        noted='Looking again at "{title}": {impression}',
        nothing="sat on the bench, but none of the paintings caught its eye",
    ),
    "jukebox": BenchSitting(
        TUNES,
        craft="music",
        remembered='put "{title}" on the jukebox, made up {when}: "{impression}"',
        noted='Going over "{title}" again: {impression}',
        nothing="sat by the jukebox, but none of the tunes appealed",
    ),
}


class Bench:
    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        works: Works,
        revisiter: Revisiter,
        paintings_folder: Path | None = None,
    ) -> None:
        """`revisiter` chooses a work shown in `works` and takes it in."""
        self.life = life
        self.crafting = crafting
        self.works = works
        self.revisiter = revisiter
        self.paintings_folder = paintings_folder
        # What it chose from the bench as the activity began, kept with the state, so
        # a restart carries on with it and the Town page knows which tune plays.
        self.chosen = on_the_bench(life.conn, life.world.state.underway)

    def saved(self) -> OnTheBench | None:
        """Its choice for the activity under way, to save with the state, if any."""
        return self.chosen

    def sit_down(self, at: datetime, reads: Reading) -> None:
        """Sit down and choose a work shown there; the feed says if it chose none."""
        bench = BENCH[reads]
        self.chosen = None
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

    def take_in(self, at: datetime, place: str, reads: Reading) -> None:
        """Get up: what it noticed in the work is remembered and noted for its craft."""
        bench = BENCH[reads]
        chosen, self.chosen = self.chosen, None
        if chosen is None:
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
            brought_back = self.life.reread(at, place, text, work.made_at)
            self.crafting.keep_note(at, bench.craft, note)
        log.info(
            'Took in "%s" from the bench; %d memories from that day came back.',
            work.title,
            brought_back,
        )

    def _taking_in(
        self, at: datetime, on_show: OnShow, work: Work
    ) -> TakingInContext | None:
        """What it has to go on taking in `work`; None, logged, if its picture is gone
        or the tune cannot be read."""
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
            path = picture_file(self.paintings_folder, work.id)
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
        return replace(context, read_back=read_back(tune), how_it_goes=tune.describe())
