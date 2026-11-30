"""The frame around the pages still made here (Letters and the Friends page), from a
database seeded through the real stores. What the app's pages show is in
tests/site/api."""

import random
from dataclasses import replace
from datetime import datetime

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.loop import Loop
from hearth.resident.identity import CharacterLine, Identity, IdentityError
from hearth.site.friends import render_friends_page
from hearth.site.language import LANGUAGES, picker
from hearth.site.pages import esc, load_page_context
from hearth.site.web import render_letters_page
from hearth.site.when import real_when
from hearth.thinking.mind import ScriptedMind
from hearth.town.clock import ManualClock
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
NOW = datetime(2026, 11, 27, 15).astimezone()
RESIDENT = Identity(
    "Juniper",
    "raccoon",
    (
        CharacterLine("Juniper mends broken things.", locked=True),
        CharacterLine("Juniper fears boredom."),
    ),
)


@pytest.fixture
def world(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    clock = ManualClock(NOW)
    loop = Loop(conn, TOWN, clock, ScriptedMind(random.Random(1)))
    loop.step()
    context = load_page_context(path, TOWN, RESIDENT, clock, allowance=3.0)
    yield conn, context
    conn.close()


# --- The menu ---------------------------------------------------------------------


def test_every_page_has_the_menu_with_its_own_page_marked(world):
    _, context = world
    text = render_friends_page(context)
    assert '<a href="/friends" aria-current="page">' in text
    assert '<a href="/">Town</a>' in text
    assert '<a href="/self">Who Juniper is</a>' in text
    assert '<a href="/days">Juniper&#x27;s days</a>' in text
    assert '<a href="/details">Details</a>' in text
    assert '<a href="/note">Leave a note</a>' in text


def test_the_pages_have_the_language_picker_in_the_corner(world):
    _, context = world
    for path, text in (
        ("/friends", render_friends_page(context)),
        ("/letters", render_letters_page(context)),
    ):
        assert f'<div class="corner">{picker("en", path)}</div>' in text
        assert "sound-toggle" not in text


@pytest.mark.parametrize("language", ["en", "ja"])
def test_each_page_says_its_language_and_marks_it_on_the_picker(world, language):
    _, context = world
    in_language = replace(context, language=language)
    for text in (render_friends_page(in_language), render_letters_page(in_language)):
        assert f'<html lang="{language}">' in text
        assert f">{LANGUAGES[language].label}</summary>" in text
        assert f'hreflang="{language}" ' in text
        [marked] = [link for link in text.split("<a ") if 'aria-current="true"' in link]
        assert f'hreflang="{language}"' in marked


# Juniper in katakana, as the identity file can name it in Japanese.
JUNIPER_IN_JAPANESE = "".join(map(chr, (0x30B8, 0x30E5, 0x30CB, 0x30D1, 0x30FC)))


def in_japanese(context):
    """The context in Japanese, with the resident named in Japanese too."""
    resident = replace(context.resident, names={"ja": {"name": JUNIPER_IN_JAPANESE}})
    return replace(context, language="ja", resident=resident)


def test_the_frame_in_japanese_is_worded_in_japanese(world):
    _, context = world
    japanese = in_japanese(context)
    english, words = context.wording["en"], context.wording["ja"]
    text = render_friends_page(japanese)
    for key in ("menu.town", "menu.memories", "menu.details", "menu.note"):
        assert esc(words.say(key)) in text
        assert esc(english.say(key)) not in text
    assert esc(words.say("layout.subtitle", species="raccoon")) in text
    # The resident goes by its Japanese name.
    assert esc(words.say("menu.days", name=JUNIPER_IN_JAPANESE)) in text
    assert esc(english.say("menu.days", name="Juniper")) not in text


def test_a_named_town_is_named_in_the_frame_in_each_language(world):
    _, context = world
    sukurappuuddo = "".join(
        map(chr, (0x30B9, 0x30AF, 0x30E9, 0x30C3, 0x30D7, 0x30A6, 0x30C3, 0x30C9))
    )
    resident = replace(
        context.resident, town="Scrapwood", names={"ja": {"town": sukurappuuddo}}
    )
    named = replace(context, resident=resident)
    assert "the raccoon, at home in Scrapwood" in render_friends_page(named)
    japanese = replace(named, language="ja")
    words = japanese.words
    subtitle = words.say("layout.subtitle_town", species="raccoon", town=sukurappuuddo)
    assert esc(subtitle) in render_friends_page(japanese)
    # Unnamed, it is at home in hearth.
    assert "the raccoon, at home in hearth" in render_friends_page(context)


def test_a_page_s_footer_says_how_often_it_reloads_in_its_language(world):
    _, context = world
    japanese = in_japanese(context)
    text = render_letters_page(context)
    # When it was made is real time, in full, to the second.
    made = real_when(context.words, NOW, seconds=True)
    assert (
        f"<footer>Updated {made}. This page reloads every 30 seconds.</footer>" in text
    )
    assert '<meta http-equiv="refresh" content="30">' in text
    made = real_when(japanese.words, NOW, seconds=True)
    said = japanese.words.say("layout.updated_reloading", count=30, time=made)
    assert f"<footer>{esc(said)}</footer>" in render_letters_page(japanese)


@pytest.mark.parametrize("language", ["de", "en"])
def test_naming_the_resident_in_a_language_the_pages_lack_is_refused(
    world, tmp_path, language
):
    _, context = world
    resident = replace(RESIDENT, names={language: {"name": "Junie"}})
    with pytest.raises(IdentityError, match=rf"in \['{language}'\]"):
        load_page_context(context.database, TOWN, resident, ManualClock(NOW))
