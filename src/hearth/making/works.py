"""What the resident makes, kept as works: its writing, written at the desk in the
den (see loop.desk), its paintings, painted at the workshop's easel (see loop.easel
and making.paintings), and its tunes, made up at the workshop's keyboard (see
making.tunes). A piece stands on its own, or is one part of a serial, written a
part at a time, which keeps the summary of it so far, so the next part can go on
from that and the last part alone, never every part before it. A painting is kept
as its text (see making.paintings), with what it is of, its subject, in a few
words; its picture is kept beside the database, as a WebP named by its number (see
config's DataPaths.paintings). A painting hangs in one of the gallery's FRAMES
frames, one to a frame, as the resident chooses (see loop.easel), or is kept in art
storage. A painting's title or subject that runs long is cut at a word to fit, not
refused, so a painting is never lost for its name. A tune is kept as its text (see
making.tunes), its form and title cut to fit as a painting's are. A tune may be
reworked, kept as a new version linked to the one before, which stays as it was;
its tunes are listed by each one's latest version (see LATEST). A tune is in one of
the jukebox's IN_JUKEBOX places, one to a place, as the resident chooses (see
loop.keyboard), or is kept in the record crate; a reworking of a tune in the jukebox
takes its place there. A frame and a place in the jukebox are each a slot (see
SLOTS), put up and taken down the same way (see put_up). What is said here of its
writing, and every query of writing, is of writing alone.

A work may be about one of the resident's interests, as it says as it makes it.
Once it has gone out into the world (written, as everything written goes into the
cabinet; or hung in a frame, or put in the jukebox), it counts toward mastering
that interest (see gone_out_about, and resident.interests).

Every go at the desk, the easel or the keyboard is kept as it begins (see went),
kept or not, as each costs: the limits a day count goes, not what was kept.

Some limits are kept here, in code, whatever the writer says: at most
MOST_A_TOWN_DAY goes at the desk, the easel and the keyboard each in a town day
(see room_today, room_to_paint and room_to_play), and at the easel and the keyboard
no more than their own most in a real day either, as they cost the most; each piece
asked to be up to MOST_WORDS words and kept up to WORDS_KEPT, so one that runs a
little long is not thrown away; at most MOST_OPEN serials open at once, and
MOST_PARTS parts to one, the last of which ends it; a title the same as one of the
last TITLES_COMPARED (see same_title) is not taken, for a piece or a serial, since a
part's own title may well be "Part one" again, nor for a painting or a tune the
title of one of the last TITLES_COMPARED of its kind (a tune reworked may keep its
own). A serial not written for LET_GO_AFTER is let go, its parts still kept.

Everything it writes is kept in the cabinet at the gallery (see making.cabinet).
"""

import random
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from hearth import storage
from hearth.making.paintings import MOST_A_DAY as MOST_PAINTED_A_DAY
from hearth.making.paintings import MOST_SUBJECT_CHARS
from hearth.making.tunes import IN_JUKEBOX, MOST_REWORKINGS
from hearth.making.tunes import MOST_A_DAY as MOST_PLAYED_A_DAY
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none
from hearth.town.clock import reflection_span, to_local, today_span
from hearth.words import cut, fold, one_line

# The kinds of work, and the ways a serial ends.
type Kind = Literal["writing", "painting", "music"]
WRITING: Kind = "writing"
PAINTING: Kind = "painting"
MUSIC: Kind = "music"
type Ending = Literal["finished", "put down", "let go"]
FINISHED: Ending = "finished"
PUT_DOWN: Ending = "put down"
LET_GO: Ending = "let go"

# The most goes at each of the desk, the easel and the keyboard in a town day, so
# what it makes comes a little at a time through the real day.
MOST_A_TOWN_DAY = 1
# How many frames hang on the gallery's walls, each a painting at most.
FRAMES = 6
# How many slots each kind shown at the gallery has: a painting's frames, a tune's
# places in the jukebox.
SLOTS = {PAINTING: FRAMES, MUSIC: IN_JUKEBOX}
MOST_WORDS = 600
WORDS_KEPT = 750
MOST_TITLE_CHARS = 80
MOST_FORM_CHARS = 40
MOST_SUMMARY_CHARS = 1200
MOST_OPEN = 2
MOST_PARTS = 12
LET_GO_AFTER = timedelta(days=14)
TITLES_COMPARED = 20


class WorkError(ValueError):
    """A piece that cannot be kept: why, in a sentence."""


@dataclass(frozen=True, slots=True)
class Work:
    """Something the resident made: its kind, its form in its own words ("a
    poem"), its title and text, when and where it made it (town time), for a part
    of a serial, which serial and which part, and for a painting, its subject (its
    text is the painting's, see making.paintings). A painting or a tune shown at the
    gallery has its slot (see SLOTS): a painting the frame it hangs in (1 to FRAMES,
    left to right; None, in art storage), a tune its place in the jukebox (1 to
    IN_JUKEBOX; None, in the record crate). A tune's text is the tune's (see
    making.tunes); a tune reworked from one of its own has the number of the version
    it reworks (`before`), and how many times the tune has been reworked with it
    (`reworked`, 0 for a tune made up new). Writing in the cabinet may be filed in
    one of its folders (`folder`; None, loose), or taken out to the archive
    (`archived`)."""

    id: int
    kind: Kind
    form: str
    title: str
    body: str
    made_at: datetime
    place: str
    serial: int | None = None
    part: int | None = None
    subject: str | None = None
    slot: int | None = None
    before: int | None = None
    reworked: int = 0
    folder: int | None = None
    archived: bool = False


@dataclass(frozen=True, slots=True)
class Serial:
    """A serial: its title and form, the summary of it so far, when it began and
    was last written, how many parts it has, and, once it ended, when and how (one
    of FINISHED, PUT_DOWN, LET_GO)."""

    id: int
    title: str
    form: str
    summary: str
    started_at: datetime
    written_at: datetime
    parts: int
    ended_at: datetime | None = None
    ended: Ending | None = None


class Works:
    """The resident's works and serials, and its goes at making them (the works,
    serials and making_goes tables)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def piece(
        self,
        form: str,
        title: str,
        body: str,
        at: datetime,
        place: str,
        interest: int | None = None,
    ) -> Work:
        """Keep a piece written on its own at `at`, in `place`, about `interest` (an
        interest's id), if about one of them. Raises WorkError for one that cannot
        be kept (see the module)."""
        form, title, body = self._checked(form, title, body)
        if self.same_title(title):
            raise WorkError(f'"{title}" is the title of something written lately.')
        with storage.transaction(self.conn):
            return self._add(form, title, body, at, place, interest=interest)

    def painting(
        self,
        form: str,
        title: str,
        subject: str,
        text: str,
        at: datetime,
        place: str,
        interest: int | None = None,
    ) -> Work:
        """Keep a painting, its text read and checked already (see
        making.paintings), painted at `at`, in `place`, about `interest`, if about
        one: its form, title and subject cut at a word to fit if they run long (see
        fitted). Raises WorkError if it cannot be kept: an empty form, title or
        subject, or the title of one of the last TITLES_COMPARED paintings."""
        form = fitted(form, MOST_FORM_CHARS, "A form")
        title = fitted(title, MOST_TITLE_CHARS, "A title")
        subject = fitted(subject, MOST_SUBJECT_CHARS, "A subject")
        if self._titled_lately(PAINTING, title):
            raise WorkError(f'"{title}" is the title of something painted lately.')
        with storage.transaction(self.conn):
            work_id = self.conn.execute(
                "INSERT INTO works"
                " (kind, form, title, body, made_at, place, subject, interest)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (PAINTING, form, title, text, db_time(at), place, subject, interest),
            ).lastrowid
        assert work_id is not None
        return Work(work_id, PAINTING, form, title, text, at, place, subject=subject)

    def paintings(self, limit: int) -> list[Work]:
        """Its last `limit` paintings, newest first."""
        return self._newest(PAINTING, limit)

    def shown(self, kind: Kind) -> dict[int, Work]:
        """What of `kind` is shown at the gallery, by its slot (see SLOTS): the
        paintings on its walls, by the frame each hangs in, or the tunes in its
        jukebox, by the place each is in."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND slot IS NOT NULL", (kind,)
        )
        return {work.slot: work for work in map(_work, rows) if work.slot}

    def put_away(self, kind: Kind) -> list[Work]:
        """What of `kind` is not shown at the gallery, newest first: the paintings
        in art storage, not hanging, or the tunes in the record crate, not in the
        jukebox, each by its latest version."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND slot IS NULL AND {LATEST} "
            "ORDER BY made_at DESC, id DESC",
            (kind,),
        )
        return [_work(row) for row in rows]

    def put_up(self, work_id: int, kind: Kind, slot: int) -> Work | None:
        """Show the work `work_id`, of `kind`, at the gallery in `slot` (1 to its
        kind's SLOTS): a painting in that frame, a tune in that place in the
        jukebox, taking down whatever was there, to art storage or the record crate:
        what was taken down, if anything. Raises WorkError if that is no work of
        `kind` to show (an earlier version of a tune is not), or no such slot."""
        most = SLOTS.get(kind)
        if most is None:
            raise WorkError(f"No {kind} is shown at the gallery.")
        if not 1 <= slot <= most:
            raise WorkError(f"There is no place {slot}; there are {most}.")
        with storage.transaction(self.conn):
            row = self.conn.execute(
                f"{WORKS} WHERE id = ? AND kind = ? AND {LATEST}", (work_id, kind)
            ).fetchone()
            if row is None:
                raise WorkError(f"There is no such {kind} to show.")
            down = self.shown(kind).get(slot)
            self.conn.execute("UPDATE works SET slot = NULL WHERE id = ?", (work_id,))
            self.conn.execute(
                "UPDATE works SET slot = NULL WHERE kind = ? AND slot = ?",
                (kind, slot),
            )
            # Shown, it has gone out into the world, which it stays.
            self.conn.execute(
                "UPDATE works SET slot = ?, went_out = 1 WHERE id = ?", (slot, work_id)
            )
        return down if down is not None and down.id != work_id else None

    def painting_numbers(self) -> list[int]:
        """The number of every painting it kept, oldest first."""
        rows = self.conn.execute(
            "SELECT id FROM works WHERE kind = ? ORDER BY id", (PAINTING,)
        )
        return [row["id"] for row in rows]

    def painted_on(self, day: date) -> list[Work]:
        """What it painted on the town day `day` (see reflection_day), in order."""
        return self._made_on(PAINTING, day)

    def room_to_paint(
        self, now: datetime, real_time: Callable[[datetime], datetime]
    ) -> bool:
        """Whether it may paint again at `now`: fewer than MOST_A_TOWN_DAY goes at
        the easel in the town day `now` is in, and fewer than making.paintings'
        MOST_A_DAY in the real day it is now (see room_in_a_real_day). `real_time`
        is the real moment of a town moment."""
        return self._room_in_a_town_day(PAINTING, now) and self._room_in_a_real_day(
            PAINTING, MOST_PAINTED_A_DAY, now, real_time
        )

    def tune(
        self,
        form: str,
        title: str,
        text: str,
        at: datetime,
        place: str,
        before: Work | None = None,
        interest: int | None = None,
    ) -> Work:
        """Keep a tune, its text read and checked already (see making.tunes),
        played at `at`, in `place`, about `interest`, if about one: its form and
        title cut at a word to fit if they run long (see fitted); with `before`, as
        a new version of that tune, reworked, which may keep its title, and takes
        that version's place in the jukebox, if it was in it, so goes out into the
        world with it. Raises WorkError if it cannot be kept: an empty
        form or title, the title of one of the last TITLES_COMPARED other tunes, or
        `before` that is not a tune's latest version, or a tune reworked
        MOST_REWORKINGS times already."""
        form = fitted(form, MOST_FORM_CHARS, "A form")
        title = fitted(title, MOST_TITLE_CHARS, "A title")
        but = before.id if before is not None else None
        if self._titled_lately(MUSIC, title, but):
            raise WorkError(f'"{title}" is the title of a tune played lately.')
        with storage.transaction(self.conn):
            reworked, slot = 0, None
            if before is not None:
                row = self.conn.execute(
                    f"{WORKS} WHERE id = ? AND kind = ? AND {LATEST}", (but, MUSIC)
                ).fetchone()
                if row is None:
                    raise WorkError("Only a tune's latest version can be reworked.")
                reworked, slot = row["reworked"] + 1, row["slot"]
                if reworked > MOST_REWORKINGS:
                    raise WorkError(
                        f"A tune can be reworked at most {MOST_REWORKINGS} times."
                    )
                self.conn.execute("UPDATE works SET slot = NULL WHERE id = ?", (but,))
            work_id = self.conn.execute(
                "INSERT INTO works (kind, form, title, body, made_at, place, before,"
                " reworked, slot, interest, went_out)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    MUSIC,
                    form,
                    title,
                    text,
                    db_time(at),
                    place,
                    but,
                    reworked,
                    slot,
                    interest,
                    int(slot is not None),
                ),
            ).lastrowid
        assert work_id is not None
        return Work(
            work_id,
            MUSIC,
            form,
            title,
            text,
            at,
            place,
            slot=slot,
            before=but,
            reworked=reworked,
        )

    def tunes(self, limit: int) -> list[Work]:
        """Its last `limit` tunes, newest first, each by its latest version."""
        return self._newest(MUSIC, limit)

    def versions(self, work: Work) -> list[Work]:
        """The earlier versions of the tune `work`, newest first: the one it
        reworks, the one that one reworks, and so on back to the tune as first made
        up; none for a tune made up new."""
        earlier: list[Work] = []
        before = work.before
        while before is not None:
            row = self.conn.execute(f"{WORKS} WHERE id = ?", (before,)).fetchone()
            if row is None:
                break
            earlier.append(_work(row))
            before = row["before"]
        return earlier

    def to_rework(self) -> list[Work]:
        """The tunes it may go back to and rework (see making.tunes), newest first,
        each by its latest version: those reworked fewer than MOST_REWORKINGS times,
        but the last tune it kept if that was a reworking, so it never reworks the
        same tune twice running."""
        last = self._newest(MUSIC, 1)
        reworked_last = last[0].id if last and last[0].before is not None else None
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND {LATEST} AND reworked < ? AND id IS NOT ? "
            "ORDER BY made_at DESC, id DESC",
            (MUSIC, MOST_REWORKINGS, reworked_last),
        )
        return [_work(row) for row in rows]

    def played_on(self, day: date) -> list[Work]:
        """What it made up at the keyboard on the town day `day` (see
        reflection_day), in order."""
        return self._made_on(MUSIC, day)

    def room_to_play(
        self, now: datetime, real_time: Callable[[datetime], datetime]
    ) -> bool:
        """Whether it may make up a tune again at `now`: fewer than MOST_A_TOWN_DAY
        goes at the keyboard in the town day `now` is in, and fewer than
        making.tunes' MOST_A_DAY in the real day it is now (see
        room_in_a_real_day). `real_time` is the real moment of a town moment."""
        return self._room_in_a_town_day(MUSIC, now) and self._room_in_a_real_day(
            MUSIC, MOST_PLAYED_A_DAY, now, real_time
        )

    def went(self, kind: Kind, at: datetime) -> None:
        """Keep a go at making something of `kind` (WRITING, at the desk,
        PAINTING, at the easel, or MUSIC, at the keyboard), begun at `at`, whatever
        comes of it."""
        with storage.transaction(self.conn):
            self.conn.execute(
                "INSERT INTO making_goes (kind, at) VALUES (?, ?)", (kind, db_time(at))
            )

    def start_serial(
        self,
        serial_title: str,
        form: str,
        summary: str,
        title: str,
        body: str,
        at: datetime,
        place: str,
        interest: int | None = None,
    ) -> Work:
        """Begin a serial called `serial_title` with its first part, `title`, at `at`,
        in `place`, with the summary of it so far, the part about `interest`, if
        about one. Raises WorkError if it cannot begin (see the module)."""
        form, title, body = self._checked(form, title, body)
        serial_title = _within(serial_title, MOST_TITLE_CHARS, "A serial's title")
        summary = _within(summary, MOST_SUMMARY_CHARS, "A serial's summary")
        if self.same_title(serial_title):
            raise WorkError(
                f'"{serial_title}" is the title of something written lately.'
            )
        with storage.transaction(self.conn):
            if len(self.open_serials()) >= MOST_OPEN:
                raise WorkError(f"There are {MOST_OPEN} serials open already.")
            serial = self.conn.execute(
                "INSERT INTO serials (title, form, summary, started_at, written_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (serial_title, form, summary, db_time(at), db_time(at)),
            ).lastrowid
            return self._add(form, title, body, at, place, serial, 1, interest=interest)

    def next_part(
        self,
        serial_id: int,
        title: str,
        body: str,
        summary: str,
        at: datetime,
        place: str,
        finished: bool = False,
        interest: int | None = None,
    ) -> Work:
        """Write the next part of the open serial `serial_id`, at `at`, in `place`,
        with the summary of it so far, about `interest`, if about one; it ends the
        serial if `finished`, or if it is its MOST_PARTS-th. The part is kept with
        the others, in their folder; a serial taken out to the archive comes back
        to the cabinet with it, loose. Raises WorkError if it cannot be written (see
        the module)."""
        summary = _within(summary, MOST_SUMMARY_CHARS, "A serial's summary")
        with storage.transaction(self.conn):
            serial = self.serial(serial_id)
            if serial is None or serial.ended is not None:
                raise WorkError("That serial is not open.")
            form, title, body = self._checked(serial.form, title, body)
            part = serial.parts + 1
            folder, archived = self.conn.execute(
                "SELECT folder, archived FROM works WHERE serial = ? LIMIT 1",
                (serial.id,),
            ).fetchone()
            if archived:
                self.conn.execute(
                    "UPDATE works SET archived = 0 WHERE serial = ?", (serial.id,)
                )
            work = self._add(
                form, title, body, at, place, serial.id, part, folder, interest
            )
            self.conn.execute(
                "UPDATE serials SET summary = ?, written_at = ? WHERE id = ?",
                (summary, db_time(at), serial.id),
            )
            if finished or part >= MOST_PARTS:
                self._end(serial.id, at, FINISHED)
            return work

    def put_down(self, serial_id: int, at: datetime) -> Serial | None:
        """Put the open serial `serial_id` down at `at`, not to go on with it: the
        serial, or None if none was open by that id."""
        with storage.transaction(self.conn):
            serial = self.serial(serial_id)
            if serial is None or serial.ended is not None:
                return None
            self._end(serial.id, at, PUT_DOWN)
        return self.serial(serial_id)

    def let_go(self, now: datetime) -> list[Serial]:
        """Let go every open serial not written for LET_GO_AFTER by `now`: those let
        go."""
        with storage.transaction(self.conn):
            stale = [
                serial
                for serial in self.open_serials()
                if now - serial.written_at >= LET_GO_AFTER
            ]
            for serial in stale:
                self._end(serial.id, now, LET_GO)
        return [ended for serial in stale if (ended := self.serial(serial.id))]

    def serial(self, serial_id: int) -> Serial | None:
        """The serial `serial_id`, if there is one."""
        row = self.conn.execute(
            f"{SERIALS} WHERE serials.id = ? GROUP BY serials.id", (serial_id,)
        ).fetchone()
        return _serial(row) if row is not None else None

    def open_serials(self) -> list[Serial]:
        """The serials not ended, the one written longest ago first."""
        rows = self.conn.execute(
            f"{SERIALS} WHERE serials.ended IS NULL GROUP BY serials.id "
            "ORDER BY serials.written_at, serials.id"
        )
        return [_serial(row) for row in rows]

    def parts(self, serial_id: int) -> list[Work]:
        """The parts of the serial `serial_id`, in order."""
        rows = self.conn.execute(
            f"{WORKS} WHERE serial = ? ORDER BY part", (serial_id,)
        )
        return [_work(row) for row in rows]

    def made_on(self, day: date) -> list[Work]:
        """What it wrote on the town day `day` (see reflection_day), in order."""
        return self._made_on(WRITING, day)

    def room_today(self, now: datetime) -> bool:
        """Whether it may write more today: it has had fewer than MOST_A_TOWN_DAY
        goes at the desk in the town day `now` is in, kept or not."""
        return self._room_in_a_town_day(WRITING, now)

    def latest(self, limit: int) -> list[Work]:
        """The last `limit` things it wrote, newest first."""
        return self._newest(WRITING, limit)

    def writing(self, archived: bool) -> list[Work]:
        """Everything it wrote in the gallery's cabinet, or taken out to its archive
        (`archived`), newest first (see making.cabinet)."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND archived = ? ORDER BY made_at DESC, id DESC",
            (WRITING, int(archived)),
        )
        return [_work(row) for row in rows]

    def gone_out_about(self, interest: int) -> int:
        """How many works about `interest` (an interest's id) have gone out into
        the world: a serial counting as one work, and a tune's versions as one."""
        rows = self.conn.execute(
            "SELECT id, serial FROM works WHERE interest = ? AND went_out = 1",
            (interest,),
        ).fetchall()
        # Each reworked version, by the version it reworks.
        reworks: dict[int, int] = dict(
            self.conn.execute("SELECT id, before FROM works WHERE before IS NOT NULL")
        )

        def first_version(work_id: int) -> int:
            while work_id in reworks:
                work_id = reworks[work_id]
            return work_id

        return len(
            {
                ("serial", row["serial"])
                if row["serial"] is not None
                else ("work", first_version(row["id"]))
                for row in rows
            }
        )

    def one_older(self, rng: random.Random, skip: int) -> Work | None:
        """One thing it wrote, at random, but its last `skip`; or None if it has
        written no more than those."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? ORDER BY made_at DESC, id DESC LIMIT -1 OFFSET ?",
            (WRITING, skip),
        ).fetchall()
        return _work(rng.choice(rows)) if rows else None

    def same_title(self, title: str) -> bool:
        """Whether `title` is, but for case, spaces and marks, the title of one of
        the last TITLES_COMPARED pieces on their own or serials it began."""
        rows = self.conn.execute(
            "SELECT title FROM ("
            " SELECT title, made_at AS at FROM works"
            " WHERE kind = 'writing' AND serial IS NULL"
            " UNION ALL SELECT title, started_at AS at FROM serials"
            ") ORDER BY at DESC LIMIT ?",
            (TITLES_COMPARED,),
        )
        folded = fold(title)
        return any(fold(row["title"]) == folded for row in rows)

    def _newest(self, kind: Kind, limit: int) -> list[Work]:
        """Its last `limit` works of `kind`, newest first: a tune once, by its
        latest version (see LATEST)."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND {LATEST} ORDER BY made_at DESC, id DESC "
            "LIMIT ?",
            (kind, limit),
        )
        return [_work(row) for row in rows]

    def _made_on(self, kind: Kind, day: date) -> list[Work]:
        """Its works of `kind` made on the town day `day` (see reflection_day), in
        order."""
        start, end = reflection_span(day)
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND made_at >= ? AND made_at < ? "
            "ORDER BY made_at, id",
            (kind, db_time(start), db_time(end)),
        )
        return [_work(row) for row in rows]

    def _titled_lately(self, kind: Kind, title: str, but: int | None = None) -> bool:
        """Whether `title` is, but for case, spaces and marks, the title of one of
        its last TITLES_COMPARED works of `kind` (PAINTING or MUSIC), a tune once,
        by its latest version (see LATEST), leaving out the work `but`, if given
        (the tune being reworked, whose title is its own to keep)."""
        rows = self.conn.execute(
            f"SELECT title FROM works WHERE kind = ? AND {LATEST} AND id IS NOT ? "
            "ORDER BY made_at DESC, id DESC LIMIT ?",
            (kind, but, TITLES_COMPARED),
        )
        folded = fold(title)
        return any(fold(row["title"]) == folded for row in rows)

    def _room_in_a_town_day(self, kind: Kind, now: datetime) -> bool:
        """Whether it has had fewer than MOST_A_TOWN_DAY goes at making something
        of `kind` in the town day `now` is in, kept or not."""
        start, end = today_span(now)
        [goes] = self.conn.execute(
            "SELECT COUNT(*) FROM making_goes WHERE kind = ? AND at >= ? AND at < ?",
            (kind, db_time(start), db_time(end)),
        ).fetchone()
        return goes < MOST_A_TOWN_DAY

    def _room_in_a_real_day(
        self,
        kind: Kind,
        most: int,
        now: datetime,
        real_time: Callable[[datetime], datetime],
    ) -> bool:
        """Whether it has had fewer than `most` goes at making something of `kind`
        in the real day it is at `now` (see room_in_a_real_day), by its last
        goes."""
        rows = self.conn.execute(
            "SELECT at FROM making_goes WHERE kind = ? ORDER BY at DESC LIMIT ?",
            (kind, most),
        )
        goes = [parse_db_time(row["at"]) for row in rows]
        return room_in_a_real_day(goes, most, now, real_time)

    def _add(
        self,
        form: str,
        title: str,
        body: str,
        at: datetime,
        place: str,
        serial: int | None = None,
        part: int | None = None,
        folder: int | None = None,
        interest: int | None = None,
    ) -> Work:
        # Writing goes into the cabinet as it is written, so out into the world.
        work_id = self.conn.execute(
            "INSERT INTO works (kind, form, title, body, made_at, place, serial, part,"
            " folder, interest, went_out) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
            (
                WRITING,
                form,
                title,
                body,
                db_time(at),
                place,
                serial,
                part,
                folder,
                interest,
            ),
        ).lastrowid
        assert work_id is not None
        return Work(
            work_id, WRITING, form, title, body, at, place, serial, part, folder=folder
        )

    def _end(self, serial_id: int, at: datetime, how: Ending) -> None:
        self.conn.execute(
            "UPDATE serials SET ended_at = ?, ended = ? WHERE id = ?",
            (db_time(at), how, serial_id),
        )

    @staticmethod
    def _checked(form: str, title: str, body: str) -> tuple[str, str, str]:
        """A piece's form, title and text, trimmed; raises WorkError if any is empty
        or too long."""
        form = _within(form, MOST_FORM_CHARS, "A form")
        title = _within(title, MOST_TITLE_CHARS, "A title")
        body = body.strip()
        if not body:
            raise WorkError("A piece needs some words in it.")
        words = len(body.split())
        if words > WORDS_KEPT:
            raise WorkError(f"A piece of {words} words is over {WORDS_KEPT}.")
        return form, title, body


# What the queries read: each work, and each serial with how many parts it has.
WORKS = (
    "SELECT id, kind, form, title, body, made_at, place, serial, part, subject, slot, "
    "before, reworked, folder, archived FROM works"
)
# A work that is not an earlier version of a tune, reworked since: a tune's latest
# version, or any other work.
LATEST = "id NOT IN (SELECT before FROM works WHERE before IS NOT NULL)"
SERIALS = (
    "SELECT serials.id, serials.title, serials.form, serials.summary, "
    "serials.started_at, serials.written_at, serials.ended_at, serials.ended, "
    "COUNT(works.id) AS parts FROM serials LEFT JOIN works ON works.serial = serials.id"
)


def room_in_a_real_day(
    goes: Sequence[datetime],
    most: int,
    now: datetime,
    real_time: Callable[[datetime], datetime],
) -> bool:
    """Whether there is room for another go at `now` (town time): fewer than `most`
    of the goes, had at the town moments `goes`, were on the real day it is now, by
    the local clock. `real_time` is the real moment of a town moment."""
    today = to_local(real_time(now)).date()
    goes_today = sum(1 for at in goes if to_local(real_time(at)).date() == today)
    return goes_today < most


def _within(text: str, most: int, what: str) -> str:
    """`text`, trimmed; raises WorkError if it is empty or over `most` characters."""
    text = text.strip()
    if not text:
        raise WorkError(f"{what} cannot be empty.")
    if len(text) > most:
        raise WorkError(f"{what} can be at most {most} characters.")
    return text


def fitted(text: str, most: int, what: str) -> str:
    """`text`, trimmed, and cut at its last whole word to fit `most` characters if it
    runs long (or at `most` itself, for one long word, or writing without spaces);
    raises WorkError if it is empty."""
    text = one_line(text)
    if not text:
        raise WorkError(f"{what} cannot be empty.")
    return cut(text, most)


def _work(row: sqlite3.Row) -> Work:
    return Work(
        id=row["id"],
        kind=row["kind"],
        form=row["form"],
        title=row["title"],
        body=row["body"],
        made_at=parse_db_time(row["made_at"]),
        place=row["place"],
        serial=row["serial"],
        part=row["part"],
        subject=row["subject"],
        slot=row["slot"],
        before=row["before"],
        reworked=row["reworked"],
        folder=row["folder"],
        archived=bool(row["archived"]),
    )


def _serial(row: sqlite3.Row) -> Serial:
    return Serial(
        id=row["id"],
        title=row["title"],
        form=row["form"],
        summary=row["summary"],
        started_at=parse_db_time(row["started_at"]),
        written_at=parse_db_time(row["written_at"]),
        parts=row["parts"],
        ended_at=parse_db_time_or_none(row["ended_at"]),
        ended=row["ended"],
    )
