"""The languages hearth is in: English (American) and Japanese. The pages are shown
in either (see site.language), what they show is translated into whichever of them
it is not already in (see translations), and the bookshelf has books in each (see
reading.books).
"""

from dataclasses import dataclass

ENGLISH = "en"


@dataclass(frozen=True, slots=True)
class Language:
    """A language the pages can be in: its code (as in <html lang>), its label on
    the picker, and its name in itself, and the locale its dates and times are
    written in (see site.when)."""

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
