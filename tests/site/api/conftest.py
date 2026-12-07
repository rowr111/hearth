"""The towns the app's data tests look at (see api_town): one before anything has
happened, and one after a turn."""

import random
from dataclasses import replace

import pytest
from api_town import NOW, RESIDENT, RESIDENT_LINES, TOWN

from hearth import storage
from hearth.loop import Loop
from hearth.resident.character import Character
from hearth.site.context import load_page_context
from hearth.thinking.mind import ScriptedMind
from hearth.town.clock import ManualClock


@pytest.fixture
def town(tmp_path):
    """A database before anything has happened but the owner's lines written in, as
    at hearth's start, and the owner's page context and a visitor's for it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    Character(conn, RESIDENT).seed(RESIDENT_LINES, NOW)
    owner = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    yield conn, owner, replace(owner, visitor=True)
    conn.close()


@pytest.fixture
def world(tmp_path):
    """A database after one turn, by the scripted mind, with the owner's lines
    written in, and the owner's page context for it, with the day's allowance."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    Character(conn, RESIDENT).seed(RESIDENT_LINES, NOW)
    clock = ManualClock(NOW)
    Loop(conn, TOWN, clock, ScriptedMind(random.Random(1))).step()
    context = load_page_context(path, TOWN, RESIDENT, clock, allowance=3.0)
    yield conn, context
    conn.close()
