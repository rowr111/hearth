"""Writing at the desk: the diary, and writing of its own, a piece or a serial begun
or gone on with (see making.works and thinking.pieces); and the diary's older
entries, reread."""

import logging
from datetime import date, datetime

from hearth.loop.crafts import Crafting
from hearth.loop.life import REREAD_MEMORY_STRENGTH, Life, noticed_in
from hearth.loop.night import EARLIER_NIGHTS
from hearth.making.works import MOST_OPEN, WRITING, Work, WorkError, Works
from hearth.remembering.diary import Diary
from hearth.remembering.knowledge import Moment
from hearth.storage import transaction
from hearth.thinking.pieces import OpenSerial, PieceContext, PieceText
from hearth.thinking.writer import DiaryContext, Writer
from hearth.town.clock import reflection_day, when_text
from hearth.words import excerpt

# Writing a diary entry: how many earlier entries to show so the resident keeps its
# own voice.
VOICE_ENTRIES = 3

# How strong the memory of writing something of its own starts; and how many of
# its latest works the titles of which it is shown at the desk, besides the last.
WORK_MEMORY_STRENGTH = 0.6
TITLES_SHOWN = 8

log = logging.getLogger(__name__)


class Desk:
    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        writer: Writer | None = None,
        diary: Diary | None = None,
        works: Works | None = None,
    ) -> None:
        """`writer` writes at the desk, into the `diary`, and what it makes of its
        own into `works`; without `works`, it is not offered the desk to write at.
        `diary` holds the entries it rereads too. `crafting` has its notes on its
        crafts, and what it worked out about them."""
        self.life = life
        self.crafting = crafting
        self.writer = writer
        self.diary = diary
        self.works = works
        # What it made at the desk just now, if anything, for the note on the go at
        # writing that follows (see the crafts' practice_go).
        self.made: Work | None = None
        # Whether the diary has an entry from an earlier day (once true, always).
        self._older_diary = False

    def older_diary(self, today: date) -> bool:
        """Whether the diary has an entry from a day before `today`, to reread."""
        # Once there is an entry from an earlier day there always is, so the diary's
        # folder need not be looked through again.
        if not self._older_diary and self.diary is not None:
            self._older_diary = self.diary.has_entries_before(today)
        return self._older_diary

    def reread_diary(self, at: datetime, place: str) -> None:
        """Reread an older entry: note what it said, and bring back that day."""
        if self.diary is None:
            return
        interests = self.life.interests
        into = (
            [i.name for i in interests.active(reflection_day(at))] if interests else []
        )
        entry = self.diary.pick_to_reread(reflection_day(at), self.life.rng, into)
        if entry is None:
            self.life.memory.add_feed(at, "noticed", "found nothing older in the diary")
            return
        text = (
            f"reread the diary entry written {when_text(entry.at, at)}: "
            f'"{excerpt(entry.text)}"'
        )
        with transaction(self.life.conn):
            self.life.memory.note(at, "noticed", text, place, REREAD_MEMORY_STRENGTH)
            brought_back = self.life.memory.strengthen_day(reflection_day(entry.at), at)
        log.info(
            "Reread an old entry; %d memories from that day came back.", brought_back
        )

    def room_to_write(self, now: datetime) -> bool:
        """Whether it may write something of its own now (see making.works)."""
        return self.works is not None and self.works.room_today(now)

    def write_diary(self, at: datetime, place: str, writing: str) -> None:
        """Write today's diary entry, from what happened today and how it feels.

        `writing` is how the writing activity itself reads ("writing in the diary").
        """
        if self.writer is None or self.diary is None:
            return
        memory, nights = self.life.memory, self.life.nights
        today = self.life.feed_today(at)
        noticed = "\n".join(noticed_in(today))
        context = DiaryContext(
            now=at,
            today=today,
            feelings=self.life.needs.describe(),
            # What it noticed today brings back earlier days that shared it. What it
            # did is left out: doing the same things again would only bring back
            # the first time it did each one.
            recollections=memory.recall(place, at, cue=noticed),
            earlier_entries=self.diary.recent(VOICE_ENTRIES),
            writing=writing,
            earlier_nights=nights.recent(EARLIER_NIGHTS) if nights else (),
            threads=self.life.described_threads(),
            interests=self.life.described_interests(at),
            practice_notes=self.crafting.notes_today(at),
            know_how=self.crafting.know_how_today(at),
            # What it noticed today, and where it is, bring up what it knows too.
            known=self.life.knowledge.known(Moment(text=noticed, place=place), at),
            year_ago=self.life.year_ago(reflection_day(at)),
        )
        text = self.writer.write_diary(context)
        if text is None:
            memory.add_feed(at, "did", "sat with the diary but found no words")
            return
        self.diary.write(at, text)
        log.info("Wrote a diary entry of %d words.", len(text.split()))

    def write_piece(self, at: datetime, place: str, writing: str) -> None:
        """Write something of its own at the desk: a piece, or a serial begun or
        gone on with (see making.works and thinking.pieces), from its day and its
        own earlier writing; what it wrote, and what it makes of having written it,
        go in together. Serials untouched too long are let go first. `writing` is
        how the sitting reads ("writing at the desk")."""
        self.made = None
        if self.writer is None or self.works is None:
            return
        memory = self.life.memory
        for serial in self.works.let_go(at):
            memory.add_feed(
                at, "did", f'let "{serial.title}" go, after leaving it so long'
            )
        today = self.life.feed_today(at)
        open_serials = self.works.open_serials()
        latest = self.works.latest(TITLES_SHOWN + 1)
        context = PieceContext(
            now=at,
            today=today,
            feelings=self.life.needs.describe(),
            doing=writing,
            interests=self.life.described_interests(at),
            threads=self.life.described_threads(),
            # What it noticed today, and where it is, bring up what it knows;
            # anyone may read what it writes, so nothing tied to a person.
            known=self.life.known_in_public(today, place, at),
            practice_notes=self.crafting.earlier_notes("writing"),
            serials=[
                OpenSerial(serial, next(iter(self.works.parts(serial.id)[-1:]), None))
                for serial in open_serials
            ],
            may_begin=len(open_serials) < MOST_OPEN,
            last=latest[0] if latest else None,
            older=self.works.one_older(self.life.rng, skip=1),
            titles=[work.title for work in latest[1:]],
        )
        # The go counts toward the day's, whatever comes of it, as it costs.
        self.works.went(WRITING, at)
        written = self.writer.write_piece(context)
        with transaction(self.life.conn):
            made = None
            if written is not None:
                try:
                    made = self._keep_piece(written, at, place)
                except WorkError as error:
                    log.info("Nothing kept from the desk: %s", error)
            if made is None:
                memory.add_feed(
                    at, "did", "sat at the desk but found no words of its own"
                )
                return
            work, text = made
            memory.note(at, "did", text, place, WORK_MEMORY_STRENGTH)
        self.made = work
        log.info("Wrote %s of %d words.", work.form, len(work.body.split()))

    def _keep_piece(
        self, written: PieceText, at: datetime, place: str
    ) -> tuple[Work, str]:
        """Keep what it wrote at the desk, putting down first the serial it said it
        would, and about the interest it named, if it holds it (see life's
        interest_named): the work, and how having written it reads in its feed. Raises
        WorkError if it cannot be kept (see making.works)."""
        works = self.works
        assert works is not None
        interest = self.life.interest_named(at, written.about)
        if written.put_down is not None:
            put_down = works.put_down(written.put_down, at)
            if put_down is not None:
                self.life.memory.add_feed(
                    at, "did", f'put "{put_down.title}" down, not to go on with it'
                )
        if written.new_serial is not None:
            work = works.start_serial(
                written.new_serial,
                written.form,
                written.so_far,
                written.title,
                written.text,
                at,
                place,
                interest=interest,
            )
            return work, (
                f'began {written.form}, "{written.new_serial}", with its first '
                f'part, "{work.title}"'
            )
        if written.serial is not None:
            work = works.next_part(
                written.serial,
                written.title,
                written.text,
                written.so_far,
                at,
                place,
                finished=written.finished,
                interest=interest,
            )
            serial = works.serial(written.serial)
            assert serial is not None
            if serial.ended is not None:
                return work, (
                    f'finished "{serial.title}" with its last part, "{work.title}"'
                )
            return work, f'wrote part {work.part} of "{serial.title}", "{work.title}"'
        work = works.piece(
            written.form, written.title, written.text, at, place, interest=interest
        )
        return work, f'wrote {work.form}, "{work.title}"'

    def made_lines(self) -> list[str]:
        """What it wrote at the desk just now, if anything, as the note on the go is
        told it."""
        work = self.made
        if work is None:
            return []
        return [f'What you just wrote, {work.form} called "{work.title}":', work.body]
