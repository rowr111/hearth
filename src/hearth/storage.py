"""Juniper's database: SQLite, with a schema version so its structure can change safely.

The version lives in SQLite's own `user_version` header. Each migration moves the
database up one version and runs in a single transaction, so a failed migration leaves
the database as it was. Migrations are only ever added, never edited once real data
depends on them.
"""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MIGRATIONS: tuple[str, ...] = (
    # Version 1: a small key/value table for facts about the database itself,
    # the resident's current state, the live feed and short-term memories,
    # and letters.
    """
    CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) STRICT;
    INSERT INTO meta (key, value)
        VALUES ('created_at', strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'));

    -- The resident's current state (such as the world and its needs) as JSON, saved
    -- as it changes so everything carries on after a restart.
    CREATE TABLE state (
        name TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ) STRICT;

    -- Everything that happens: what the resident did, noticed and felt.
    CREATE TABLE feed (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('did', 'noticed', 'felt')),
        text TEXT NOT NULL
    ) STRICT;
    CREATE INDEX feed_by_time ON feed (at);

    -- Short-term memories. Strength fades from touched_at (when it was made or last
    -- recalled); `place` is the internal key of where it happened, used as a cue for
    -- recall and never shown.
    -- `person` is the internal key of who a memory is about, if anyone, also a cue
    -- for recall and never shown.
    CREATE TABLE memories (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        place TEXT NOT NULL,
        person TEXT,
        text TEXT NOT NULL,
        strength REAL NOT NULL CHECK (strength BETWEEN 0 AND 1),
        touched_at TEXT NOT NULL,
        recalled_at TEXT,
        recalls INTEGER NOT NULL DEFAULT 0
    ) STRICT;
    CREATE INDEX memories_by_place ON memories (place, touched_at);
    CREATE INDEX memories_by_person ON memories (person, touched_at);

    -- Letters between people and the resident: notes left for it, and its replies.
    -- `person` is an internal key such as 'keeper', never shown.
    CREATE TABLE letters (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        person TEXT NOT NULL,
        direction TEXT NOT NULL CHECK (direction IN ('to resident', 'from resident')),
        text TEXT NOT NULL,
        in_reply_to INTEGER REFERENCES letters (id),
        read_at TEXT,
        answered_at TEXT
    ) STRICT;
    CREATE INDEX letters_by_person ON letters (person, at);
    """,
)

SCHEMA_VERSION = len(MIGRATIONS)


class StorageError(Exception):
    """The database cannot be opened or brought up to date."""


def connect(path: Path) -> sqlite3.Connection:
    """Open the database, creating it and bringing its schema up to date if needed.

    The connection is returned in normal transaction mode: use `with conn:` around
    writes, so they commit together or not at all.
    """
    conn = sqlite3.connect(path, autocommit=True)
    try:
        # These settings cannot change inside a transaction, so they come first.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        _migrate(conn)
    except BaseException:
        conn.close()
        raise
    conn.row_factory = sqlite3.Row
    conn.autocommit = False
    return conn


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def db_time(moment: datetime) -> str:
    """A moment as stored in the database: UTC, ISO 8601, to the second.

    Every stored time uses this one format, so times sort correctly as text.
    """
    if moment.tzinfo is None:
        raise ValueError("only aware datetimes can be stored")
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def parse_db_time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def save_state(conn: sqlite3.Connection, name: str, value: Any, at: datetime) -> None:
    """Save one named piece of the resident's state as JSON, replacing what was there.

    It does not commit: wrap calls in `with conn:` so related pieces save together.
    """
    conn.execute(
        """
        INSERT INTO state (name, value, updated_at) VALUES (?, ?, ?)
        ON CONFLICT (name) DO UPDATE
        SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (name, json.dumps(value), db_time(at)),
    )


def load_state_value(conn: sqlite3.Connection, name: str) -> Any | None:
    """One named piece of the resident's state, or None if it was never saved."""
    row = conn.execute("SELECT value FROM state WHERE name = ?", (name,)).fetchone()
    return json.loads(row[0]) if row is not None else None


def _migrate(conn: sqlite3.Connection) -> None:
    current = schema_version(conn)
    if current > SCHEMA_VERSION:
        raise StorageError(
            f"The database is at schema version {current}, but this version of hearth "
            f"only knows up to {SCHEMA_VERSION}. Update hearth before opening it."
        )
    for version in range(current + 1, SCHEMA_VERSION + 1):
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.executescript(MIGRATIONS[version - 1])
            conn.execute(f"PRAGMA user_version = {version}")
            conn.execute("COMMIT")
        except sqlite3.Error as error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise StorageError(
                f"Could not update the database to schema version {version}: {error}"
            ) from error
