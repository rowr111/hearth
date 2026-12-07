"""What the pages show, in each of their languages, kept in the database.

The resident thinks, writes and remembers in English, and the owner writes in
whatever language they like. Everything written for it or by it that the pages show
is translated once, as the loop runs (see translator), into whichever of the pages'
languages it is not already in, and kept in the translations table, with the text
itself kept as its own language's. The pages only read the table. A text is kept by
its own words, so one that comes up again and again, as many lines of the feed do,
is translated once.

SOURCES is the one list of where those texts are, each with when it was written, so
the newest are translated first, and what kind of text it is, which the translator
is told, since Juniper's voice depends on it (a letter to the Keeper is polite);
with them, the diary's entries and the activities of the crafts the resident took
up, which are not in the database as such. A text the translator has failed at
MAX_TRIES times is let be: it stays in its own language.

What waits to be translated is kept in a queue, the untranslated table, so finding
it never reads every table: at each start, track fills it from SOURCES and the
diary, and makes triggers from SOURCES that keep it up to date as texts are
written, changed and deleted. A translation kept takes its text out. The texts that
are in no table (what the mind was told at its latest turn, the activities of its
own crafts, and the diary's newest entries) are read each time instead.
"""

import heapq
import sqlite3
import sys
from collections.abc import Iterable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime

from hearth.languages import LANGUAGES
from hearth.mail.people import KEEPER
from hearth.remembering.diary import Diary
from hearth.resident.crafts import Crafts, practice_activity
from hearth.storage import (
    MADE_TRIGGERS,
    db_time,
    drop_made_triggers,
    in_parts,
    load_state_value,
    marks,
    parse_db_time,
    save_state,
    transaction,
)

# How many times the translator may fail at a text before it is let be.
MAX_TRIES = 2
# What a text (`written.text`) waits for to be translated: it is not blank, and it is
# not yet in every language of the pages.
WAITS = (
    "trim(written.text, char(32, 9, 10, 13)) != '' AND (SELECT COUNT(*) "
    "FROM translations WHERE translations.source = written.text) "
    f"< {len(LANGUAGES)}"
)
# The diary's newest days, whose entries are read each time, as none written since
# the start is in the queue (track puts the older ones in).
DIARY_DAYS = 2
# Where the loop keeps what it told the mind at its latest turn.
TOLD = "told"


@dataclass(frozen=True, slots=True)
class Source:
    """Somewhere the pages show texts from: `column` of `table`, in the rows `where`
    picks (every row, if it is empty), each written at `at` (a column, or an
    expression of the row's columns), and what kind of text it is, for the
    translator. With `each`, the column holds a list of texts, as JSON."""

    kind: str
    table: str
    column: str
    at: str = "at"
    where: str = ""
    each: bool = False

    def query(self, rows: str = "") -> str:
        """A query giving each of its texts with when it was written, as (at,
        text), from the rows `rows` picks too, if it is given."""
        text, tables = self.column, self.table
        if self.each:
            text = "json_each.value"
            tables = f"{self.table}, json_each({self.table}.{self.column})"
        picks = " AND ".join(f"({pick})" for pick in (self.where, rows) if pick)
        return (
            f"SELECT {self.at} AS at, {text} AS text FROM {tables} WHERE {picks or 1}"
        )

    def queue(self, rows: str = "") -> str:
        """A statement putting in the queue each of its texts, from the rows `rows`
        picks too, if it is given, that waits to be translated (see WAITS), with
        when it was last written."""
        return f"""
            INSERT INTO untranslated (source, kind, at)
            SELECT written.text, {_quoted(self.kind)}, written.at
            FROM ({self.query(rows)}) AS written
            WHERE {WAITS}
            ON CONFLICT (source, kind) DO UPDATE SET at = max(at, excluded.at)
        """

    def unqueue(self, row: str = "") -> str:
        """A statement, for a trigger, taking out of the queue the texts its row
        held before (OLD) that none of its rows holds now. The row as it is now,
        if `row` picks it, is looked at first, as most changes leave its text be,
        and looking through every row is slow."""
        held = f"OLD.{self.column}"
        held = f"SELECT value FROM json_each({held})" if self.each else f"SELECT {held}"
        kept = ""
        if row:
            kept = f"""
                AND NOT EXISTS (
                    SELECT 1 FROM ({self.query(row)}) AS kept
                    WHERE kept.text = untranslated.source
                )
            """
        return f"""
            DELETE FROM untranslated
            WHERE kind = {_quoted(self.kind)} AND source IN ({held}) {kept}
            AND NOT EXISTS (
                SELECT 1 FROM ({self.query()}) AS shown
                WHERE shown.text = untranslated.source
            )
        """


def _quoted(text: str) -> str:
    """`text` as a string in SQL, for a trigger, which takes no parameters."""
    return "'" + text.replace("'", "''") + "'"


def _works_sources(kind: str, made: str, example: str) -> tuple[Source, Source]:
    """The titles and the forms of the works of `kind` (see making.works), each
    `made` ("something Juniper wrote"), with a form it might name (`example`, "a
    poem")."""
    return (
        Source(
            f"the title of {made} of its own",
            "works",
            "title",
            at="made_at",
            where=f"kind = '{kind}'",
        ),
        Source(
            f'the form of {made}, named as in a sentence ("{example}")',
            "works",
            "form",
            at="made_at",
            where=f"kind = '{kind}'",
        ),
    )


# The kind of the notes the resident leaves itself for tomorrow, kept with each
# night as JSON.
NOTES_KIND = "a note Juniper left itself for tomorrow"

# Every text in the database that the pages show.
SOURCES = (
    Source("a line in Juniper's feed of what it did, felt and noticed", "feed", "text"),
    Source("what Juniper considered before it chose", "thoughts", "consider"),
    Source("why Juniper chose what it did", "thoughts", "because"),
    # A note only once it has passed its check: one not checked yet goes nowhere.
    # Nor does a letter taken down (hidden), which is never shown again.
    Source(
        "a letter from the Keeper to Juniper",
        "letters",
        "text",
        where=f"direction = 'to resident' AND person = '{KEEPER}' "
        "AND screening = 'passed' AND hidden_at IS NULL",
    ),
    Source(
        "a letter from a friend to Juniper",
        "letters",
        "text",
        where=f"direction = 'to resident' AND person != '{KEEPER}' "
        "AND screening = 'passed' AND hidden_at IS NULL",
    ),
    Source(
        "a letter from Juniper to the Keeper",
        "letters",
        "text",
        where=f"direction = 'from resident' AND person = '{KEEPER}' "
        "AND hidden_at IS NULL",
    ),
    Source(
        "a letter from Juniper to a friend",
        "letters",
        "text",
        where=f"direction = 'from resident' AND person != '{KEEPER}' "
        "AND hidden_at IS NULL",
    ),
    Source("one of Juniper's memories", "memories", "text", at="last_at"),
    Source(
        "the name of something Juniper came across",
        "finds",
        "name",
        where="made_up = 1",
    ),
    Source(
        'what is wrong with something broken Juniper came across ("two of its ribs '
        'are bent")',
        "finds",
        "wrong",
        where="wrong IS NOT NULL",
    ),
    Source("the name of a gift visitors may leave for Juniper", "offerings", "name"),
    Source(
        'how a gift visitors may leave for Juniper looks ("a honey cake wrapped in a '
        'fig leaf")',
        "offerings",
        "text",
    ),
    Source(
        'what is wrong with something to mend visitors may leave for Juniper ("its '
        'key will not turn")',
        "offerings",
        "wrong",
        where="wrong IS NOT NULL",
    ),
    Source(
        "the few words Juniper half remembers a memory as",
        "memories",
        "gist",
        at="last_at",
        where="gist IS NOT NULL",
    ),
    Source("something Juniper has come to believe", "beliefs", "text", at="formed_at"),
    Source(
        "a line Juniper added to its own character sheet",
        "character_lines",
        "text",
        at="formed_at",
        where="given IS NULL",
    ),
    Source(
        "a line the Keeper wrote about who Juniper is",
        "character_lines",
        "given",
        at="formed_at",
        where="given IS NOT NULL",
    ),
    Source(
        "a line the Keeper wrote about who Juniper is, in Juniper's own words",
        "character_lines",
        "text",
        at="formed_at",
        where="given IS NOT NULL",
    ),
    Source(
        "what bore out a line of Juniper's character",
        "character_lines",
        "evidence",
        at="formed_at",
    ),
    Source("one of Juniper's views", "views", "text", at="formed_at"),
    Source("what one of Juniper's views is about", "views", "name", at="formed_at"),
    Source(
        "why Juniper changed its view",
        "views",
        "why",
        at="COALESCE(ended_at, formed_at)",
        where="why IS NOT NULL",
    ),
    Source(
        "a project, question or promise on Juniper's mind",
        "threads",
        "text",
        at="opened_at",
    ),
    Source(
        "the craft one of Juniper's projects is in",
        "threads",
        "craft",
        at="opened_at",
        where="craft IS NOT NULL",
    ),
    Source("something Juniper is into", "interests", "name", at="formed_at"),
    Source("a craft Juniper practices", "practice", "craft", at="last_go_at"),
    Source("a craft Juniper asked to learn", "crafts", "name", at="asked_at"),
    Source("why Juniper asked to learn a craft", "crafts", "reason", at="asked_at"),
    Source(
        "what in Juniper's day made it ask to learn a craft",
        "crafts",
        "evidence",
        at="asked_at",
    ),
    Source("Juniper's note on a go at a craft", "practice_notes", "text"),
    Source(
        "something Juniper worked out about a craft",
        "know_how",
        "text",
        at="formed_at",
    ),
    Source(
        "what Juniper has settled something about", "settled", "about", at="said_at"
    ),
    Source(
        "something Juniper has settled about itself", "settled", "text", at="said_at"
    ),
    Source(
        "Juniper looking back on its day",
        "nights",
        "summary",
        where="summary != ''",
    ),
    Source(NOTES_KIND, "nights", "notes", each=True),
    Source("something Juniper pinned on the noticeboard", "wishes", "text"),
    *_works_sources("writing", "something Juniper wrote", "a poem"),
    Source(
        "something Juniper wrote of its own, in whatever form it chose (keep its "
        "lines and line breaks as they are)",
        "works",
        "body",
        at="made_at",
        where="kind = 'writing'",
    ),
    *_works_sources("painting", "something Juniper painted", "a sketch"),
    *_works_sources("music", "a tune Juniper made up", "a lullaby"),
    Source(
        "the title of a serial Juniper writes a part at a time",
        "serials",
        "title",
        at="started_at",
    ),
    Source(
        "the name of a folder Juniper keeps its writing in",
        "folders",
        "name",
        at="made_at",
    ),
    Source(
        "what struck Juniper as it read a few pages of a book",
        "readings",
        "struck",
        at="read_at",
    ),
)
# The kinds of the texts kept elsewhere: in the state, in the diary's files, and in
# what a craft of its own adds.
TOLD_KIND = "a line of what Juniper is told about where it is and what it can do"
FEELINGS_KIND = "how Juniper feels, as it is told"
DIARY_KIND = "an entry in Juniper's diary"
PRACTICE_KIND = "something Juniper can do: practice a craft of its own"
PRACTICING_KIND = "what Juniper is doing while it practices a craft of its own"

# A text, with when it was written and what kind of text it is.
type Written = tuple[datetime, str, str]


class Translations:
    """The translations of what the pages show: what is in `conn`, and in `diary`
    and the activities of the resident's own `crafts`, whichever are given."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        diary: Diary | None = None,
        crafts: Crafts | None = None,
    ) -> None:
        self.conn = conn
        self.diary = diary
        self.crafts = crafts

    def track(self) -> int:
        """Make the triggers that keep the queue of what waits to be translated up
        to date as texts are written, changed and deleted (see SOURCES), in place
        of any made before, and fill the queue afresh from everything, the diary
        included. Returns how many texts wait now."""
        tables = dict.fromkeys(source.table for source in SOURCES)
        with transaction(self.conn):
            drop_made_triggers(self.conn)
            for table in tables:
                sources = [source for source in SOURCES if source.table == table]
                new = f"{table}.rowid = NEW.rowid"
                queue = [source.queue(new) for source in sources]
                self._make_trigger(table, "INSERT", queue)
                self._make_trigger(
                    table, "UPDATE", queue + [source.unqueue(new) for source in sources]
                )
                self._make_trigger(
                    table, "DELETE", [source.unqueue() for source in sources]
                )
            self.conn.execute("DELETE FROM untranslated")
            for source in SOURCES:
                self.conn.execute(source.queue())
            if self.diary is not None:
                self.conn.executemany(
                    f"""
                    INSERT INTO untranslated (source, kind, at)
                    SELECT written.text, ?, ? FROM (SELECT ? AS text) AS written
                    WHERE {WAITS}
                    ON CONFLICT (source, kind) DO UPDATE SET at = max(at, excluded.at)
                    """,
                    [
                        (DIARY_KIND, db_time(entry.at), entry.text)
                        for day in self.diary.days()
                        for entry in self.diary.entries_on(day)
                    ],
                )
        return len(self.waiting(sys.maxsize))

    def _make_trigger(self, table: str, event: str, statements: Sequence[str]) -> None:
        self.conn.execute(
            f"CREATE TRIGGER {MADE_TRIGGERS}{table}_{event.lower()} "
            f"AFTER {event} ON {table} BEGIN {'; '.join(statements)}; END"
        )

    def waiting(self, limit: int) -> list[tuple[str, str]]:
        """What waits to be translated, as (text, kind): not yet in every language
        of the pages, and not failed at MAX_TRIES times; newest first, each text
        once, as many as fit in `limit` characters, but always at least one. Read
        from the queue (see track), with the few texts that are in no table."""
        chosen: list[tuple[str, str]] = []
        seen: set[str] = set()
        size = 0
        queued = self.conn.execute(
            """
            SELECT at, source, kind FROM untranslated
            WHERE source NOT IN (
                SELECT source FROM translation_tries WHERE tries >= ?
            )
            ORDER BY at DESC, rowid
            """,
            (MAX_TRIES,),
        )
        with closing(queued):
            texts = ((parse_db_time(at), text, kind) for at, text, kind in queued)
            for _, text, kind in heapq.merge(
                texts, self._unqueued(), key=lambda w: w[0], reverse=True
            ):
                if text in seen:
                    continue
                seen.add(text)
                if chosen and size + len(text) > limit:
                    break
                chosen.append((text, kind))
                size += len(text)
        return chosen

    def keep(self, translated: Mapping[str, Mapping[str, str]], at: datetime) -> None:
        """Keep each text's translations, by language, all at once."""
        with transaction(self.conn):
            self.conn.executemany(
                "INSERT OR REPLACE INTO translations "
                "(source, language, text, at) VALUES (?, ?, ?, ?)",
                [
                    (source, language, text, db_time(at))
                    for source, languages in translated.items()
                    for language, text in languages.items()
                    if language in LANGUAGES
                ],
            )
            self.conn.executemany(
                "DELETE FROM translation_tries WHERE source = ?",
                [(source,) for source in translated],
            )
            self.conn.executemany(
                f"""
                DELETE FROM untranslated WHERE source = ? AND (
                    SELECT COUNT(*) FROM translations
                    WHERE translations.source = untranslated.source
                ) >= {len(LANGUAGES)}
                """,
                [(source,) for source in translated],
            )

    def failed(self, texts: Iterable[str], at: datetime) -> None:
        """Count one more failed try at each of `texts`."""
        with transaction(self.conn):
            self.conn.executemany(
                """
                INSERT INTO translation_tries (source, tries, last_at)
                VALUES (?, 1, ?)
                ON CONFLICT (source)
                DO UPDATE SET tries = tries + 1, last_at = excluded.last_at
                """,
                [(text, db_time(at)) for text in texts],
            )

    def in_language(self, texts: Sequence[str], language: str) -> dict[str, str]:
        """The translations into `language` there are of `texts`, by text."""
        found: dict[str, str] = {}
        for part in in_parts(texts):
            found |= dict(
                self.conn.execute(
                    f"SELECT source, text FROM translations "
                    f"WHERE language = ? AND source IN ({marks(len(part))})",
                    (language, *part),
                ).fetchall()
            )
        return found

    def keep_told(self, at: datetime, observation: str, feelings: str) -> None:
        """Keep what the mind was told at a turn, and how it was told it feels,
        in place of what it was told before (see told_lines)."""
        save_state(
            self.conn,
            TOLD,
            {"at": db_time(at), "observation": observation, "feelings": feelings},
            at,
        )

    def _unqueued(self) -> list[Written]:
        """The texts the pages show that are in no table, so in no queue, and wait
        to be translated, newest first: what the mind was told at its latest turn,
        the activities of the resident's own crafts, and the diary's entries of its
        newest DIARY_DAYS days."""
        written = told_lines(self.conn)
        if self.diary is not None:
            for day in self.diary.days()[-DIARY_DAYS:]:
                written += [
                    (entry.at, entry.text, DIARY_KIND)
                    for entry in self.diary.entries_on(day)
                ]
        if self.crafts is not None:
            for craft in self.crafts.own():
                activity = practice_activity(craft)
                written.append((craft.asked_at, activity.label, PRACTICE_KIND))
                written.append((craft.asked_at, activity.doing, PRACTICING_KIND))
        settled = self._settled([text for _, text, _ in written])
        return sorted(
            (w for w in written if w[1].strip() and w[1] not in settled),
            key=lambda w: w[0],
            reverse=True,
        )

    def _settled(self, texts: Sequence[str]) -> set[str]:
        """Which of `texts` wait no more: in every language of the pages, or failed
        at MAX_TRIES times."""
        settled: set[str] = set()
        for part in in_parts(texts):
            settled |= {
                row[0]
                for row in self.conn.execute(
                    f"""
                    SELECT source FROM translations WHERE source IN ({marks(len(part))})
                    GROUP BY source HAVING COUNT(*) >= ?
                    UNION
                    SELECT source FROM translation_tries
                    WHERE source IN ({marks(len(part))}) AND tries >= ?
                    """,
                    (*part, len(LANGUAGES), *part, MAX_TRIES),
                )
            }
        return settled


def told_lines(conn: sqlite3.Connection) -> list[Written]:
    """What the mind was told at its latest turn, line by line, and how it was
    told it feels, each with when; nothing before the first turn."""
    told = load_state_value(conn, TOLD)
    if told is None:
        return []
    at = parse_db_time(told["at"])
    lines = [line for line in told["observation"].splitlines() if line.strip()]
    written = [(at, line, TOLD_KIND) for line in lines]
    if told["feelings"]:
        written.append((at, told["feelings"], FEELINGS_KIND))
    return written
