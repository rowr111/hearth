"""The languages hearth's pages are in: English (American) and Japanese."""

from dataclasses import dataclass

ENGLISH = "en"


@dataclass(frozen=True, slots=True)
class Language:
    """A language the pages can be in: `code` as in <html lang>, `label` on the picker,
    `name` in itself, `locale` for its dates and times."""

    code: str
    label: str
    name: str
    locale: str


# Japanese, written in Japanese: by its characters' numbers, so this file stays
# plain ASCII.
NIHONGO = "".join(map(chr, (0x65E5, 0x672C, 0x8A9E)))

LANGUAGES = {
    language.code: language
    for language in (
        Language("en", "ENG", "English", "en_US"),
        Language("ja", NIHONGO, NIHONGO, "ja_JP"),
    )
}
