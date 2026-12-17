"""How the pages read the database, and who they are made for (see site.context)."""

import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest
from fakes import NOW, RESIDENT, TOWN

from hearth import storage
from hearth.mail.people import KEEPER, SOMEONE
from hearth.site.context import PageContext, Viewer, open_read_only, read_only
from hearth.town.clock import ManualClock


@pytest.fixture
def context(tmp_path):
    database = tmp_path / "hearth.sqlite3"
    storage.connect(database).close()
    return PageContext(database, TOWN, RESIDENT, ManualClock(NOW))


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


def test_the_front_door_s_viewers_are_the_owner_a_friend_or_anyone():
    owner = Viewer.at_front_door(KEEPER)
    friend = Viewer.at_front_door("0b9f6a52-3c1e-4d7a-9f00-5e2b8c1d4a77")
    anyone = Viewer.at_front_door(SOMEONE)
    assert all(viewer.door for viewer in (owner, friend, anyone))
    assert (owner.owner, owner.friend) == (True, None)
    assert (friend.owner, friend.friend) == (False, friend.person)
    assert (anyone.owner, anyone.friend, anyone.person) == (False, None, None)
    # Here, the owner, unless the public view is asked for.
    assert Viewer() == Viewer(KEEPER, door=False)
