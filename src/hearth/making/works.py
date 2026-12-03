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

Some limits are kept here, in code, whatever the writer says: at most MOST_A_DAY
goes at the desk in a town day (see room_today), each piece asked to be up to
MOST_WORDS words and kept up to WORDS_KEPT, so one that runs a little long is not
thrown away; at most MOST_OPEN serials open at once, and MOST_PARTS parts to one,
the last of which ends it; a title the same as one of the last TITLES_COMPARED (see
same_title) is not taken, for a piece or a serial, since a part's own title may well
be "Part one" again, nor for a painting or a tune the title of one of the last
TITLES_COMPARED of its kind (a tune reworked may keep its own). A serial not written for LET_GO_AFTER is let go, its
parts still kept.

Everything it writes is kept in the cabinet at the gallery, where anyone may read
it: loose, as it comes from the desk, or filed in one of the folders it names and
arranges itself (see file), at most MOST_TOP_FOLDERS at the top of the cabinet and
MOST_IN_FOLDER inside each of those, never deeper, each name up to
MOST_FOLDER_CHARS, cut at a word to fit. The cabinet holds IN_CABINET, a serial
counting as one and moving as one; past that, what the resident takes out goes to
the archive (see take_out), the oldest if it takes out too few (see
archive_oldest), where anyone may read it still. A serial taken out that goes on
comes back to the cabinet, loose. A folder emptied is let go (see
drop_empty_folders).
"""

import random
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from hearth import storage
from hearth.making.paintings import MOST_A_DAY as MOST_PAINTED_A_DAY
from hearth.making.paintings import MOST_SUBJECT_CHARS
from hearth.making.tunes import IN_JUKEBOX, MOST_REWORKINGS
from hearth.making.tunes import MOST_A_DAY as MOST_PLAYED_A_DAY
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none
from hearth.town.clock import reflection_day, reflection_span, to_local

# The kinds of work, and the ways a serial ends.
WRITING = "writing"
PAINTING = "painting"
MUSIC = "music"
FINISHED = "finished"
PUT_DOWN = "put down"
LET_GO = "let go"

MOST_A_DAY = 3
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
IN_CABINET = 50
# The cabinet's folders: how many at its top, how many inside each of those, and
# how long a name.
MOST_TOP_FOLDERS = 8
MOST_IN_FOLDER = 5
MOST_FOLDER_CHARS = 24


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
    kind: str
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
class Folder:
    """A folder of the cabinet: its name, the folder at the top of the cabinet it
    is inside (None, at the top itself), and when it was made."""

    id: int
    name: str
    inside: int | None
    made_at: datetime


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
    ended: str | None = None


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
        _fitted). Raises WorkError if it cannot be kept: an empty form, title or
        subject, or the title of one of the last TITLES_COMPARED paintings."""
        form = _fitted(form, MOST_FORM_CHARS, "A form")
        title = _fitted(title, MOST_TITLE_CHARS, "A title")
        subject = _fitted(subject, MOST_SUBJECT_CHARS, "A subject")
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

    def shown(self, kind: str) -> dict[int, Work]:
        """What of `kind` is shown at the gallery, by its slot (see SLOTS): the
        paintings on its walls, by the frame each hangs in, or the tunes in its
        jukebox, by the place each is in."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND slot IS NOT NULL", (kind,)
        )
        return {work.slot: work for work in map(_work, rows) if work.slot}

    def put_away(self, kind: str) -> list[Work]:
        """What of `kind` is not shown at the gallery, newest first: the paintings
        in art storage, not hanging, or the tunes in the record crate, not in the
        jukebox, each by its latest version."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND slot IS NULL AND {LATEST} "
            "ORDER BY made_at DESC, id DESC",
            (kind,),
        )
        return [_work(row) for row in rows]

    def put_up(self, work_id: int, kind: str, slot: int) -> Work | None:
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
        """Whether it may paint again at `now`: fewer than making.paintings'
        MOST_A_DAY goes at the easel in the real day it is now (see
        room_in_a_real_day). `real_time` is the real moment of a town moment."""
        return self._room_in_a_real_day(PAINTING, MOST_PAINTED_A_DAY, now, real_time)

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
        title cut at a word to fit if they run long (see _fitted); with `before`, as
        a new version of that tune, reworked, which may keep its title, and takes
        that version's place in the jukebox, if it was in it, so goes out into the
        world with it. Raises WorkError if it cannot be kept: an empty
        form or title, the title of one of the last TITLES_COMPARED other tunes, or
        `before` that is not a tune's latest version, or a tune reworked
        MOST_REWORKINGS times already."""
        form = _fitted(form, MOST_FORM_CHARS, "A form")
        title = _fitted(title, MOST_TITLE_CHARS, "A title")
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
        """Whether it may make up a tune again at `now`: fewer than making.tunes'
        MOST_A_DAY goes at the keyboard in the real day it is now (see
        room_in_a_real_day). `real_time` is the real moment of a town moment."""
        return self._room_in_a_real_day(MUSIC, MOST_PLAYED_A_DAY, now, real_time)

    def went(self, kind: str, at: datetime) -> None:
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
        """Whether it may write more today: it has had fewer than MOST_A_DAY goes
        at the desk in the town day `now` is in, kept or not."""
        start, end = reflection_span(reflection_day(now))
        [goes] = self.conn.execute(
            "SELECT COUNT(*) FROM making_goes WHERE kind = ? AND at >= ? AND at < ?",
            (WRITING, db_time(start), db_time(end)),
        ).fetchone()
        return goes < MOST_A_DAY

    def latest(self, limit: int) -> list[Work]:
        """The last `limit` things it wrote, newest first."""
        return self._newest(WRITING, limit)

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
        """File `kept` (a serial whole) in the folder named `name`, at the top of the
        cabinet or, with `inside`, in the folder at its top named that; either made
        at `at` if there is none by that name (see the module's limits), and a
        piece taken out to the archive brought back. Names are matched but for
        case, spaces and marks. The folder it is filed in. Raises WorkError for a
        folder that cannot be made."""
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
        name = _fitted(name, MOST_FOLDER_CHARS, "A folder's name")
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
                [filed] = self.conn.execute(
                    "SELECT COUNT(*) FROM works WHERE folder = ?", (folder.id,)
                ).fetchone()
                [within] = self.conn.execute(
                    "SELECT COUNT(*) FROM folders WHERE inside = ?", (folder.id,)
                ).fetchone()
                if not filed and not within:
                    self.conn.execute("DELETE FROM folders WHERE id = ?", (folder.id,))
                    dropped.append(folder)
        return dropped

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
        folded = _folded(title)
        return any(_folded(row["title"]) == folded for row in rows)

    def _kept(self, archived: bool) -> list[Kept]:
        """Its writing in the cabinet, or taken out to the archive (`archived`),
        newest first, by when a piece, or a serial's newest part, was written; a
        serial once, with all its parts."""
        kept: list[Kept] = []
        seen: set[int] = set()
        for row in self.conn.execute(
            f"{WORKS} WHERE kind = ? AND archived = ? ORDER BY made_at DESC, id DESC",
            (WRITING, int(archived)),
        ):
            work = _work(row)
            if work.serial is None:
                kept.append(Kept(None, (work,)))
            elif work.serial not in seen:
                seen.add(work.serial)
                serial = self.serial(work.serial)
                assert serial is not None
                kept.append(Kept(serial, tuple(self.parts(serial.id))))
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
        name = _fitted(name, MOST_FOLDER_CHARS, "A folder's name")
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

    def _newest(self, kind: str, limit: int) -> list[Work]:
        """Its last `limit` works of `kind`, newest first: a tune once, by its
        latest version (see LATEST)."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND {LATEST} ORDER BY made_at DESC, id DESC "
            "LIMIT ?",
            (kind, limit),
        )
        return [_work(row) for row in rows]

    def _made_on(self, kind: str, day: date) -> list[Work]:
        """Its works of `kind` made on the town day `day` (see reflection_day), in
        order."""
        start, end = reflection_span(day)
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND made_at >= ? AND made_at < ? "
            "ORDER BY made_at, id",
            (kind, db_time(start), db_time(end)),
        )
        return [_work(row) for row in rows]

    def _titled_lately(self, kind: str, title: str, but: int | None = None) -> bool:
        """Whether `title` is, but for case, spaces and marks, the title of one of
        its last TITLES_COMPARED works of `kind` (PAINTING or MUSIC), a tune once,
        by its latest version (see LATEST), leaving out the work `but`, if given
        (the tune being reworked, whose title is its own to keep)."""
        rows = self.conn.execute(
            f"SELECT title FROM works WHERE kind = ? AND {LATEST} AND id IS NOT ? "
            "ORDER BY made_at DESC, id DESC LIMIT ?",
            (kind, but, TITLES_COMPARED),
        )
        folded = _folded(title)
        return any(_folded(row["title"]) == folded for row in rows)

    def _room_in_a_real_day(
        self,
        kind: str,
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

    def _end(self, serial_id: int, at: datetime, how: str) -> None:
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


def _fitted(text: str, most: int, what: str) -> str:
    """`text`, trimmed, and cut at its last whole word to fit `most` characters if it
    runs long (or at `most` itself, for one long word, or writing without spaces);
    raises WorkError if it is empty."""
    text = " ".join(text.split())
    if not text:
        raise WorkError(f"{what} cannot be empty.")
    if len(text) <= most:
        return text
    cut = text[: most + 1].rsplit(" ", 1)[0] if " " in text[: most + 1] else text[:most]
    return cut[:most].rstrip(" ,;:-")


def _folded(title: str) -> str:
    """A title as compared: its letters and digits alone, in one case."""
    return "".join(char for char in title.casefold() if char.isalnum())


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
    wanted = _folded(_fitted(name, MOST_FOLDER_CHARS, "A folder's name"))
    return next((f for f in folders if _folded(f.name) == wanted), None)


def _whole(kept: Kept) -> tuple[str, int]:
    """Which works `kept` is, for a query's WHERE and its value: a serial's every
    part, or the piece."""
    if kept.serial is not None:
        return "serial = ?", kept.serial.id
    return "id = ?", kept.parts[0].id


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
