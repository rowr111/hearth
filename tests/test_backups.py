"""Tests for the daily backups of the data folder (see backups)."""

import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

from hearth.backups import KEEP_DAYS, Backups
from hearth.config import DataPaths


def _noon(day: int) -> datetime:
    """Noon on a day of December 2026, in this machine's time zone."""
    return datetime(2026, 12, day, 12).astimezone()


def _kept(database) -> str:
    """What the test kept in a database, as it is there."""
    with closing(sqlite3.connect(database)) as copy:
        return copy.execute("SELECT value FROM meta WHERE key = 'kept'").fetchone()[0]


def _data(tmp_path, conn) -> DataPaths:
    """A data folder around the database `conn` is open on, with something in its
    database and in each of its folders."""
    paths = DataPaths(tmp_path)
    conn.execute("INSERT INTO meta (key, value) VALUES ('kept', 'yes')")
    for folder, name in (
        (paths.identity, "juniper.toml"),
        (paths.diary, "day-1.md"),
        (paths.paintings, "a-painting.png"),
        (paths.books, "a-book.txt"),
    ):
        folder.mkdir(parents=True)
        (folder / name).write_text(name)
    return paths


def test_a_backup_has_the_database_and_the_folders_it_lives_in(tmp_path, conn):
    paths = _data(tmp_path, conn)

    folder = Backups(paths).back_up_if_due(conn, _noon(7))

    assert folder == paths.backups / "2026-12-07"
    assert _kept(folder / "hearth.sqlite3") == "yes"
    assert (folder / "identity" / "juniper.toml").read_text() == "juniper.toml"
    assert (folder / "diary" / "day-1.md").read_text() == "day-1.md"
    assert (folder / "works" / "paintings" / "a-painting.png").exists()
    # The books can be fetched again.
    assert not (folder / "books").exists()


def test_it_backs_up_once_a_real_day(tmp_path, conn):
    paths = _data(tmp_path, conn)
    backups = Backups(paths)

    assert backups.back_up_if_due(conn, _noon(7)) is not None
    assert backups.back_up_if_due(conn, _noon(7) + timedelta(hours=11)) is None
    assert backups.back_up_if_due(conn, _noon(8)) == paths.backups / "2026-12-08"


def test_a_restart_on_the_same_day_does_not_back_up_again(tmp_path, conn):
    paths = _data(tmp_path, conn)
    Backups(paths).back_up_if_due(conn, _noon(7))
    conn.execute("UPDATE meta SET value = 'changed' WHERE key = 'kept'")

    assert Backups(paths).back_up_if_due(conn, _noon(7) + timedelta(hours=2)) is None
    assert _kept(paths.backups / "2026-12-07" / "hearth.sqlite3") == "yes"


def test_only_the_newest_days_are_kept_and_nothing_else_is_touched(tmp_path, conn):
    paths = _data(tmp_path, conn)
    paths.backups.mkdir()
    before_upgrade = paths.backups / "version-1-before-upgrade-2026-11-01.sqlite3"
    before_upgrade.write_bytes(b"")
    of_the_owner = paths.backups / "kept by hand"
    of_the_owner.mkdir()
    backups = Backups(paths)

    for day in range(1, 11):
        backups.back_up_if_due(conn, _noon(day))

    days = sorted(f.name for f in paths.backups.iterdir() if f.name.startswith("2026"))
    assert days == [f"2026-12-{day:02}" for day in range(11 - KEEP_DAYS, 11)]
    assert before_upgrade.exists()
    assert of_the_owner.exists()


def test_a_backup_that_fails_leaves_nothing_and_is_logged(
    tmp_path, conn, monkeypatch, caplog
):
    paths = _data(tmp_path, conn)

    def fails(conn, to):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("hearth.backups.copy_database", fails)
    caplog.set_level(logging.WARNING, logger="hearth.backups")

    assert Backups(paths).back_up_if_due(conn, _noon(7)) is None
    assert not (paths.backups / "2026-12-07").exists()
    assert "Could not back up the data: disk I/O error" in caplog.text
