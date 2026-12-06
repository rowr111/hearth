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
with them, the diary's entries, the lines the owner wrote in the identity file, and
the activities of the crafts the resident took up, which are not in the database
as such. A text the translator has failed at MAX_TRIES times is let be: it stays in
its own language.
"""

import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from hearth.languages import LANGUAGES
from hearth.mail.people import KEEPER
from hearth.remembering.diary import Diary
from hearth.resident.crafts import Crafts, practice_activity
from hearth.resident.identity import Identity
from hearth.storage import (
    db_time,
    load_state_value,
    marks,
    parse_db_time,
    save_state,
    transaction,
)

# How many times the translator may fail at a text before it is let be.
MAX_TRIES = 2
# Where the loop keeps what it told the mind at its latest turn.
TOLD = "told"
# When something with no time of its own was written, for ordering: after anything
# with a time, so it is translated first.
SOON = datetime.max.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class Source:
    """Somewhere the pages show texts from: a query giving each text with when it
    was written, as (at, text), and what kind of text it is, for the translator."""

    kind: str
    query: str


def _works_sources(kind: str, made: str, example: str) -> tuple[Source, Source]:
    """The titles and the forms of the works of `kind` (see making.works), each
    `made` ("something Juniper wrote"), with a form it might name (`example`, "a
    poem")."""
    return (
        Source(
            f"the title of {made} of its own",
            f"SELECT made_at, title FROM works WHERE kind = '{kind}'",
        ),
        Source(
            f'the form of {made}, named as in a sentence ("{example}")',
            f"SELECT made_at, form FROM works WHERE kind = '{kind}'",
        ),
    )


# Every text in the database that the pages show.
SOURCES = (
    Source(
        "a line in Juniper's feed of what it did, felt and noticed",
        "SELECT at, text FROM feed",
    ),
    Source(
        "what Juniper considered before it chose", "SELECT at, consider FROM thoughts"
    ),
    Source("why Juniper chose what it did", "SELECT at, because FROM thoughts"),
    # A note only once it has passed its check: one not checked yet goes nowhere.
    # Nor does a letter taken down (hidden), which is never shown again.
    Source(
        "a letter from the Keeper to Juniper",
        "SELECT at, text FROM letters WHERE direction = 'to resident' "
        f"AND person = '{KEEPER}' AND screening = 'passed' AND hidden_at IS NULL",
    ),
    Source(
        "a letter from a friend to Juniper",
        "SELECT at, text FROM letters WHERE direction = 'to resident' "
        f"AND person != '{KEEPER}' AND screening = 'passed' AND hidden_at IS NULL",
    ),
    Source(
        "a letter from Juniper to the Keeper",
        "SELECT at, text FROM letters WHERE direction = 'from resident' "
        f"AND person = '{KEEPER}' AND hidden_at IS NULL",
    ),
    Source(
        "a letter from Juniper to a friend",
        "SELECT at, text FROM letters WHERE direction = 'from resident' "
        f"AND person != '{KEEPER}' AND hidden_at IS NULL",
    ),
    Source("one of Juniper's memories", "SELECT last_at, text FROM memories"),
    Source(
        "the name of something Juniper came across",
        "SELECT at, name FROM finds WHERE made_up = 1",
    ),
    Source(
        'what is wrong with something broken Juniper came across ("two of its ribs '
        'are bent")',
        "SELECT at, wrong FROM finds WHERE wrong IS NOT NULL",
    ),
    Source(
        "the name of a gift visitors may leave for Juniper",
        "SELECT at, name FROM offerings",
    ),
    Source(
        'how a gift visitors may leave for Juniper looks ("a honey cake wrapped in a '
        'fig leaf")',
        "SELECT at, text FROM offerings",
    ),
    Source(
        'what is wrong with something to mend visitors may leave for Juniper ("its '
        'key will not turn")',
        "SELECT at, wrong FROM offerings WHERE wrong IS NOT NULL",
    ),
    Source(
        "the few words Juniper half remembers a memory as",
        "SELECT last_at, gist FROM memories WHERE gist IS NOT NULL",
    ),
    Source(
        "something Juniper has come to believe", "SELECT formed_at, text FROM beliefs"
    ),
    Source(
        "a line Juniper added to its own character sheet",
        "SELECT formed_at, text FROM character_lines",
    ),
    Source(
        "what bore out a line of Juniper's character",
        "SELECT formed_at, evidence FROM character_lines",
    ),
    Source("one of Juniper's views", "SELECT formed_at, text FROM views"),
    Source("what one of Juniper's views is about", "SELECT formed_at, name FROM views"),
    Source(
        "why Juniper changed its view",
        "SELECT COALESCE(ended_at, formed_at), why FROM views WHERE why IS NOT NULL",
    ),
    Source(
        "a project, question or promise on Juniper's mind",
        "SELECT opened_at, text FROM threads",
    ),
    Source(
        "the craft one of Juniper's projects is in",
        "SELECT opened_at, craft FROM threads WHERE craft IS NOT NULL",
    ),
    Source("something Juniper is into", "SELECT formed_at, name FROM interests"),
    Source("a craft Juniper practices", "SELECT last_go_at, craft FROM practice"),
    Source("a craft Juniper asked to learn", "SELECT asked_at, name FROM crafts"),
    Source("why Juniper asked to learn a craft", "SELECT asked_at, reason FROM crafts"),
    Source(
        "what in Juniper's day made it ask to learn a craft",
        "SELECT asked_at, evidence FROM crafts",
    ),
    Source("Juniper's note on a go at a craft", "SELECT at, text FROM practice_notes"),
    Source(
        "something Juniper worked out about a craft",
        "SELECT formed_at, text FROM know_how",
    ),
    Source(
        "what Juniper has settled something about", "SELECT said_at, about FROM settled"
    ),
    Source(
        "something Juniper has settled about itself",
        "SELECT said_at, text FROM settled",
    ),
    Source(
        "Juniper looking back on its day",
        "SELECT at, summary FROM nights WHERE summary != ''",
    ),
    Source(
        "something Juniper pinned on the noticeboard", "SELECT at, text FROM wishes"
    ),
    *_works_sources("writing", "something Juniper wrote", "a poem"),
    Source(
        "something Juniper wrote of its own, in whatever form it chose (keep its "
        "lines and line breaks as they are)",
        "SELECT made_at, body FROM works WHERE kind = 'writing'",
    ),
    *_works_sources("painting", "something Juniper painted", "a sketch"),
    *_works_sources("music", "a tune Juniper made up", "a lullaby"),
    Source(
        "the title of a serial Juniper writes a part at a time",
        "SELECT started_at, title FROM serials",
    ),
    Source(
        "the name of a folder Juniper keeps its writing in",
        "SELECT made_at, name FROM folders",
    ),
    Source(
        "what struck Juniper as it read a few pages of a book",
        "SELECT read_at, struck FROM readings",
    ),
)
# The kinds of the texts kept elsewhere: as JSON or in the state, in the diary's
# files, in the identity file, and in what a craft of its own adds.
NOTES_KIND = "a note Juniper left itself for tomorrow"
TOLD_KIND = "a line of what Juniper is told about where it is and what it can do"
FEELINGS_KIND = "how Juniper feels, as it is told"
DIARY_KIND = "an entry in Juniper's diary"
OWNER_LINE_KIND = "a line the Keeper wrote about who Juniper is"
PRACTICE_KIND = "something Juniper can do: practice a craft of its own"
PRACTICING_KIND = "what Juniper is doing while it practices a craft of its own"

# A text, with when it was written and what kind of text it is.
type Written = tuple[datetime, str, str]


class Translations:
    """The translations of what the pages show: what is in `conn`, and in `diary`,
    the lines of `identity`, and the activities of the resident's own `crafts`,
    whichever are given."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        diary: Diary | None = None,
        identity: Identity | None = None,
        crafts: Crafts | None = None,
    ) -> None:
        self.conn = conn
        self.diary = diary
        self.identity = identity
        self.crafts = crafts

    def waiting(self, limit: int) -> list[tuple[str, str]]:
        """What waits to be translated, as (text, kind): not yet in every language
        of the pages, and not failed at MAX_TRIES times; newest first, each text
        once, as many as fit in `limit` characters, but always at least one."""
        done = {
            row["source"]
            for row in self.conn.execute(
                "SELECT source FROM translations GROUP BY source HAVING COUNT(*) >= ?",
                (len(LANGUAGES),),
            )
        }
        failed = {
            row["source"]
            for row in self.conn.execute(
                "SELECT source FROM translation_tries WHERE tries >= ?", (MAX_TRIES,)
            )
        }
        chosen: list[tuple[str, str]] = []
        seen: set[str] = set()
        size = 0
        for _, text, kind in sorted(
            self._everything(), key=lambda w: w[0], reverse=True
        ):
            if not text.strip() or text in seen or text in done or text in failed:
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
        for start in range(0, len(texts), 500):
            part = list(dict.fromkeys(texts[start : start + 500]))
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

    def _everything(self) -> Iterable[Written]:
        """Every text the pages show, with when it was written and its kind."""
        for source in SOURCES:
            for at, text in self.conn.execute(source.query):
                if text:
                    yield parse_db_time(at), text, source.kind
        for at, notes in self.conn.execute("SELECT at, notes FROM nights"):
            for note in json.loads(notes):
                yield parse_db_time(at), note, NOTES_KIND
        yield from told_lines(self.conn)
        if self.diary is not None:
            for day in self.diary.days():
                for entry in self.diary.entries_on(day):
                    yield entry.at, entry.text, DIARY_KIND
        if self.identity is not None:
            # The owner's lines have no time of their own: they come first.
            for line in self.identity.lines:
                yield SOON, line.text, OWNER_LINE_KIND
        if self.crafts is not None:
            for craft in self.crafts.own():
                activity = practice_activity(craft)
                yield craft.asked_at, activity.label, PRACTICE_KIND
                yield craft.asked_at, activity.doing, PRACTICING_KIND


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
