import sqlite3
from datetime import UTC, datetime, timedelta, timezone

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


def test_version_one_has_every_table(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {"meta", "state", "feed", "memories"} <= tables
    finally:
        conn.close()


def test_times_are_stored_in_one_sortable_format():
    moment = datetime(
        2026, 11, 27, 9, 30, 15, 123456, tzinfo=timezone(timedelta(hours=-8))
    )
    text = storage.db_time(moment)
    assert text == "2026-11-27T17:30:15+00:00"
    assert storage.parse_db_time(text) == moment.replace(microsecond=0).astimezone(UTC)
    with pytest.raises(ValueError):
        storage.db_time(datetime(2026, 11, 27, 9))


def test_a_time_that_may_be_missing_is_read_as_none_when_it_is():
    assert storage.parse_db_time_or_none(None) is None
    text = "2026-11-27T17:30:15+00:00"
    assert storage.parse_db_time_or_none(text) == storage.parse_db_time(text)


def test_state_values_are_saved_and_replaced(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    moment = datetime(2026, 11, 27, 9, tzinfo=UTC)
    try:
        assert storage.load_state_value(conn, "thing") is None
        with conn:
            storage.save_state(conn, "thing", {"a": 1}, moment)
        assert storage.load_state_value(conn, "thing") == {"a": 1}
        with conn:
            storage.save_state(conn, "thing", [2, 3], moment)
        assert storage.load_state_value(conn, "thing") == [2, 3]
        assert conn.execute("SELECT count(*) FROM state").fetchone()[0] == 1
    finally:
        conn.close()


def test_state_saved_inside_a_failed_transaction_is_not_kept(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    moment = datetime(2026, 11, 27, 9, tzinfo=UTC)
    try:
        with pytest.raises(RuntimeError), conn:
            storage.save_state(conn, "thing", "half saved", moment)
            raise RuntimeError("something went wrong")
        assert storage.load_state_value(conn, "thing") is None
    finally:
        conn.close()


def test_a_database_missing_tables_is_refused_with_a_plain_message(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    raw.execute(f"PRAGMA user_version = {storage.SCHEMA_VERSION}")
    raw.commit()
    raw.close()
    with pytest.raises(StorageError, match="missing tables") as refused:
        storage.connect(path)
    assert "measurements" in str(refused.value)


def test_every_table_is_known():
    assert {"meta", "state", "feed", "memories", "letters", "wishes"} <= storage.TABLES
    assert "people" in storage.TABLES
    assert {"measurements", "beliefs"} <= storage.TABLES
