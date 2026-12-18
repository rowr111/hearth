import sqlite3
import threading
import time
from contextlib import closing, nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import pytest

from hearth import storage
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.storage import StorageError
from hearth.translations import MAX_TRIES, Translations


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
        with pytest.raises(RuntimeError), storage.transaction(conn):
            conn.execute("INSERT INTO meta (key, value) VALUES ('a', '1')")
            raise RuntimeError("something went wrong half way")
        assert (
            conn.execute("SELECT count(*) FROM meta WHERE key = 'a'").fetchone()[0] == 0
        )

        with storage.transaction(conn):
            conn.execute("INSERT INTO meta (key, value) VALUES ('b', '2')")
        assert (
            conn.execute("SELECT value FROM meta WHERE key = 'b'").fetchone()[0] == "2"
        )
    finally:
        conn.close()


def _write(conn: sqlite3.Connection, key: str) -> None:
    conn.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (key,))


def _committed(path: Path) -> set[str]:
    """The keys written to meta that another connection sees: only those committed."""
    raw = sqlite3.connect(path)
    try:
        rows = raw.execute("SELECT key FROM meta WHERE key != 'created_at'")
        return {row[0] for row in rows}
    finally:
        raw.close()


def test_a_transaction_inside_another_goes_in_with_it(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    try:
        with storage.transaction(conn):
            _write(conn, "a")
            with storage.transaction(conn):
                _write(conn, "b")
            # Not committed on its own: nothing is in until the outer one ends.
            assert _committed(path) == set()
        assert _committed(path) == {"a", "b"}
        # And undone with the outer one.
        with pytest.raises(RuntimeError), storage.transaction(conn):
            _write(conn, "c")
            with storage.transaction(conn):
                _write(conn, "d")
            raise RuntimeError("something went wrong after")
        assert _committed(path) == {"a", "b"}
    finally:
        conn.close()


def test_a_failed_transaction_inside_another_is_undone_alone(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    try:
        with storage.transaction(conn):
            _write(conn, "a")
            with pytest.raises(RuntimeError), storage.transaction(conn):
                _write(conn, "b")
                raise RuntimeError("something went wrong half way")
            _write(conn, "c")
        assert _committed(path) == {"a", "c"}
        # Out of its transactions, the connection's next one commits on its own.
        with storage.transaction(conn):
            _write(conn, "d")
        assert _committed(path) == {"a", "c", "d"}
    finally:
        conn.close()


def test_a_write_waits_its_turn_behind_another_connection_s(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    storage.connect(path).close()
    holding, held_for = threading.Event(), 0.3

    def write_slowly():
        other = storage.connect(path)
        try:
            with storage.transaction(other):
                _write(other, "first")
                holding.set()
                time.sleep(held_for)
        finally:
            other.close()

    writer = threading.Thread(target=write_slowly)
    writer.start()
    holding.wait()
    conn = storage.connect(path)
    try:
        started = time.monotonic()
        with storage.transaction(conn):
            # Its read waits for the other's write, so it still holds when it writes.
            first = "SELECT count(*) FROM meta WHERE key = 'first'"
            seen = conn.execute(first).fetchone()[0]
            _write(conn, "second")
        assert time.monotonic() - started >= held_for / 2
        assert seen == 1
    finally:
        conn.close()
        writer.join()
    assert _committed(path) == {"first", "second"}


def test_a_read_sees_what_another_connection_committed_at_once(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    other = storage.connect(path)
    try:
        count = "SELECT count(*) FROM meta WHERE key != 'created_at'"
        assert conn.execute(count).fetchone()[0] == 0
        with storage.transaction(other):
            _write(other, "a")
        assert conn.execute(count).fetchone()[0] == 1
    finally:
        other.close()
        conn.close()


@pytest.mark.parametrize("inside", [False, True])
def test_a_transaction_sqlite_undid_itself_leaves_the_connection_working(
    tmp_path, inside
):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    try:
        # An outside ROLLBACK undoes it all, as SQLite itself does on a full disk.
        with pytest.raises(RuntimeError), storage.transaction(conn):
            _write(conn, "a")
            with storage.transaction(conn) if inside else nullcontext():
                _write(conn, "b")
                conn.execute("ROLLBACK")
                raise RuntimeError("the disk is full")
        with storage.transaction(conn):
            _write(conn, "c")
        assert _committed(path) == {"c"}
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


def test_a_copy_is_kept_before_an_upgrade(tmp_path, monkeypatch):
    path = tmp_path / "hearth.sqlite3"
    backups = tmp_path / "backups"
    with closing(storage.connect(path, backups=backups)) as conn:
        conn.execute("INSERT INTO meta (key, value) VALUES ('kept', 'yes')")
    version_before = storage.SCHEMA_VERSION

    added = "CREATE TABLE added (x INTEGER)"
    monkeypatch.setattr(storage, "MIGRATIONS", (*storage.MIGRATIONS, added))
    monkeypatch.setattr(storage, "SCHEMA_VERSION", version_before + 1)
    storage.connect(path, backups=backups).close()

    [kept] = backups.glob(f"version-{version_before}-before-upgrade-*.sqlite3")
    with closing(sqlite3.connect(kept)) as copy:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == version_before
        tables = {row[0] for row in copy.execute("SELECT name FROM sqlite_master")}
        assert "added" not in tables
        row = copy.execute("SELECT value FROM meta WHERE key = 'kept'").fetchone()
        assert row == ("yes",)


def test_a_new_database_keeps_no_copy(tmp_path):
    backups = tmp_path / "backups"

    storage.connect(tmp_path / "hearth.sqlite3", backups=backups).close()

    assert not backups.exists()


def test_a_copy_leaves_out_notes_still_waiting_to_be_checked(tmp_path, conn):
    at = datetime(2026, 12, 7, 9, tzinfo=UTC)
    letters = Letters(conn)
    letters.leave("mossy", at, "Meet me by the pond, by the old mill. " * 10)
    letters.leave(KEEPER, at, "Good morning.")
    copy = tmp_path / "copy.sqlite3"

    storage.copy_database(conn, copy)

    with closing(sqlite3.connect(copy)) as copied:
        assert [row[0] for row in copied.execute("SELECT text FROM letters")] == [
            "Good morning."
        ]
    assert b"by the pond" not in copy.read_bytes()


def test_a_discarded_note_leaves_nothing_of_it_in_a_copy(tmp_path, conn):
    at = datetime(2026, 12, 7, 9, tzinfo=UTC)
    letters = Letters(conn)
    # Long enough that some of it would still show in the file, unless written over.
    note = letters.leave("mossy", at, "I live at 12 Pond Lane, by the old mill. " * 10)
    letters.screened(note, False, at)
    copy = tmp_path / "copy.sqlite3"

    storage.copy_database(conn, copy)

    assert b"12 Pond Lane" not in copy.read_bytes()


def test_an_upgrade_can_rebuild_a_table_others_refer_to(tmp_path, monkeypatch):
    path = tmp_path / "hearth.sqlite3"
    with closing(storage.connect(path)) as conn:
        conn.execute(
            "INSERT INTO owner_devices (name, code, made_at) VALUES ('phone', 'c', 'then')"
        )
        conn.execute(
            "INSERT INTO device_nonces (device, nonce, signed_at) VALUES (1, 'n', 'then')"
        )
        [made] = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'owner_devices'"
        ).fetchone()
    # SQLite's way to change a table: make it anew, copy, drop the old, rename. Its
    # devices' one-time numbers refer to it, ON DELETE CASCADE.
    rebuild = (
        f"{made.replace('owner_devices', 'new_owner_devices', 1)};"
        "INSERT INTO new_owner_devices SELECT * FROM owner_devices;"
        "DROP TABLE owner_devices;"
        "ALTER TABLE new_owner_devices RENAME TO owner_devices;"
    )
    version_before = storage.SCHEMA_VERSION
    monkeypatch.setattr(storage, "MIGRATIONS", (*storage.MIGRATIONS, rebuild))
    monkeypatch.setattr(storage, "SCHEMA_VERSION", version_before + 1)

    with closing(storage.connect(path)) as conn:
        assert storage.schema_version(conn) == version_before + 1
        assert [row[0] for row in conn.execute("SELECT name FROM owner_devices")] == [
            "phone"
        ]
        assert [row[0] for row in conn.execute("SELECT nonce FROM device_nonces")] == [
            "n"
        ]
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_an_upgrade_drops_the_triggers_made_at_a_start_first(tmp_path, monkeypatch):
    path = tmp_path / "hearth.sqlite3"
    made = f"{storage.MADE_TRIGGERS}wishes_insert"
    with closing(storage.connect(path)) as conn:
        conn.execute(
            f"CREATE TRIGGER {made} AFTER INSERT ON wishes BEGIN SELECT NEW.text; END"
        )
    # SQLite will not drop a column a trigger reads.
    dropping = "ALTER TABLE wishes DROP COLUMN text"
    version_before = storage.SCHEMA_VERSION
    monkeypatch.setattr(storage, "MIGRATIONS", (*storage.MIGRATIONS, dropping))
    monkeypatch.setattr(storage, "SCHEMA_VERSION", version_before + 1)

    with closing(storage.connect(path)) as conn:
        assert storage.schema_version(conn) == version_before + 1
        triggers = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall()
        assert triggers == []


def test_an_upgrade_that_would_leave_a_row_referring_to_none_is_refused(
    tmp_path, monkeypatch
):
    path = tmp_path / "hearth.sqlite3"
    storage.connect(path).close()
    version_before = storage.SCHEMA_VERSION

    to_none = (
        "INSERT INTO device_nonces (device, nonce, signed_at) VALUES (9, 'n', 't')"
    )
    monkeypatch.setattr(storage, "MIGRATIONS", (*storage.MIGRATIONS, to_none))
    monkeypatch.setattr(storage, "SCHEMA_VERSION", version_before + 1)
    with pytest.raises(StorageError, match="rows in device_nonces referring to rows"):
        storage.connect(path)

    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == version_before
        assert raw.execute("SELECT count(*) FROM device_nonces").fetchone()[0] == 0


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


def test_version_two_puts_the_letters_from_before_in_conversations(
    tmp_path, monkeypatch
):
    path = tmp_path / "hearth.sqlite3"
    at = "2026-11-27T09:00:00+00:00"
    # Each letter: who, which way, the note it answered, and the pin it answered.
    letters = [
        (KEEPER, "to resident", None, None),  # 1, answered with 2 by 3
        (KEEPER, "to resident", None, None),  # 2
        (KEEPER, "from resident", 2, None),  # 3
        ("friend", "to resident", None, 1),  # 4, a pin's answer, not answered yet
        ("friend", "to resident", None, None),  # 5, not answered yet
        ("friend", "to resident", None, None),  # 6, not answered yet
        (KEEPER, "to resident", None, None),  # 7, answered by 8
        (KEEPER, "from resident", 7, None),  # 8
    ]
    with monkeypatch.context() as before:
        before.setattr(storage, "MIGRATIONS", storage.MIGRATIONS[:1])
        before.setattr(storage, "SCHEMA_VERSION", 1)
        with closing(storage.connect(path)) as conn:
            conn.execute(
                "INSERT INTO wishes (at, kind, text) VALUES (?, 'wish', 'a pond')",
                (at,),
            )
            for person, direction, in_reply_to, about_wish in letters:
                conn.execute(
                    "INSERT INTO letters (at, person, direction, text, in_reply_to, "
                    "about_wish, screening) VALUES (?, ?, ?, 'Hi.', ?, ?, ?)",
                    (
                        at,
                        person,
                        direction,
                        in_reply_to,
                        about_wish,
                        "passed" if direction == "to resident" else None,
                    ),
                )
            conn.executemany(
                "UPDATE letters SET answered_by = ? WHERE id = ?",
                [(3, 1), (3, 2), (8, 7)],
            )

    with closing(storage.connect(path)) as conn:
        rows = conn.execute("SELECT id, conversation FROM letters ORDER BY id")
        assert [row["conversation"] for row in rows] == [1, 1, 1, 4, 5, 5, 7, 7]


def test_version_three_finds_what_was_done_before_by_its_own_index(
    tmp_path, monkeypatch
):
    path = tmp_path / "hearth.sqlite3"
    with monkeypatch.context() as before:
        before.setattr(storage, "MIGRATIONS", storage.MIGRATIONS[:2])
        before.setattr(storage, "SCHEMA_VERSION", 2)
        with closing(storage.connect(path)) as conn:
            conn.execute(
                "INSERT INTO feed (at, kind, text) VALUES (?, 'did', 'mended a kite')",
                ("2026-11-27T09:00:00+00:00",),
            )

    with closing(storage.connect(path)) as conn:
        assert storage.schema_version(conn) == storage.SCHEMA_VERSION
        [line] = conn.execute("SELECT kind, text FROM feed").fetchall()
        assert tuple(line) == ("did", "mended a kite")
        plan = conn.execute(
            "EXPLAIN QUERY PLAN "
            "SELECT EXISTS (SELECT 1 FROM feed WHERE kind = 'did' AND text = ?)",
            ("mended a kite",),
        ).fetchall()
        assert any("feed_done" in row["detail"] for row in plan)


def test_version_four_tries_each_text_given_up_on_again(tmp_path, monkeypatch):
    path = tmp_path / "hearth.sqlite3"
    at = "2026-12-17T10:00:00+00:00"
    with monkeypatch.context() as before:
        before.setattr(storage, "MIGRATIONS", storage.MIGRATIONS[:3])
        before.setattr(storage, "SCHEMA_VERSION", 3)
        with closing(storage.connect(path)) as conn:
            conn.execute(
                "INSERT INTO untranslated (source, kind, at) "
                "VALUES ('Hi.', 'a note', ?)",
                (at,),
            )
            conn.execute(
                "INSERT INTO translation_tries (source, tries, last_at) "
                "VALUES ('Hi.', ?, ?)",
                (MAX_TRIES, at),
            )
            assert Translations(conn).waiting(100) == []

    with closing(storage.connect(path)) as conn:
        assert Translations(conn).waiting(100) == [("Hi.", "a note")]


def test_whether_any_rows_are_as_asked_and_how_many(conn):
    for at, kind in [
        ("2026-11-27", "did"),
        ("2026-11-28", "did"),
        ("2026-11-28", "felt"),
    ]:
        conn.execute("INSERT INTO feed (at, kind, text) VALUES (?, ?, 'x')", (at, kind))
    assert storage.exists(conn, "feed", "kind = ?", ("felt",))
    assert not storage.exists(conn, "feed", "kind = 'noticed'")
    assert (
        storage.how_many(conn, "feed", "kind = 'did' AND at >= ?", ("2026-11-28",)) == 1
    )
    assert storage.how_many(conn, "feed", "kind = 'noticed'") == 0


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


def test_values_for_an_in_list_come_in_parts_each_without_repeats():
    values = [*range(storage.IN_PART), 7, 7, storage.IN_PART]
    parts = list(storage.in_parts(values))
    assert parts == [list(range(storage.IN_PART)), [7, storage.IN_PART]]
    assert list(storage.in_parts([])) == []


def test_state_values_are_saved_and_replaced(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    moment = datetime(2026, 11, 27, 9, tzinfo=UTC)
    try:
        assert storage.load_state_value(conn, "thing") is None
        storage.save_state(conn, "thing", {"a": 1}, moment)
        assert storage.load_state_value(conn, "thing") == {"a": 1}
        storage.save_state(conn, "thing", [2, 3], moment)
        assert storage.load_state_value(conn, "thing") == [2, 3]
        assert conn.execute("SELECT count(*) FROM state").fetchone()[0] == 1
        # Saved alone, it is committed: another connection sees it.
        other = storage.connect(tmp_path / "hearth.sqlite3")
        try:
            assert storage.load_state_value(other, "thing") == [2, 3]
        finally:
            other.close()
    finally:
        conn.close()


def test_state_saved_inside_a_failed_transaction_is_not_kept(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    moment = datetime(2026, 11, 27, 9, tzinfo=UTC)
    try:
        with pytest.raises(RuntimeError), storage.transaction(conn):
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


type Shade = Literal["light", "dark"]


@dataclass(frozen=True)
class Kept:
    id: int
    shade: Shade
    note: str | None
    at: datetime
    seen_at: datetime | None
    day: date
    shown: bool
    tags: tuple[str, ...]


@dataclass(frozen=True)
class Grouped:
    name: str
    parts: tuple[int, ...]


def _row(sql: str) -> sqlite3.Row:
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(sql).fetchone()


def test_a_row_is_read_into_a_dataclass_by_each_field_s_type():
    row = _row(
        "SELECT 3 AS id, 'dark' AS shade, NULL AS note,"
        " '2026-12-17T09:00:00+00:00' AS at, NULL AS seen_at, '2026-12-17' AS day,"
        """ 1 AS shown, '["a", "b"]' AS tags"""
    )
    kept = storage.from_row(Kept, row)
    morning = datetime(2026, 12, 17, 9, tzinfo=UTC)
    assert kept == Kept(
        3, "dark", None, morning, None, date(2026, 12, 17), True, ("a", "b")
    )
    assert kept.shown is True


def test_a_field_not_stored_as_it_is_must_be_given():
    row = _row("SELECT 'x' AS name, '[1, 2]' AS parts")
    with pytest.raises(TypeError):
        storage.from_row(Grouped, row)
    assert storage.from_row(Grouped, row, parts=(1, 2)).parts == (1, 2)


def test_columns_names_a_column_for_each_field():
    assert storage.columns(Grouped) == "name, parts"
    assert storage.columns(Grouped, of="g", leave_out={"parts"}) == "g.name"
    assert storage.columns(Grouped, renamed={"name": "title"}) == "title AS name, parts"


def test_a_row_added_comes_back_as_stored():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE kept (id INTEGER PRIMARY KEY, shade TEXT, note TEXT,"
            " at TEXT, seen_at TEXT, day TEXT, shown INTEGER, tags TEXT)"
        )
        morning = datetime(2026, 12, 17, 9, 0, 0, 500, tzinfo=UTC)
        values = {
            "shade": "light",
            "at": storage.db_time(morning),
            "day": "2026-12-17",
            "shown": 0,
            "tags": '["a"]',
        }
        kept = storage.insert(conn, "kept", Kept, values)
    assert kept == Kept(
        1,
        "light",
        None,
        morning.replace(microsecond=0),
        None,
        date(2026, 12, 17),
        False,
        ("a",),
    )
