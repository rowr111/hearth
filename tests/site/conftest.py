"""The towns the site's tests look at: one before anything has happened, and one after
a turn."""

from dataclasses import replace

import pytest
from api_town import NOW, RESIDENT, RESIDENT_LINES, TOWN
from loop_town import make_loop

from hearth.resident.character import Character
from hearth.site.context import Viewer, load_page_context
from hearth.town.clock import ManualClock


@pytest.fixture
def owner(conn, database):
    """The owner's page context, with the day's allowance, before anything has happened
    but the owner's lines written in, as at hearth's start."""
    Character(conn, RESIDENT).seed(RESIDENT_LINES, NOW)
    context = load_page_context(database, TOWN, RESIDENT, ManualClock(NOW))
    return replace(context, allowance=3.0)


@pytest.fixture
def visitor(owner):
    """A visitor's page context for the same town."""
    return replace(owner, viewer=Viewer(person=None))


@pytest.fixture
def after_a_turn(conn, owner):
    """The owner's page context after one turn, by the scripted mind."""
    make_loop(conn, owner.clock).step()
    return owner
