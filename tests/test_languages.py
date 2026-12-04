from hearth.languages import ENGLISH, LANGUAGES

# "Japanese" in Japanese (nihongo), as the picker shows it.
JAPANESE = "".join(map(chr, (0x65E5, 0x672C, 0x8A9E)))


def test_the_pages_come_in_english_and_japanese_each_named_in_itself():
    assert {code: language.label for code, language in LANGUAGES.items()} == {
        "en": "ENG",
        "ja": JAPANESE,
    }
    assert [language.name for language in LANGUAGES.values()] == ["English", JAPANESE]
    assert ENGLISH == "en"
