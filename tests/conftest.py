"""Fixtures every test can use: a fresh database of its own. And in every test, a
request tried again is tried again at once, so no test waits."""

import pytest

from hearth import outbound, storage


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """A request that may pass by itself is tried again without waiting."""
    monkeypatch.setattr(outbound, "TRY_AGAIN_AFTER", 0)


@pytest.fixture
def conn(tmp_path):
    """A connection to a new database, closed after the test."""
    connection = storage.connect(tmp_path / "hearth.sqlite3")
    yield connection
    connection.close()


@pytest.fixture
def database(tmp_path):
    """A new database's path, and a connection to it, closed after the test."""
    path = tmp_path / "hearth.sqlite3"
    connection = storage.connect(path)
    yield path, connection
    connection.close()
