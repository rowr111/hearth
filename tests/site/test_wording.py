import pytest

from hearth.site.language import LANGUAGES
from hearth.site.words import PLURALS, WordsError, load_words, wording_files

# A small pair of wording files: the Japanese side in plain letters, since what is
# tried here is how they are read, not the Japanese itself.
EN = """
[menu]
town = "Town"
days = "{name}'s days"

[mail]
waiting = { one = "{count} letter for {name}.", other = "{count} letters for {name}." }
"""
JA = """
[menu]
town = "machi"
days = "{name} no hibi"

[mail]
waiting = "{name} ni tegami ga {count} tsuu"
"""


def wording(tmp_path, en=EN, ja=JA):
    (tmp_path / "en.toml").write_text(en, encoding="utf-8")
    (tmp_path / "ja.toml").write_text(ja, encoding="utf-8")
    return load_words(tmp_path)


def test_the_real_wording_is_in_every_language_with_the_same_entries():
    real = load_words()
    assert set(real) == set(LANGUAGES) == set(PLURALS)
    assert set(real["ja"].entries) == set(real["en"].entries)
    assert len(wording_files()) == len(LANGUAGES)


def test_wording_is_said_with_its_named_places_filled(tmp_path):
    words = wording(tmp_path)
    assert words["en"].say("menu.town") == "Town"
    assert words["en"].say("menu.days", name="Juniper") == "Juniper's days"
    assert words["ja"].say("menu.days", name="Juniper") == "Juniper no hibi"
    assert words["ja"].language == "ja"


def test_wording_that_changes_with_a_number_takes_its_form_for_it(tmp_path):
    words = wording(tmp_path)
    english, japanese = words["en"], words["ja"]
    assert english.say("mail.waiting", count=1, name="J") == "1 letter for J."
    assert english.say("mail.waiting", count=2, name="J") == "2 letters for J."
    assert english.say("mail.waiting", count=0, name="J") == "0 letters for J."
    # Japanese has the one form, the number in it.
    assert japanese.say("mail.waiting", count=1, name="J") == "J ni tegami ga 1 tsuu"
    assert japanese.say("mail.waiting", count=3, name="J") == "J ni tegami ga 3 tsuu"


def test_wording_that_changes_with_a_number_must_be_given_one(tmp_path):
    with pytest.raises(TypeError, match="give it one"):
        wording(tmp_path)["en"].say("mail.waiting", name="J")


def test_a_language_s_one_plural_form_may_be_written_as_a_table(tmp_path):
    ja = JA.replace(
        'waiting = "{name} ni tegami ga {count} tsuu"',
        'waiting = { other = "{name} ni {count}" }',
    )
    words = wording(tmp_path, ja=ja)
    assert words["ja"].say("mail.waiting", count=2, name="J") == "J ni 2"


def test_wording_as_html_escapes_its_own_text_but_not_what_goes_in(tmp_path):
    en = EN.replace('town = "Town"', 'town = "Tea & {link} <now>"')
    ja = JA.replace('town = "machi"', 'town = "machi {link}"')
    words = wording(tmp_path, en=en, ja=ja)["en"]
    link = '<a href="/note">a note</a>'
    assert words.html("menu.town", link=link) == (
        'Tea &amp; <a href="/note">a note</a> &lt;now&gt;'
    )
    assert words.html("mail.waiting", count=2, name="<b>J</b>") == (
        "2 letters for <b>J</b>."
    )


def test_wording_in_parts_puts_in_what_is_not_text_as_it_is(tmp_path):
    en = EN.replace('town = "Town"', 'town = "Told at {when}, {name}!"')
    ja = JA.replace('town = "machi"', 'town = "{when} ni {name}"')
    words = wording(tmp_path, en=en, ja=ja)
    when = {"time": "9:40 AM"}
    assert words["en"].parts("menu.town", when=when, name="J") == [
        "Told at ",
        when,
        ", J!",
    ]
    assert words["ja"].parts("menu.town", when=when, name="J") == [when, " ni J"]
    # Text and numbers join the text around them.
    assert words["en"].parts("mail.waiting", count=2, name="J") == ["2 letters for J."]


def test_braces_written_twice_are_braces(tmp_path):
    en = EN.replace('town = "Town"', 'town = "Town {{x}}"')
    ja = JA.replace('town = "machi"', 'town = "machi {{x}}"')
    assert wording(tmp_path, en=en, ja=ja)["en"].say("menu.town") == "Town {x}"


@pytest.mark.parametrize(
    ("en", "ja", "problem"),
    [
        # Japanese must have what English has, and nothing more.
        (EN, JA.replace('town = "machi"\n', ""), r"missing \['menu.town'\]"),
        (EN, JA + 'extra = "x"\n', r"unknown \['mail.extra'\]"),
        # With the same named places.
        (
            EN,
            JA.replace("{name} no hibi", "{who} no hibi"),
            r"named places \['who'\], but English has \['name'\]",
        ),
        (EN, JA.replace("{name} no hibi", "no hibi"), r"named places \[\]"),
        # A named place is a plain name.
        (EN.replace("{name}'s", "{name.upper}'s"), JA, "a plain name"),
        (EN.replace("{name}'s", "{0}'s"), JA, "a plain name"),
        (EN.replace("{name}'s", "{}'s"), JA, "a plain name"),
        (EN.replace("{name}'s", "{name:>9}'s"), JA, "a plain name"),
        (EN.replace("{name}'s", "{name!r}'s"), JA, "a plain name"),
        (EN.replace("{name}'s", "{name's"), JA, "cannot be read"),
        # Each language has the plural forms it needs.
        (
            EN.replace('one = "{count} letter for {name}.", ', ""),
            JA,
            r"needs the plural forms \['one', 'other'\]",
        ),
        (
            EN,
            JA.replace(
                'waiting = "{name} ni tegami ga {count} tsuu"',
                'waiting = { one = "{name} 1", other = "{name} {count}" }',
            ),
            r"needs the plural forms \['other'\]",
        ),
        (
            EN,
            JA.replace('town = "machi"', 'town = { other = "machi" }'),
            "does not change with a number",
        ),
        # Wording is text.
        (EN.replace('town = "Town"', "town = 3"), JA, "is not wording"),
        (EN.replace('"{count} letter for {name}."', "1"), JA, "is not text"),
        ("town = ", JA, "Could not read the wording"),
    ],
)
def test_wording_that_cannot_be_used_is_refused(tmp_path, en, ja, problem):
    with pytest.raises(WordsError, match=problem):
        wording(tmp_path, en=en, ja=ja)


def test_a_missing_language_is_a_clear_error(tmp_path):
    (tmp_path / "en.toml").write_text(EN, encoding="utf-8")
    with pytest.raises(WordsError, match=r"Could not read the wording in .*ja\.toml"):
        load_words(tmp_path)
