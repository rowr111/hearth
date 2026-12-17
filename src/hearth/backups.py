"""Daily backups of the data folder: the database, by SQLite's own backup (safe
while hearth runs; notes still waiting to be checked are left out, as one may yet
be discarded), and the diary, works and identity. Each day's goes in a folder named
for the day, made under PARTIAL until whole, and the newest KEEP_DAYS are kept. A
backup that fails is logged and tried the next day, never stopping the loop; the
copies made before an upgrade are kept for good.
"""

import logging
import os
import shutil
import sqlite3
import stat
from collections.abc import Callable
from contextlib import suppress
from datetime import date, datetime
from pathlib import Path

from hearth.config import DataPaths
from hearth.storage import copy_database
from hearth.town.clock import to_local

log = logging.getLogger(__name__)

# How many days' backups are kept.
KEEP_DAYS = 7
# What ends the name of a day's backup while it is being made.
PARTIAL = ".partial"


class Backups:
    def __init__(self, paths: DataPaths) -> None:
        """Backups of the data folder at `paths`, into its backups folder."""
        self.paths = paths
        # The real day a backup was last seen to be made for.
        self._backed_up_on: date | None = None

    def back_up_if_due(self, conn: sqlite3.Connection, now: datetime) -> Path | None:
        """Back up once a real day, unless there is one already, keeping the newest
        KEEP_DAYS: the day's folder, if made now."""
        today = to_local(now).date()
        if self._backed_up_on == today:
            return None
        self._backed_up_on = today
        folder = self.paths.backups / today.isoformat()
        if folder.exists():
            return None
        try:
            self._back_up(conn, folder)
        except (OSError, sqlite3.Error) as error:
            log.warning("Could not back up the data: %s", error)
            return None
        log.info("Backed up the data to %s.", folder)
        self._keep_newest()
        return folder

    def _back_up(self, conn: sqlite3.Connection, folder: Path) -> None:
        """Copy into `folder` under PARTIAL, naming it `folder` once whole; what is
        left of an unfinished backup goes first."""
        self.paths.backups.mkdir(parents=True, exist_ok=True)
        for left in self.paths.backups.glob(f"*{PARTIAL}"):
            _remove(left)
        making = folder.with_name(folder.name + PARTIAL)
        try:
            making.mkdir()
            copy_database(conn, making / self.paths.database.name)
            for source in (self.paths.identity, self.paths.diary, self.paths.works):
                if source.exists():
                    shutil.copytree(source, making / source.name)
            making.rename(folder)
        except BaseException:
            with suppress(OSError):
                _remove(making)
            raise

    def _keep_newest(self) -> None:
        """Delete all but the newest KEEP_DAYS day folders, leaving the rest alone."""
        days = sorted(
            folder
            for folder in self.paths.backups.iterdir()
            if folder.is_dir() and _is_day(folder.name)
        )
        for old in days[:-KEEP_DAYS]:
            try:
                _remove(old)
            except OSError as error:
                log.warning("Could not delete an old backup, %s: %s", old.name, error)


def _remove(folder: Path) -> None:
    """Delete `folder` and everything in it, read-only copies too."""
    shutil.rmtree(folder, onexc=_clear_read_only)


def _clear_read_only(
    function: Callable[[str], object], path: str, _: BaseException
) -> None:
    """Clear the read-only flag that stopped rmtree deleting `path`, and retry."""
    os.chmod(path, stat.S_IWRITE)
    function(path)


def _is_day(name: str) -> bool:
    """Whether `name` is a day, as a day's backup folder is named."""
    try:
        date.fromisoformat(name)
    except ValueError:
        return False
    return True
