import pytest

from hearth.site.language import (
    COOKIE,
    ENGLISH,
    KEPT_FOR,
    LANGUAGES,
    chosen,
    from_browser,
    language_cookie,
    picker,
)

# "Japanese" in Japanese (nihongo), as the pages write it: character references.
JAPANESE = "&#x65E5;&#x672C;&#x8A9E;"


def test_the_pages_come_in_english_and_japanese():
    assert {code: language.label for code, language in LANGUAGES.items()} == {
        "en": "ENG",
        "ja": JAPANESE,
    }
    assert ENGLISH == "en"


@pytest.mark.parametrize(
    ("header", "language"),
    [
        ("ja", "ja"),
        ("ja-JP", "ja"),
        ("JA-jp", "ja"),
        # Any English gets the pages' American English.
        ("en-GB", "en"),
        # The one it ranks higher of the two, whatever comes first.
        ("fr-FR, fr;q=0.9, ja;q=0.8, en;q=0.7", "ja"),
        ("en;q=0.5, ja;q=0.8", "ja"),
        # Equal ranks go by the order it gives them in.
        ("en, ja", "en"),
        ("ja;q=0.7, en;q=0.7", "ja"),
        # One it does not want is left out.
        ("ja;q=0, en;q=0.1", "en"),
        # Neither of the two, or nothing to go on: English.
        ("de-DE, de;q=0.9", "en"),
        ("fr-FR, fr;q=0.9", "en"),
        ("*", "en"),
        ("", "en"),
        (None, "en"),
        # A part that cannot be read is left out.
        ("ja;q=lots, fr;q=0.5", "en"),
        ("ja;q=2, fr;q=0.5", "en"),
        (",,;q=, ja", "ja"),
    ],
)
def test_the_browser_s_language_is_the_one_it_ranks_higher_of_the_two(header, language):
    assert from_browser(header) == language


@pytest.mark.parametrize(
    ("cookie", "browser", "language"),
    [
        (f"{COOKIE}=ja", "en-US", "ja"),
        (f"other=1; {COOKIE}=ja; more=2", "en", "ja"),
        (f'{COOKIE}="en"', "ja", "en"),
        # Another site's broken cookie does not hide the choice.
        (f'broken="{{"a": 1}}"; {COOKIE}=ja', "en", "ja"),
        # Without a choice, or with one that is not a language here, the browser's.
        (None, "ja-JP", "ja"),
        ("other=1", "ja", "ja"),
        (f"{COOKIE}=fr", "ja", "ja"),
        (f"{COOKIE}=de", "ja", "ja"),
        (f"{COOKIE}=", "fr", "en"),
        # Another site's cookie of the same plain name is not hearth's.
        ("language=ja", "en", "en"),
    ],
)
def test_the_picker_s_choice_wins_over_the_browser_s(cookie, browser, language):
    assert chosen(cookie, browser) == language


def test_a_choice_on_the_picker_is_kept_for_a_year_for_every_page():
    cookie = language_cookie("ja", "en-US,en;q=0.9")
    assert cookie == (
        f"{COOKIE}=ja; Max-Age={KEPT_FOR}; Path=/; SameSite=Lax; HttpOnly"
    )
    assert KEPT_FOR == 365 * 24 * 60 * 60


@pytest.mark.parametrize("browser", ["ja-JP", "ja"])
def test_choosing_the_browser_s_own_language_clears_the_choice(browser):
    cookie = language_cookie("ja", browser)
    assert cookie == f"{COOKIE}=; Max-Age=0; Path=/; SameSite=Lax; HttpOnly"


def test_choosing_english_when_the_browser_asks_for_neither_clears_it():
    assert language_cookie("en", "fr").startswith(f"{COOKIE}=; Max-Age=0;")


def test_the_picker_is_a_dropdown_showing_the_current_language():
    html = picker("ja", "/days")
    assert html.startswith(
        '<details class="languages"><summary title="Language" '
        f'aria-label="Language: {JAPANESE}">{JAPANESE}</summary><ul>'
    )
    assert html.endswith("</ul></details>")
    assert " open" not in html  # closed until clicked


def test_the_picker_links_each_language_back_to_its_page_the_current_one_marked():
    html = picker("ja", "/days")
    listed = html[html.index("<ul>") :]
    assert (
        '<li><a href="/language?to=en&amp;back=%2Fdays" hreflang="en" '
        'title="English">ENG</a></li>'
    ) in listed
    assert (
        '<li><a href="/language?to=ja&amp;back=%2Fdays" hreflang="ja" '
        f'title="{JAPANESE}" aria-current="true">{JAPANESE}</a></li>'
    ) in listed
    assert listed.count("<li>") == 2
    assert html.count("aria-current") == 1
    assert listed.index(">ENG<") < listed.index(f">{JAPANESE}<")
    assert html.isascii()
