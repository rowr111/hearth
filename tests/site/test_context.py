"""How the pages read the database (see site.context)."""

import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest
from fakes import NOW, RESIDENT, TOWN

from hearth import storage
from hearth.site.context import PageContext, open_read_only, read_only
from hearth.town.clock import ManualClock


@pytest.fixture
def context(tmp_path):
    database = tmp_path / "hearth.sqlite3"
    storage.connect(database).close()
    return PageContext(database, TOWN, RESIDENT, ManualClock(NOW), b"", "")


def test_a_page_reads_through_a_kept_connection_and_leaves_it_open(context):
    with closing(open_read_only(context.database)) as kept:
        with read_only(replace(context, reader=kept)) as conn:
            assert conn is kept
        assert kept.execute("SELECT 1").fetchone()[0] == 1


def test_without_one_a_page_opens_its_own_read_only_and_closes_it(context):
    with read_only(context) as conn, pytest.raises(sqlite3.OperationalError):
        conn.execute("CREATE TABLE written (text TEXT)")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")
