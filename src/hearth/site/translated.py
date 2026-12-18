"""What was written (the resident's words and the owner's) in the page's language:
from the translations table, or as written while there is none yet. Each lookup is
remembered for the rest of the page.
"""

import sqlite3

from hearth.languages import ENGLISH
from hearth.translations import Translations


class Translated:
    """What was written, as a page in `language` shows it."""

    def __init__(self, conn: sqlite3.Connection, language: str) -> None:
        self.language = language
        self._translations = Translations(conn)
        self._found: dict[str, str | None] = {}

    def text(self, source: str) -> str:
        """`source` in the page's language, or as it was written."""
        found = self._find(source)
        return found if found is not None else source

    def as_written(self, source: str) -> bool:
        """Whether `source` shows untranslated on a page not in English; the page marks
        it as English, as that is almost always the resident's own."""
        return self.language != ENGLISH and self._find(source) is None

    def _find(self, source: str) -> str | None:
        if source not in self._found:
            found = self._translations.in_language([source], self.language)
            self._found[source] = found.get(source)
        return self._found[source]
