from datetime import datetime

from hearth.site.translated import Translated
from hearth.translations import Translations

NOW = datetime(2026, 11, 29, 14).astimezone()


def keep(conn, source, **languages):
    Translations(conn).keep({source: languages}, NOW)


def test_a_translated_text_shows_in_the_page_s_language(conn):
    keep(conn, "I hummed.", en="I hummed.", ja="hanauta")
    assert Translated(conn, "ja").text("I hummed.") == "hanauta"
    assert Translated(conn, "ja").block("I hummed.") == "hanauta"
    assert Translated(conn, "en").block("I hummed.") == "I hummed."


def test_a_text_written_in_another_language_shows_in_english_on_english_pages(conn):
    keep(conn, "Ame desu.", en="It is raining.", ja="Ame desu.")
    assert Translated(conn, "en").text("Ame desu.") == "It is raining."
    assert Translated(conn, "ja").text("Ame desu.") == "Ame desu."


def test_until_it_is_translated_it_shows_as_written_marked_as_english(conn):
    japanese = Translated(conn, "ja")
    assert japanese.text("I hummed.") == "I hummed."
    assert japanese.block("I hummed.") == '<span lang="en">I hummed.</span>'
    assert japanese.marking("I hummed.") == ' lang="en"'
    # An English page needs no mark.
    english = Translated(conn, "en")
    assert english.block("I hummed.") == "I hummed."
    assert english.marking("I hummed.") == ""


def test_what_is_shown_is_escaped(conn):
    keep(conn, "a <b> & c", ja="<i>tag</i>")
    assert Translated(conn, "ja").block("a <b> & c") == "&lt;i&gt;tag&lt;/i&gt;"
    assert Translated(conn, "ja").block("x < y") == '<span lang="en">x &lt; y</span>'


def test_a_text_is_looked_up_once_for_a_page(conn):
    japanese = Translated(conn, "ja")
    assert japanese.text("I hummed.") == "I hummed."
    keep(conn, "I hummed.", ja="hanauta")
    # The page that looked already keeps what it found; the next page sees it.
    assert japanese.text("I hummed.") == "I hummed."
    assert Translated(conn, "ja").text("I hummed.") == "hanauta"
