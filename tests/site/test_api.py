"""The app's data (see api): the frame and the Details page, for the owner and for
the public view, in each language."""

import json
import random
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.loop import Loop
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.remembering.memory import Memory
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.identity import Identity
from hearth.site import api
from hearth.site.pages import THOUGHTS_SHOWN, load_page_context
from hearth.site.when import real_when, town_when
from hearth.thinking.mind import ScriptedMind
from hearth.town.clock import ManualClock
from hearth.town.world import load_town
from hearth.translations import Translations

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
RESIDENT = Identity("Juniper", "raccoon", ())
NOW = datetime(2026, 12, 1, 15).astimezone()
# "Japanese", written in Japanese, as the picker shows it.
JAPANESE = "".join(map(chr, (0x65E5, 0x672C, 0x8A9E)))
OWNERS_MENU = ["/", "/self", "/days", "/memories", "/details", "/note", "/friends"]


@pytest.fixture
def town(tmp_path):
    """A database, and the owner's page context and a visitor's for it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    owner = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    yield conn, owner, replace(owner, visitor=True)
    conn.close()


def think(conn, at, consider, made_by="claude"):
    Thoughts(conn).record(
        Thought(
            at,
            "workshop",
            consider,
            ("tinker at the workbench",),
            "I like taking things apart.",
            made_by,
        )
    )


def held_note(conn):
    """A friend's note, held for the owner."""
    mossy = People(conn).add("Mossy", NOW)
    letters = Letters(conn)
    note = letters.leave(mossy.id, NOW, "Call me on 555-0100!")
    letters.screened(note, False, NOW, "shares a phone number")


# --- The frame ---------------------------------------------------------------------


def test_the_frame_names_the_resident_and_gives_the_owner_s_menu(town):
    _, owner, _ = town
    frame = api.frame(owner)
    assert frame["lang"] == "en"
    assert frame["title"] == "hearth: Juniper"
    assert frame["name"] == "Juniper"
    assert frame["subtitle"] == "the raccoon, at home in hearth"
    assert [link["path"] for link in frame["menu"]] == OWNERS_MENU
    assert frame["menu"][1] == {"path": "/self", "label": "Who Juniper is"}


def test_the_owner_s_menu_counts_the_notes_held_for_them(town):
    conn, owner, _ = town
    held_note(conn)
    assert {"path": "/friends", "label": "Friends (1 held)"} in api.frame(owner)["menu"]


def test_the_public_frame_has_the_letters_and_none_of_the_owner_s_pages(town):
    conn, _, visitor = town
    held_note(conn)
    menu = api.frame(visitor)["menu"]
    assert [link["path"] for link in menu] == [*OWNERS_MENU[:5], "/letters"]


def test_the_language_picker_s_choices_come_as_text_not_html(town):
    _, owner, _ = town
    assert api.frame(owner)["languages"] == {
        "label": "Language",
        "choices": [
            {"code": "en", "label": "ENG", "name": "English"},
            {"code": "ja", "label": JAPANESE, "name": JAPANESE},
        ],
    }


def test_the_frame_in_japanese_is_worded_in_japanese(town):
    _, owner, _ = town
    japanese = replace(owner, language="ja")
    frame = api.frame(japanese)
    words = japanese.words
    assert frame["lang"] == "ja"
    assert frame["languages"]["label"] == words.say("picker.label")
    assert frame["menu"][0]["label"] == words.say("menu.town")


# --- The Details page --------------------------------------------------------------


def test_details_before_anything_happens(town):
    _, owner, _ = town
    details = api.details(owner)
    assert details["updated"] == "Updated " + real_when(owner.words, NOW, True) + "."
    assert details["told"] == {
        "heading": "What Juniper is told",
        "at": None,
        "observation": [{"text": "Juniper is just waking up."}],
        "feelings": "",
    }
    assert details["thinking"] == {
        "heading": "Thinking",
        "thoughts": [],
        "nothing": "Nothing yet.",
        "holding": None,
    }
    assert details["feed"] == {
        "heading": "Feed",
        "lines": [],
        "nothing": "Nothing yet.",
    }


def test_its_latest_thoughts_come_newest_first_each_with_when_and_where(town):
    conn, owner, _ = town
    for minute in range(1, THOUGHTS_SHOWN + 2):
        think(conn, NOW + timedelta(minutes=minute), f"Thought number {minute}.")
    thoughts = api.details(owner)["thinking"]["thoughts"]
    shown = [thought["considered"]["text"] for thought in thoughts]
    assert shown == [f"Thought number {n}." for n in range(THOUGHTS_SHOWN + 1, 1, -1)]
    newest, words = thoughts[0], owner.words
    at = NOW + timedelta(minutes=THOUGHTS_SHOWN + 1)
    assert newest == {
        "at": {
            "shown": town_when(words, at),
            "datetime": at.isoformat(),
            "title": words.say("time.real", when=real_when(words, at)),
        },
        "madeBy": None,
        "where": owner.town_words.where("workshop"),
        "considered": {"text": f"Thought number {THOUGHTS_SHOWN + 1}."},
        "chose": words.say(
            "thoughts.chose", moves=owner.town_words.move("tinker at the workbench")
        ),
        "because": {"text": "I like taking things apart."},
    }


def test_a_thought_a_rule_following_mind_made_says_which(town):
    conn, owner, _ = town
    think(conn, NOW, "Time for a nap.", made_by="autopilot")
    [thought] = api.details(owner)["thinking"]["thoughts"]
    assert thought["madeBy"] == "autopilot"


def test_its_feed_comes_newest_first_as_text_never_html(town):
    conn, owner, _ = town
    memory = Memory(conn)
    memory.add_feed(NOW, "did", "Tinkered.")
    memory.add_feed(NOW + timedelta(minutes=1), "felt", "<b>Glad</b> & warm.")
    lines = api.details(owner)["feed"]["lines"]
    assert [line["what"] for line in lines] == [
        {"text": "<b>Glad</b> & warm."},
        {"text": "Tinkered."},
    ]
    assert [(line["kind"], line["kindShown"]) for line in lines] == [
        ("felt", "felt"),
        ("did", "did"),
    ]
    assert lines[0]["id"] > lines[1]["id"]
    assert lines[1]["at"]["shown"] == town_when(owner.words, NOW)


def test_what_it_is_told_is_the_owner_s_alone(town):
    conn, owner, visitor = town
    Loop(conn, TOWN, owner.clock, ScriptedMind(random.Random(1))).step()
    told = api.details(owner)["told"]
    assert told["heading"] == "What Juniper is told"
    [observation] = told["observation"]
    assert observation["text"].strip()
    assert told["feelings"]
    shown = api.details(visitor)
    assert shown["told"] is None
    assert observation["text"] not in json.dumps(shown)


def test_in_japanese_what_it_was_told_comes_line_by_line_with_when(town):
    conn, owner, _ = town
    told_at = NOW - timedelta(minutes=5)
    translations = Translations(conn)
    translations.keep_told(told_at, "It is morning.\n\nYou are home.", "content")
    translations.keep({"It is morning.": {"ja": "asa desu."}}, NOW)
    translations.keep({"content": {"ja": "manzoku"}}, NOW)
    japanese = replace(owner, language="ja")
    told = api.details(japanese)["told"]
    # Translated, or as it was written, marked as English.
    assert told["observation"] == [
        {"text": "asa desu."},
        {"text": ""},
        {"text": "You are home.", "lang": "en"},
    ]
    assert told["feelings"] == "manzoku"
    when = {"time": api.town_moment(japanese.words, told_at, owner.clock)}
    assert told["at"] == japanese.words.parts("details.told_at", when=when)
    assert when in told["at"]


def test_what_was_written_is_marked_english_while_it_has_no_translation(town):
    conn, owner, _ = town
    think(conn, NOW, "That loose spring again.")
    Translations(conn).keep({"That loose spring again.": {"ja": "mata bane"}}, NOW)
    [thought] = api.details(replace(owner, language="ja"))["thinking"]["thoughts"]
    assert thought["considered"] == {"text": "mata bane"}
    assert thought["because"] == {"text": "I like taking things apart.", "lang": "en"}


def test_the_data_is_sent_as_plain_ascii(town):
    conn, owner, _ = town
    think(conn, NOW, "That loose spring again.")
    japanese = replace(owner, language="ja")
    for data in (api.frame(japanese), api.details(japanese)):
        assert json.dumps(data).isascii()
