"""Only one hearth runs on a data folder at a time (see run_lock)."""

import subprocess
import sys

import pytest

from hearth.cli import main
from hearth.run_lock import RunLockError, hold_run_lock

# Takes the lock given in another process: exits 3 if it is refused it.
TRY_ELSEWHERE = """
import sys
from pathlib import Path
from hearth.run_lock import RunLockError, hold_run_lock
try:
    with hold_run_lock(Path(sys.argv[1])):
        pass
except RunLockError:
    sys.exit(3)
"""


def _tried_elsewhere(lock):
    command = [sys.executable, "-c", TRY_ELSEWHERE, str(lock)]
    return subprocess.run(command, check=False, timeout=60).returncode


def test_a_second_hold_is_refused_until_the_first_ends(tmp_path):
    lock = tmp_path / "hearth.lock"
    with hold_run_lock(lock), pytest.raises(RunLockError), hold_run_lock(lock):
        pass
    with hold_run_lock(lock):
        pass


def test_another_process_is_refused_it_while_it_is_held(tmp_path):
    lock = tmp_path / "hearth.lock"
    with hold_run_lock(lock):
        assert _tried_elsewhere(lock) == 3
    assert _tried_elsewhere(lock) == 0


def test_a_second_hearth_stops_before_it_touches_anything(tmp_path, monkeypatch):
    monkeypatch.setenv("HEARTH_DATA_DIR", str(tmp_path))
    with hold_run_lock(tmp_path / "hearth.lock"):
        assert main(["run", "--mind", "scripted"]) == 1
    assert not (tmp_path / "hearth.sqlite3").exists()
    assert not any((tmp_path / "logs").iterdir())
