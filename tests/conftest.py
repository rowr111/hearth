"""Fixtures every test can use: a fresh database of its own."""

import pytest

from hearth import storage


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
