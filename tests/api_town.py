"""The town the app's data tests look at (tests/site/api), seeded through the real
stores: its places, the moment it is, the resident and a day of its, a model with
prices of its own; small ways to seed it; and a way to read every piece of text in
what comes back. And for the pages' actions: a test's connection seeing what one
wrote, and why one refused. The towns themselves, before anything has happened and
after a turn, are those tests' fixtures (see their conftest)."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime

import pytest

from hearth import storage
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.identity import CharacterLine, Identity
from hearth.site.api.shared.page import Refused
from hearth.site.context import Viewer
from hearth.thinking.budget import Prices, Rates
from hearth.town.world import load_town
from hearth.translations import Translations

TOWN = load_town()
NOW = datetime(2026, 11, 27, 15).astimezone()
# A model with prices of its own, for the spending the pages show.
SMALL = "small-model"
PRICES = Prices({SMALL: Rates(input=0.10, output=0.50)})
RESIDENT = Identity("Juniper", "raccoon")
# The owner's lines, written into the towns' databases as hearth does at its start.
RESIDENT_LINES = (
    CharacterLine("Juniper mends broken things.", locked=True),
    CharacterLine("Juniper fears boredom."),
)
DAY = ["I hummed the whole time I fixed the lamp.", "a pale moth circling the lamp"]
# Juniper in katakana, as the identity file can name it in Japanese.
JUNIPER_IN_JAPANESE = "".join(map(chr, (0x30B8, 0x30E5, 0x30CB, 0x30D1, 0x30FC)))


def think(conn, at, consider, made_by="claude", moves=("tinker at the workbench",)):
    Thoughts(conn).record(
        Thought(at, "workshop", consider, moves, "I like taking things apart.", made_by)
    )


def translate(conn, source, **languages):
    Translations(conn).keep({source: languages}, NOW)


def in_japanese(context):
    """The context in Japanese, with the resident named in Japanese too."""
    resident = replace(context.resident, names={"ja": {"name": JUNIPER_IN_JAPANESE}})
    return replace(context, language="ja", resident=resident)


def at_the_door(context, friend):
    """The view of `friend`, logged in at the front door, as hearth sends it them:
    without hearth's own page's form token."""
    return replace(context, viewer=Viewer.at_front_door(friend.id), token="")


def strings(data):
    """Every piece of text in some data, however deep."""
    if isinstance(data, str):
        return [data]
    if isinstance(data, dict):
        data = list(data.values())
    if isinstance(data, list):
        return [text for value in data for text in strings(value)]
    return []


def fresh(conn):
    """The test's connection, seeing what an action wrote through its own."""
    conn.commit()
    return conn


def refused(act, context, fields):
    """Why `act` refused what `fields` asked, and with what status."""
    conn = storage.connect(context.database)
    with closing(conn), pytest.raises(Refused) as caught:
        act(context, conn, fields)
    return caught.value.status, caught.value.said
