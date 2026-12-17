"""What the resident makes, kept as works: writing from the den's desk, kept in the
gallery's cabinet; paintings from the workshop's easel, each picture a WebP named
by its number; and tunes from its keyboard. A piece may be one part of a serial,
which keeps a summary so far for the next. Paintings hang in the gallery's frames
and tunes play in its jukebox, or are put away; a reworked tune is a new version
linked to the one before, and takes its place.

A work counts toward mastering its interest once it has gone out into the world.
Every go is kept as it begins, kept or not, as each costs; the limits below hold
whatever the writer says.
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
from hearth.storage import (
    db_time,
    exists,
    how_many,
    parse_db_time,
    parse_db_time_or_none,
    random_offset,
)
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

# Goes a town day at each of the desk, the easel and the keyboard.
MOST_A_TOWN_DAY = 1
# Frames on the gallery's walls.
FRAMES = 6
# Slots at the gallery: frames, and places in the jukebox.
SLOTS = {PAINTING: FRAMES, MUSIC: IN_JUKEBOX}
# Words asked for, and kept, so a piece a little long is not thrown away.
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
    """Something the resident made, in town time. `slot` is its frame or jukebox
    place, left to right (None, put away); `before` is the version a reworked tune
    reworks, and `reworked` how many times it has been; `folder` and `archived`
    place writing in the cabinet."""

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
    """A serial and its summary so far; `ended` is how it ended, once it has."""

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
    """The resident's works and serials, and its goes at making them."""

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
        """Keep a piece written on its own; raises WorkError if it cannot be."""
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
        """Keep a painting, its text checked already, its long fields cut to fit;
        raises WorkError for an empty field or a title used lately."""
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
        """What of `kind` is shown at the gallery, by its slot."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND slot IS NOT NULL", (kind,)
        )
        return {work.slot: work for work in map(_work, rows) if work.slot}

    def any_shown(self, kind: Kind) -> bool:
        return exists(self.conn, "works", "kind = ? AND slot IS NOT NULL", (kind,))

    def put_away(self, kind: Kind) -> list[Work]:
        """What of `kind` is put away, newest first, a tune by its latest version."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND slot IS NULL AND {LATEST} "
            "ORDER BY made_at DESC, id DESC",
            (kind,),
        )
        return [_work(row) for row in rows]

    def put_up(self, work_id: int, kind: Kind, slot: int) -> Work | None:
        """Show a work in `slot`, taking down what was there: what came down. Raises
        WorkError for no such work or slot (a tune's earlier version is none)."""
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

    def numbers(self, kind: Kind) -> list[int]:
        """The numbers of everything of `kind`, each tune version too, oldest first."""
        rows = self.conn.execute(
            "SELECT id FROM works WHERE kind = ? ORDER BY id", (kind,)
        )
        return [row["id"] for row in rows]

    def painted_on(self, day: date) -> list[Work]:
        """What it painted on the town day `day`, in order."""
        return self._made_on(PAINTING, day)

    def room_to_paint(
        self, now: datetime, real_time: Callable[[datetime], datetime]
    ) -> bool:
        """Whether it may paint at `now`, within the town day's and real day's goes."""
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
        """Keep a tune, its text checked already, its long fields cut to fit. With
        `before`, a new version of that tune, which may keep its title and takes its
        jukebox place. Raises WorkError for an empty field, a title used lately, or
        a `before` not latest or reworked MOST_REWORKINGS times."""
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
        """The earlier versions of the tune `work`, newest first."""
        if work.before is None:
            return []
        # Each version back, with how far back, to order them.
        rows = self.conn.execute(
            f"""
            WITH RECURSIVE earlier(id, back) AS (
                SELECT ?, 1
                UNION ALL
                SELECT works.before, earlier.back + 1
                FROM works JOIN earlier ON works.id = earlier.id
                WHERE works.before IS NOT NULL
            )
            {WORKS} JOIN earlier USING (id) ORDER BY earlier.back
            """,
            (work.before,),
        )
        return [_work(row) for row in rows]

    def to_rework(self) -> list[Work]:
        """The tunes it may rework, newest first: those reworked fewer than
        MOST_REWORKINGS times, but never the same one twice running."""
        last = self._newest(MUSIC, 1)
        reworked_last = last[0].id if last and last[0].before is not None else None
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND {LATEST} AND reworked < ? AND id IS NOT ? "
            "ORDER BY made_at DESC, id DESC",
            (MUSIC, MOST_REWORKINGS, reworked_last),
        )
        return [_work(row) for row in rows]

    def played_on(self, day: date) -> list[Work]:
        """What it made up at the keyboard on the town day `day`, in order."""
        return self._made_on(MUSIC, day)

    def room_to_play(
        self, now: datetime, real_time: Callable[[datetime], datetime]
    ) -> bool:
        """Whether it may play at `now`, within the town day's and real day's goes."""
        return self._room_in_a_town_day(MUSIC, now) and self._room_in_a_real_day(
            MUSIC, MOST_PLAYED_A_DAY, now, real_time
        )

    def went(self, kind: Kind, at: datetime) -> None:
        """Keep a go at making something of `kind`, whatever comes of it."""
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
        """Begin a serial with its first part; raises WorkError if it cannot."""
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
        """Write an open serial's next part, ending it if `finished` or at
        MOST_PARTS. It joins the others' folder, and brings an archived serial
        back. Raises WorkError if it cannot be written."""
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
        """Put an open serial down for good: the serial, or None if none was open."""
        with storage.transaction(self.conn):
            serial = self.serial(serial_id)
            if serial is None or serial.ended is not None:
                return None
            self._end(serial.id, at, PUT_DOWN)
        return self.serial(serial_id)

    def let_go(self, now: datetime) -> list[Serial]:
        """Let go every open serial not written for LET_GO_AFTER: those let go."""
        with storage.transaction(self.conn):
            stale = [
                serial
                for serial in self.open_serials()
                if now - serial.written_at >= LET_GO_AFTER
            ]
            for serial in stale:
                self._end(serial.id, now, LET_GO)
        return [ended for serial in stale if (ended := self.serial(serial.id))]

    def work(self, work_id: int) -> Work | None:
        """The work `work_id`, if there is one."""
        row = self.conn.execute(f"{WORKS} WHERE id = ?", (work_id,)).fetchone()
        return _work(row) if row is not None else None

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

    def writing_serials(self, archived: bool) -> dict[int, Serial]:
        """The serials among its writing in the cabinet, or in the archive, by id."""
        rows = self.conn.execute(
            f"{SERIALS} WHERE serials.id IN (SELECT serial FROM works "
            "WHERE kind = ? AND archived = ?) GROUP BY serials.id",
            (WRITING, int(archived)),
        )
        return {row["id"]: _serial(row) for row in rows}

    def parts(self, serial_id: int) -> list[Work]:
        """The parts of the serial `serial_id`, in order."""
        rows = self.conn.execute(
            f"{WORKS} WHERE serial = ? ORDER BY part", (serial_id,)
        )
        return [_work(row) for row in rows]

    def made_on(self, day: date) -> list[Work]:
        """What it wrote on the town day `day`, in order."""
        return self._made_on(WRITING, day)

    def room_today(self, now: datetime) -> bool:
        """Whether it may write more in the town day `now` is in."""
        return self._room_in_a_town_day(WRITING, now)

    def latest(self, limit: int) -> list[Work]:
        """The last `limit` things it wrote, newest first."""
        return self._newest(WRITING, limit)

    def any_writing(self) -> bool:
        return exists(self.conn, "works", f"kind = ? AND {LATEST}", (WRITING,))

    def writing(self, archived: bool) -> list[Work]:
        """Everything it wrote in the cabinet, or in the archive, newest first."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND archived = ? ORDER BY made_at DESC, id DESC",
            (WRITING, int(archived)),
        )
        return [_work(row) for row in rows]

    def gone_out_about(self, interest: int) -> int:
        """How many works about `interest` have gone out, a serial or a tune's
        versions counting as one."""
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
        """One thing it wrote, at random, older than its last `skip`, if any."""
        at = random_offset(self.conn, rng, "works", "kind = ?", (WRITING,), skip)
        if at is None:
            return None
        row = self.conn.execute(
            f"{WORKS} WHERE kind = ? ORDER BY made_at DESC, id DESC LIMIT 1 OFFSET ?",
            (WRITING, at),
        ).fetchone()
        return _work(row)

    def same_title(self, title: str) -> bool:
        """Whether `title` folds to one of the last TITLES_COMPARED pieces' or
        serials' (a part's own title may repeat)."""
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
        """Its last `limit` works of `kind`, newest, a tune by its latest version."""
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND {LATEST} ORDER BY made_at DESC, id DESC "
            "LIMIT ?",
            (kind, limit),
        )
        return [_work(row) for row in rows]

    def _made_on(self, kind: Kind, day: date) -> list[Work]:
        """Its works of `kind` made on the town day `day`, in order."""
        start, end = reflection_span(day)
        rows = self.conn.execute(
            f"{WORKS} WHERE kind = ? AND made_at >= ? AND made_at < ? "
            "ORDER BY made_at, id",
            (kind, db_time(start), db_time(end)),
        )
        return [_work(row) for row in rows]

    def _titled_lately(self, kind: Kind, title: str, but: int | None = None) -> bool:
        """Whether `title` folds to one of the last TITLES_COMPARED works of `kind`,
        but `but` (a reworked tune may keep its own)."""
        rows = self.conn.execute(
            f"SELECT title FROM works WHERE kind = ? AND {LATEST} AND id IS NOT ? "
            "ORDER BY made_at DESC, id DESC LIMIT ?",
            (kind, but, TITLES_COMPARED),
        )
        folded = fold(title)
        return any(fold(row["title"]) == folded for row in rows)

    def _room_in_a_town_day(self, kind: Kind, now: datetime) -> bool:
        """Whether it has had fewer than MOST_A_TOWN_DAY goes at `kind` today."""
        start, end = today_span(now)
        goes = how_many(
            self.conn,
            "making_goes",
            "kind = ? AND at >= ? AND at < ?",
            (kind, db_time(start), db_time(end)),
        )
        return goes < MOST_A_TOWN_DAY

    def _room_in_a_real_day(
        self,
        kind: Kind,
        most: int,
        now: datetime,
        real_time: Callable[[datetime], datetime],
    ) -> bool:
        """Whether it has had fewer than `most` goes at `kind` this real day."""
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
        # Writing goes straight to the cabinet, so out into the world.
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
        """A piece's fields, trimmed; raises WorkError if any is empty or too long."""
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
# A work that is not an earlier version of a reworked tune.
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
    """Whether fewer than `most` of `goes` (town times) fell on the real day it is
    at `now`; `real_time` turns town time into real."""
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
    """`text` on one line, cut at a word to fit `most`; raises WorkError if empty."""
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
