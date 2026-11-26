"""Juniper's database: SQLite, with a schema version so its structure can change safely.

The version lives in SQLite's own `user_version` header. Each migration moves the
database up one version and runs in a single transaction, so a failed migration leaves
the database as it was. Migrations are only ever added, never edited once real data
depends on them.
"""

import sqlite3
from pathlib import Path

MIGRATIONS: tuple[str, ...] = (
    # Version 1: a small key/value table for facts about the database itself.
    """
    CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) STRICT;
    INSERT INTO meta (key, value)
        VALUES ('created_at', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'));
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
