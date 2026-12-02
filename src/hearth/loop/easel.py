"""Painting at the workshop's easel (see making.paintings and thinking.painting): what
it paints, looks at and mends, kept with its picture once it passes its check, and
hung in the gallery if it chooses."""

import logging
from datetime import datetime
from pathlib import Path

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life
from hearth.making.paintings import (
    PICTURE_SUFFIX,
    SUBJECTS_COMPARED,
    PaintingError,
    painted,
    read_painting,
    resting,
    revised,
    subject_words,
)
from hearth.making.works import FRAMES, PAINTING, Work, WorkError, Works
from hearth.remembering.knowledge import Moment
from hearth.storage import transaction
from hearth.thinking.painting import LookContext, Painter, PaintingContext
from hearth.thinking.screening import PictureScreener
from hearth.town.clock import real_time

# How strong the memory of painting something of its own starts; and how many of
# its paintings before the last it is shown at the easel, by title and subject.
PAINTING_MEMORY_STRENGTH = 0.6
PAINTINGS_SHOWN = 8

log = logging.getLogger(__name__)


class Easel:
    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        works: Works | None = None,
        painter: Painter | None = None,
        picture_screener: PictureScreener | None = None,
        paintings_folder: Path | None = None,
    ) -> None:
        """`painter` paints at the workshop's easel, `picture_screener` checks each
        painting before it is kept, and `paintings_folder` is where their pictures
        are kept, with the paintings themselves in `works`; without all four, it is
        not offered the easel. `crafting` has its notes on its crafts."""
        self.life = life
        self.crafting = crafting
        self.works = works
        self.painter = painter
        self.picture_screener = picture_screener
        self.paintings_folder = paintings_folder
        # What it painted just now, if anything, for the note on the go at painting
        # that follows (see the crafts' practice_go).
        self.made: Work | None = None
        # What it made of what it painted just now, looking at it, if anything, for
        # the note on the go at painting that follows.
        self.looked: str | None = None

    def room_to_paint(self, now: datetime) -> bool:
        """Whether it may paint now (see making.paintings)."""
        clock = self.life.clock
        return (
            self.works is not None
            and self.painter is not None
            and self.picture_screener is not None
            and self.paintings_folder is not None
            and self.works.room_to_paint(now, lambda moment: real_time(clock, moment))
            and self.painter.can_paint()
        )

    def paint(self, at: datetime, place: str, doing: str) -> None:
        """Paint something of its own at the easel (see making.paintings and
        thinking.painting), from its day and its own earlier paintings, then step
        back to look at it, and mend it if it likes. It is kept, with its picture,
        only if its subject is not resting (see making.paintings' resting) and the
        picture passes its check (see screening); what it painted goes in its
        memory as it is kept, and up on the gallery's wall if it chose so, looking
        at it (see _hang). `doing` is how the sitting reads ("painting at the
        easel")."""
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
        today = self.life.feed_today(at)
        noticed = "\n".join(entry.text for entry in today if entry.kind == "noticed")
        recent = works.paintings(max(SUBJECTS_COMPARED, PAINTINGS_SHOWN + 1))
        resting_now = resting(work.subject or "" for work in recent[:SUBJECTS_COMPARED])
        context = PaintingContext(
            now=at,
            feelings=self.life.needs.describe(),
            doing=doing,
            today=today,
            # What it noticed today, and where it is, bring up what it knows;
            # anyone may see what it paints, so nothing tied to a person.
            known=self.life.knowledge.known(
                Moment(text=noticed, place=place, public=True), at
            ),
            interests=self.life.described_interests(at),
            threads=self.life.described_threads(),
            practice_notes=self.crafting.earlier_notes("painting"),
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
            LookContext(made, painting, unread, picture, works.hanging())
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
                    made.form, title, made.subject, painting.text(), at, place
                )
                self._keep_picture(work.id, picture)
                memory.note(
                    at,
                    "did",
                    f'painted {work.form}, "{work.title}", of {work.subject}',
                    place,
                    PAINTING_MEMORY_STRENGTH,
                )
                if looked is not None and looked.hang:
                    self._hang(work, looked.take_down, at)
        except (WorkError, OSError) as error:
            log.info("Nothing kept from the easel: %s", error)
            self.looked = None
            memory.add_feed(
                at, "did", "painted at the easel, but did not keep what it painted"
            )
            return
        self.made = work
        log.info("Painted %s of %d shapes.", work.form, len(painting.shapes))

    def _hang(self, work: Work, take_down: int | None, at: datetime) -> None:
        """Hang the painting `work` in the gallery, as it chose: in the first frame
        free, left to right, or, every frame full, in place of the one it named in
        `take_down`, whose painting goes to art storage. Named no frame there is,
        with none free, it stays in art storage. The feed says what went up, and
        what came down."""
        works = self.works
        assert works is not None
        hanging = works.hanging()
        free = next((f for f in range(1, FRAMES + 1) if f not in hanging), None)
        frame = free if free is not None else take_down
        if frame not in range(1, FRAMES + 1):
            log.info('"%s" was kept in art storage: no frame was free.', work.title)
            return
        down = works.hang(work.id, frame)
        if down is None:
            self.life.memory.add_feed(at, "did", f'hung "{work.title}" in the gallery')
        else:
            self.life.memory.add_feed(
                at,
                "did",
                f'took "{down.title}" down to art storage, and hung '
                f'"{work.title}" in its place',
            )

    def _keep_picture(self, number: int, picture: bytes) -> None:
        """Keep a painting's picture as <number>.webp (see making.paintings'
        PICTURE_SUFFIX) in the paintings folder, written whole beside it first, so
        none is ever half written."""
        folder = self.paintings_folder
        assert folder is not None
        folder.mkdir(parents=True, exist_ok=True)
        beside = folder / f"{number}{PICTURE_SUFFIX}.part"
        beside.write_bytes(picture)
        beside.replace(folder / f"{number}{PICTURE_SUFFIX}")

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
