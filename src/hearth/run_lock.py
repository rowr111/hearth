"""Only one hearth runs on a data folder at a time: it holds an OS file lock there,
which a second hearth is refused and the system lets go of however the first stops.
The page's port is no guard, as on Windows a second server opens the same port.
"""

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from hearth.errors import HearthError

if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class RunLockError(HearthError):
    """Another hearth already runs on this data folder."""


@contextmanager
def hold_run_lock(path: Path) -> Iterator[None]:
    """Hold the lock at `path` while the block runs; RunLockError if it is held."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            _lock(fd)
        except OSError:
            raise RunLockError(
                f"another hearth is already running on this data folder, "
                f"{path.parent}; only one can run on it at a time."
            ) from None
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)
