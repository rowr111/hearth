"""Painting at the workshop's easel (see making.paintings and thinking.painting): kept
with its picture once it passes its check, and hung in the gallery if it chooses."""

import logging
from datetime import datetime
from pathlib import Path

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life, PutUpWords
from hearth.loop.making import Maker
from hearth.making.paintings import (
    SUBJECTS_COMPARED,
    PaintingError,
    painted,
    picture_file,
    read_painting,
    resting,
    revised,
    subject_words,
)
from hearth.making.works import PAINTING, Occasion, WorkError, Works
from hearth.storage import transaction
from hearth.thinking.painting import LookContext, Painter, PaintingContext
from hearth.thinking.screening import PictureScreener

# How strongly painting is remembered; paintings shown at the easel besides the last.
PAINTING_MEMORY_STRENGTH = 0.6
PAINTINGS_SHOWN = 8
# How the feed says a painting was hung in the gallery (see Life.put_up).
HUNG = PutUpWords(
    up='hung "{title}" in the gallery',
    swapped='took "{down}" down to art storage, and hung "{title}" in its place',
)

log = logging.getLogger(__name__)


class Easel(Maker):
    craft = PAINTING

    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        works: Works | None = None,
        painter: Painter | None = None,
        picture_screener: PictureScreener | None = None,
        paintings_folder: Path | None = None,
    ) -> None:
        """`painter` paints, kept in `works` once `picture_screener` passes the picture,
        which goes in `paintings_folder`; without all four, the easel is not offered."""
        super().__init__(life, crafting, works)
        self.painter = painter
        self.picture_screener = picture_screener
        self.paintings_folder = paintings_folder
        # What it made of its painting just now, for the note on the go that follows.
        self.looked: str | None = None

    def can_paint(self) -> bool:
        """Whether it has it in it to paint now: all four parts there, and the allowance
        allowing it; whether it may paint more today is its works' to say."""
        return (
            self.painter is not None
            and self.picture_screener is not None
            and self.paintings_folder is not None
            and self.painter.can_paint()
        )

    def make(self, at: datetime, place: str, doing: str) -> None:
        """Paint something of its own from its day and earlier paintings, then step back
        to look and mend it if it likes. It is kept, with its picture, unless its
        subject is resting or the picture fails its check; it goes in its memory, and on
        the gallery's wall if it chose so. `doing` is how the sitting reads."""
        self.made = None
        self.looked = None
        works, painter = self.works, self.painter
        if (
            works is None
            or painter is None
            or self.picture_screener is None
            or self.paintings_folder is None
        ):
            return
        memory = self.life.memory
        recent = works.paintings(max(SUBJECTS_COMPARED, PAINTINGS_SHOWN + 1))
        resting_now = resting(work.subject or "" for work in recent[:SUBJECTS_COMPARED])
        context = PaintingContext(
            self._at_work(at, place, doing),
            last=recent[0] if recent else None,
            earlier=recent[1 : PAINTINGS_SHOWN + 1],
            resting=resting_now,
        )
        # The go counts toward the day's, whatever comes of it, as it costs.
        works.went(PAINTING, at)
        made = painter.paint(context)
        if made is None:
            memory.add_feed(at, "did", "stood at the easel but nothing came")
            return
        if subject_words(made.subject) & resting_now:
            log.info("Nothing kept from the easel: %s is resting.", made.subject)
            memory.add_feed(
                at, "did", "stood at the easel but only the same old things came"
            )
            return
        try:
            painting, unread = read_painting(made.text)
        except PaintingError as error:
            log.info("Nothing kept from the easel: %s", error)
            memory.add_feed(at, "did", "stood at the easel but nothing came")
            return
        if unread:
            log.info("%d lines of a painting could not be painted.", len(unread))
        picture = painted(painting)
        title = made.title
        looked = painter.look(
            LookContext(made, painting, unread, picture, works.shown(PAINTING))
        )
        if looked is not None:
            self.looked = looked.impression or None
            title = looked.title or title
            if looked.changes or looked.add.strip():
                try:
                    painting, unread = revised(painting, looked.changes, looked.add)
                    picture = painted(painting)
                    if unread:
                        log.info(
                            "%d lines it changed or added could not be painted.",
                            len(unread),
                        )
                except PaintingError as error:
                    log.info("Its painting was left as it was: %s", error)
        verdict = self.picture_screener.screen_picture(picture, title)
        if verdict is None or not verdict.passes:
            log.info(
                "A painting was not kept: %s.",
                verdict.why if verdict is not None else "it could not be checked",
            )
            self.looked = None
            memory.add_feed(
                at, "did", "painted at the easel, but did not keep what it painted"
            )
            return
        try:
            with transaction(self.life.conn):
                work = works.painting(
                    made.form,
                    title,
                    made.subject,
                    painting.text(),
                    Occasion(at, place, self.life.interest_named(at, made.about)),
                )
                self._keep_picture(work.id, picture)
                memory.note(
                    at,
                    "did",
                    place,
                    f'painted {work.form}, "{work.title}", of {work.subject}',
                    PAINTING_MEMORY_STRENGTH,
                )
                if looked is not None and looked.hang:
                    self.life.put_up(works, work, looked.take_down, at, HUNG)
        except (WorkError, OSError) as error:
            log.info("Nothing kept from the easel: %s", error)
            self.looked = None
            memory.add_feed(
                at, "did", "painted at the easel, but did not keep what it painted"
            )
            return
        self.made = work
        log.info("Painted %s of %d shapes.", work.form, len(painting.shapes))

    def _keep_picture(self, number: int, picture: bytes) -> None:
        """Keep a painting's picture as <number>.webp (see making.paintings'
        PICTURE_SUFFIX) in the paintings folder, written whole beside it first, so
        none is ever half written."""
        folder = self.paintings_folder
        assert folder is not None
        folder.mkdir(parents=True, exist_ok=True)
        kept = picture_file(folder, number)
        beside = kept.with_name(f"{kept.name}.part")
        beside.write_bytes(picture)
        beside.replace(kept)

    def made_lines(self) -> list[str]:
        """What it painted just now, if anything, as the note on the go is told it:
        by its title and subject, and what it made of it, looking at it, as the
        note's model cannot see it."""
        work = self.made
        if work is None:
            return []
        called = f'{work.form} of {work.subject} called "{work.title}"'
        lines = [f"What you just painted, {called}."]
        if self.looked:
            lines.append(f"What you made of it, looking at it: {self.looked}")
        return lines
