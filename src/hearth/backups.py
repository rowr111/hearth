"""Backups of what Juniper's life has written in the data folder.

Once a real day, at the loop's first tick of the day (so at once if hearth was off
at midnight), the database is copied, with SQLite's own backup, which is safe while
hearth runs, and so are the folders written as it lives: its diary, its works and
the identity file. Each day's copies go in a folder of their own in the backups
folder, named for the day, and only the newest KEEP_DAYS are kept. The books, which
can be fetched again, the logs, the front door run on this machine, and its secret,
which can be made again, are not copied. A backup that cannot be made is logged and
let be until the next day: it never stops the loop.

The database is also copied before it is brought up to a new version (see storage),
and those copies are kept for good. To restore, stop hearth and copy a day's files
back over the data folder's own (see the README).
"""

import logging
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path

from hearth.config import DataPaths
from hearth.storage import copy_database
from hearth.town.clock import to_local

log = logging.getLogger(__name__)

# How many days' backups are kept.
KEEP_DAYS = 7


class Backups:
    def __init__(self, paths: DataPaths) -> None:
        """Backups of what is in the data folder at `paths`, into its backups
        folder."""
        self.paths = paths
        # The real day a backup was last seen to be made for.
        self._backed_up_on: date | None = None

    def back_up_if_due(self, conn: sqlite3.Connection, now: datetime) -> Path | None:
        """Back up the database `conn` is open on, and the folders, once a real day
        (`now` is real time), unless that day's backup is there already; then keep
        only the newest KEEP_DAYS. Returns the day's folder if it was made now."""
        today = to_local(now).date()
        if self._backed_up_on == today:
            return None
        self._backed_up_on = today
        folder = self.paths.backups / today.isoformat()
        if folder.exists():
            return None
        try:
            self._back_up(conn, folder)
            self._keep_newest()
        except (OSError, sqlite3.Error) as error:
            shutil.rmtree(folder, ignore_errors=True)
            log.warning("Could not back up the data: %s", error)
            return None
        log.info("Backed up the data to %s.", folder)
        return folder

    def _back_up(self, conn: sqlite3.Connection, folder: Path) -> None:
        """Copy the database and the folders written as it lives into `folder`."""
        folder.mkdir(parents=True)
        copy_database(conn, folder / self.paths.database.name)
        for source in (self.paths.identity, self.paths.diary, self.paths.works):
            if source.exists():
                shutil.copytree(source, folder / source.name)

    def _keep_newest(self) -> None:
        """Delete all but the newest KEEP_DAYS days' backups, leaving anything else
        in the backups folder, such as the copies kept before upgrades, alone."""
        days = sorted(
            folder
            for folder in self.paths.backups.iterdir()
            if folder.is_dir() and _is_day(folder.name)
        )
        for old in days[:-KEEP_DAYS]:
            shutil.rmtree(old)


def _is_day(name: str) -> bool:
    """Whether `name` is a day, as a day's backup folder is named."""
    try:
        date.fromisoformat(name)
    except ValueError:
        return False
    return True
