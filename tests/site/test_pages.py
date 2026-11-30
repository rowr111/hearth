"""What the pages made here show (the Town page, and the frame around the pages
still made here), from a database seeded through the real stores. What the app's
pages show is in test_api."""

import random
from dataclasses import replace
from datetime import datetime

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.loop import Loop
from hearth.resident.identity import CharacterLine, Identity, IdentityError
from hearth.site.language import LANGUAGES, picker
from hearth.site.pages import (
    GAUGES,
    esc,
    load_page_context,
    render_town_page,
)
from hearth.site.panels import town_panels
from hearth.site.web import render_letters_page, render_note_page
from hearth.site.when import real_when
from hearth.thinking.mind import ScriptedMind
from hearth.town.clock import ManualClock
from hearth.town.moves import NEEDS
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


def town_page(context):
    return render_town_page(context, town_panels(context))


# --- The menu ---------------------------------------------------------------------


def test_every_page_has_the_menu_with_its_own_page_marked(world):
    _, context = world
    for path, text in (
        ("/", town_page(context)),
        ("/note", render_note_page(context)),
    ):
        assert f'<a href="{path}" aria-current="page">' in text
        assert '<a href="/self">Who Juniper is</a>' in text
        assert '<a href="/days">Juniper&#x27;s days</a>' in text
        assert '<a href="/details">Details</a>' in text
    assert '<a href="/note">Leave a note</a>' in town_page(context)
    assert '<a href="/">Town</a>' in render_note_page(context)


def test_the_town_page_is_a_canvas_its_script_draws_and_never_reloads(world):
    _, context = world
    text = render_town_page(context, town_panels(context))
    assert '<a href="/" aria-current="page">Town</a>' in text
    assert '<div class="frame">\n          <canvas id="town"' in text
    assert "http-equiv" not in text


def test_the_town_page_has_a_button_to_see_inside_or_out_hidden_at_first(world):
    _, context = world
    text = render_town_page(context, town_panels(context))
    # Its words for both views come with it, for town.js to show.
    button = (
        '<button type="button" class="view-toggle" id="view-toggle" '
        'data-inside="Inside" data-outside="Outside" data-show-town="Show the town" '
        'data-show-inside="Show inside" hidden>Outside</button>'
    )
    assert button in text
    assert text.index('<div class="frame">') < text.index(button)


def test_the_town_page_is_first_served_with_its_panels_in_place(world):
    _, context = world
    panels = town_panels(context)
    text = render_town_page(context, panels)
    for name, html in panels.items():
        assert f'id="panel-{name}">{html}</' in text
    assert '<aside class="right" id="panel-right"><section class="thinking">' in text
    # The needs sit in the town's column, above the frame, with it on its stage.
    stage = text.index('<div class="stage">')
    assert text.index('<section class="town">') < stage < text.index('id="panel-needs"')
    assert text.index('id="panel-needs"') < text.index('<div class="frame">')
    assert text.index('<canvas id="town"') < text.index('id="panel-under"')
    assert text.index('<canvas id="town"') < text.index('id="panel-right"')
    assert '<script src="/town.js"></script>' in text
    assert '<script type="module" src="/panels.js"></script>' in text
    assert '<script type="module" src="/sounds.js"></script>' in text


def test_the_town_page_has_its_speaker_in_the_header_s_corner_off_at_first(world):
    _, context = world
    text = render_town_page(context, town_panels(context))
    # Its titles for on, off and waiting to be heard come with it, for sounds.js.
    speaker = (
        '<button type="button" class="sound-toggle" '
        'id="sound-toggle" aria-label="Sound" aria-pressed="false" '
        'title="Sound off" data-on="Sound on" data-off="Sound off" '
        'data-waiting="Click anywhere to hear the sounds">&#x1F507;</button></div>'
    )
    assert speaker in text
    # The language picker comes first, beside it.
    assert f'<div class="corner">{picker("en", "/")}{speaker}' in text
    assert text.index(speaker) < text.index("</header>") < text.index("<main>")
    assert chr(0x1F507) not in text  # the emoji is written as its code point


def test_the_other_pages_have_the_language_picker_in_the_corner(world):
    _, context = world
    for path, text in (
        ("/note", render_note_page(context)),
        ("/letters", render_letters_page(context)),
    ):
        assert f'<div class="corner">{picker("en", path)}</div>' in text
        assert "sound-toggle" not in text


@pytest.mark.parametrize("language", ["en", "ja"])
def test_each_page_says_its_language_and_marks_it_on_the_picker(world, language):
    _, context = world
    in_language = replace(context, language=language)
    pages = [
        town_page(in_language),
        render_note_page(in_language),
        render_letters_page(in_language),
    ]
    for text in pages:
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


def test_the_town_page_in_japanese_is_worded_in_japanese(world):
    _, context = world
    japanese = in_japanese(context)
    english, words = context.wording["en"], context.wording["ja"]
    text = render_town_page(japanese, town_panels(japanese))
    for key in (
        "menu.town",
        "menu.memories",
        "menu.details",
        "menu.note",
        "picker.label",
        "panels.lately",
        "panels.whole_feed",
        "town.outside",
        "speaker.off",
    ):
        assert esc(words.say(key)) in text
        assert esc(english.say(key)) not in text
    assert esc(words.say("layout.subtitle", species="raccoon")) in text
    made = real_when(words, NOW, seconds=True)
    assert f"<footer>{esc(words.say('layout.updated', time=made))}</footer>" in text
    # The resident goes by its Japanese name.
    assert esc(words.say("menu.days", name=JUNIPER_IN_JAPANESE)) in text
    assert esc(english.say("menu.days", name="Juniper")) not in text
    # The scripts' words come in Japanese too.
    assert f'data-inside="{esc(words.say("town.inside"))}"' in text
    assert f'data-show-town="{esc(words.say("town.show_town"))}"' in text
    assert f'data-waiting="{esc(words.say("speaker.waiting"))}"' in text


def test_a_named_town_is_named_on_the_pages_in_each_language(world):
    _, context = world
    sukurappuuddo = "".join(
        map(chr, (0x30B9, 0x30AF, 0x30E9, 0x30C3, 0x30D7, 0x30A6, 0x30C3, 0x30C9))
    )
    resident = replace(
        context.resident, town="Scrapwood", names={"ja": {"town": sukurappuuddo}}
    )
    named = replace(context, resident=resident)
    text = render_town_page(named, town_panels(named))
    assert "the raccoon, at home in Scrapwood" in text
    assert "Scrapwood, Juniper&#x27;s town, drawn in pixels." in text
    japanese = replace(named, language="ja")
    words = japanese.words
    text = render_town_page(japanese, town_panels(japanese))
    subtitle = words.say("layout.subtitle_town", species="raccoon", town=sukurappuuddo)
    assert esc(subtitle) in text
    canvas = words.say("town.canvas_town", name="Juniper", town=sukurappuuddo)
    assert esc(canvas) in text
    # Unnamed, it is at home in hearth.
    plain = render_town_page(context, town_panels(context))
    assert "the raccoon, at home in hearth" in plain
    assert "Juniper&#x27;s town, drawn in pixels." in plain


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


def test_each_need_has_a_gauge(world):
    # The gauges are on the Town page (see test_panels).
    assert set(GAUGES) == set(NEEDS)
