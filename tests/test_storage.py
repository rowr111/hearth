import sqlite3
from datetime import datetime

import pytest

from hearth import storage
from hearth.storage import StorageError


def test_new_database_is_at_the_latest_version(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    try:
        assert storage.schema_version(conn) == storage.SCHEMA_VERSION
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        row = conn.execute("SELECT value FROM meta WHERE key = 'created_at'").fetchone()
        assert datetime.fromisoformat(row["value"]).tzinfo is not None
    finally:
        conn.close()


def test_reopening_does_not_run_migrations_again(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    first = storage.connect(path)
    created = first.execute("SELECT value FROM meta").fetchall()
    first.close()

    second = storage.connect(path)
    try:
        assert second.execute("SELECT value FROM meta").fetchall() == created
    finally:
        second.close()


def test_writes_commit_together(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    try:
        with pytest.raises(RuntimeError), conn:
            conn.execute("INSERT INTO meta (key, value) VALUES ('a', '1')")
            raise RuntimeError("something went wrong half way")
        assert (
            conn.execute("SELECT count(*) FROM meta WHERE key = 'a'").fetchone()[0] == 0
        )

        with conn:
            conn.execute("INSERT INTO meta (key, value) VALUES ('b', '2')")
        assert (
            conn.execute("SELECT value FROM meta WHERE key = 'b'").fetchone()[0] == "2"
        )
    finally:
        conn.close()


def test_newer_database_is_refused(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    raw = sqlite3.connect(path)
    raw.execute(f"PRAGMA user_version = {storage.SCHEMA_VERSION + 1}")
    raw.close()

    with pytest.raises(StorageError, match="Update hearth"):
        storage.connect(path)


def test_failed_migration_leaves_the_database_as_it_was(tmp_path, monkeypatch):
    path = tmp_path / "hearth.sqlite3"
    storage.connect(path).close()
    version_before = storage.SCHEMA_VERSION

    broken = "CREATE TABLE half_done (x INTEGER); CREATE TABLE broken (;"
    monkeypatch.setattr(storage, "MIGRATIONS", (*storage.MIGRATIONS, broken))
    monkeypatch.setattr(storage, "SCHEMA_VERSION", version_before + 1)
    with pytest.raises(StorageError, match="schema version"):
        storage.connect(path)

    raw = sqlite3.connect(path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == version_before
        tables = {row[0] for row in raw.execute("SELECT name FROM sqlite_master")}
        assert "half_done" not in tables
    finally:
        raw.close()
