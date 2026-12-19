"""What every page has around it (see api.frame), for the owner and for the public
view, in each language."""

from dataclasses import replace

import pytest
from api_town import JUNIPER_IN_JAPANESE, NOW, RESIDENT, TOWN, in_japanese

from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.resident.identity import IdentityError
from hearth.site.api.frame import frame
from hearth.site.context import load_page_context, page_version

# "Japanese", written in Japanese, as the picker shows it.
JAPANESE = "".join(map(chr, (0x65E5, 0x672C, 0x8A9E)))
OWNERS_MENU = [
    "/",
    "/self",
    "/days",
    "/memories",
    "/details",
    "/note",
    "/?gift=1",
    "/friends",
    "/about",
]


def unchecked_note(conn):
    """A friend's note, not checked yet."""
    mossy = People(conn).add("Mossy", NOW)
    Letters(conn).leave(mossy.id, NOW, "Call me on 555-0100!")


def test_the_frame_names_the_resident_and_gives_the_owner_s_menu(owner):
    shown = frame(owner)
    assert shown["lang"] == "en"
    assert shown["title"] == "hearth: Juniper"
    assert shown["skip"] == owner.words.say("layout.skip")
    assert shown["name"] == "Juniper"
    assert shown["subtitle"] == "the raccoon, at home in hearth"
    assert [link["path"] for link in shown["menu"]] == OWNERS_MENU
    assert shown["menu"][1] == {"path": "/self", "label": "Who Juniper is"}
    assert shown["menu"][-1] == {"path": "/about", "label": "About"}


def test_the_owner_s_menu_says_nothing_of_a_note_not_checked_yet(conn, owner):
    unchecked_note(conn)
    assert {"path": "/friends", "label": "Friends"} in frame(owner)["menu"]


def test_the_public_frame_has_the_letters_and_none_of_the_owner_s_pages(conn, visitor):
    unchecked_note(conn)
    menu = frame(visitor)["menu"]
    assert [link["path"] for link in menu] == [
        *OWNERS_MENU[:5],
        "/letters",
        "/letters",
        "/?gift=1",
        "/about",
    ]


@pytest.mark.parametrize(("who", "note"), [("owner", "/note"), ("visitor", "/letters")])
def test_where_a_note_and_a_gift_are_left_are_in_the_menu_only_on_a_phone(
    request, who, note
):
    menu = frame(request.getfixturevalue(who))["menu"]
    assert [link["path"] for link in menu if link.get("phone")] == [note, "/?gift=1"]
    assert [link["path"] for link in menu if link.get("loggedIn")] == ["/?gift=1"]


def test_the_language_picker_s_choices_come_as_text_not_html(owner):
    assert frame(owner)["languages"] == {
        "label": "Language",
        "choices": [
            {"code": "en", "label": "ENG", "name": "English"},
            {"code": "ja", "label": JAPANESE, "name": JAPANESE},
        ],
    }


def test_the_frame_gives_the_speaker_s_words_for_the_pages_that_show_it(owner, visitor):
    speaker = {
        "label": "Sound",
        "on": "Sound on",
        "off": "Sound off",
        "waiting": "Click anywhere to hear the sounds",
        "volume": "Volume",
    }
    assert frame(owner)["speaker"] == speaker
    assert frame(visitor)["speaker"] == speaker


def test_the_frame_in_japanese_is_worded_in_japanese(owner):
    japanese = in_japanese(owner)
    english = owner.words
    shown = frame(japanese)
    words = japanese.words
    assert shown["lang"] == "ja"
    assert shown["name"] == JUNIPER_IN_JAPANESE
    assert shown["languages"]["label"] == words.say("picker.label")
    assert shown["menu"][0]["label"] == words.say("menu.town")
    assert shown["menuLabel"] == words.say("menu.button")
    assert shown["menuLabel"] != english.say("menu.button")
    assert shown["skip"] == words.say("layout.skip")
    assert shown["skip"] != english.say("layout.skip")
    for key in ("off", "waiting", "volume"):
        assert shown["speaker"][key] == words.say(f"speaker.{key}")
        assert shown["speaker"][key] != english.say(f"speaker.{key}")


def test_the_frame_gives_the_words_for_a_page_that_fails_and_who_is_shown_why(
    owner, visitor
):
    words = owner.words
    for viewer in (owner, visitor):
        assert frame(viewer)["error"] == {
            "title": words.say("errors.title"),
            "failed": words.say("errors.page_failed"),
            "retry": words.say("errors.retry"),
            "home": words.say("errors.home"),
        }
    assert frame(owner)["owner"] is True
    assert frame(visitor)["owner"] is False
    japanese = frame(in_japanese(owner))["error"]
    assert japanese["failed"] != words.say("errors.page_failed")


def test_the_frame_gives_the_version_of_what_hearth_serves(owner, visitor):
    assert frame(owner)["version"] == owner.assets.version
    assert frame(visitor)["version"] == owner.assets.version


def test_the_version_follows_what_an_open_page_holds_on_to(owner):
    again = load_page_context(owner.database, TOWN, RESIDENT, owner.clock)
    assets = owner.assets
    assert len(assets.version) == 12
    assert again.assets.version == assets.version  # a restart with nothing new
    changed = page_version(assets.stylesheet + b"\n/* a change */", assets.art)
    assert changed != page_version(assets.stylesheet, assets.art)
    # Where one part ends and the next begins counts too.
    assert page_version(b"ab", b"c") != page_version(b"a", b"bc")


@pytest.mark.parametrize("language", ["de", "en"])
def test_naming_the_resident_in_a_language_the_pages_lack_is_refused(owner, language):
    resident = replace(RESIDENT, names={language: {"name": "Junie"}})
    with pytest.raises(IdentityError, match=rf"in \['{language}'\]"):
        load_page_context(owner.database, TOWN, resident, owner.clock)
