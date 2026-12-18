"""Fixtures every test can use: a new database of its own, copied from one migrated
once, and the web, faked. And in every test, a request tried again is tried again at
once, so no test waits."""

import shutil
from contextlib import ExitStack, closing

import pytest
from fakes import FakeWeb

from hearth import outbound, storage


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """A request that may pass by itself is tried again without waiting."""
    monkeypatch.setattr(outbound, "TRY_AGAIN_AFTER", 0)


@pytest.fixture(scope="session")
def migrated(tmp_path_factory):
    """A new database, made once per test worker for the tests to copy."""
    path = tmp_path_factory.mktemp("migrated") / "hearth.sqlite3"
    storage.connect(path).close()
    return path


@pytest.fixture
def database(tmp_path, migrated):
    """The path of the test's own new database."""
    return shutil.copyfile(migrated, tmp_path / "hearth.sqlite3")


@pytest.fixture
def conn(database):
    """A connection to the test's database, closed after the test."""
    with closing(storage.connect(database)) as connection:
        yield connection


@pytest.fixture
def new_conn(tmp_path, migrated):
    """Opens another new database of the test's own, by name; each is closed after
    the test."""
    with ExitStack() as opened:

        def open_new(name):
            path = shutil.copyfile(migrated, tmp_path / f"{name}.sqlite3")
            return opened.enter_context(closing(storage.connect(path)))

        yield open_new


@pytest.fixture
def web(monkeypatch):
    """The web, faked, so no request leaves the machine."""
    fake = FakeWeb()
    monkeypatch.setattr(outbound.urllib.request, "urlopen", fake.urlopen)
    return fake
