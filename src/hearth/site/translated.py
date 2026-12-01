"""What the pages show of what was written (the resident's words and the owner's),
in the page's language: from the translations table (see translations), or as it
was written while there is no translation yet.

Each page makes its own, with its read-only connection. A text is looked up by its
words, once, and remembered for the rest of the page.
"""

import sqlite3

from hearth.site.language import ENGLISH
from hearth.translations import Translations


class Translated:
    """What was written, as a page in `language` shows it."""

    def __init__(self, conn: sqlite3.Connection, language: str) -> None:
        self.language = language
        self._translations = Translations(conn)
        self._found: dict[str, str | None] = {}

    def text(self, source: str) -> str:
        """`source` in the page's language, or as it was written: plain text, which
        the page escapes."""
        found = self._find(source)
        return found if found is not None else source

    def as_written(self, source: str) -> bool:
        """Whether `source` shows as it was written on a page in another language
        than English, with no translation yet: the page marks it as English, since
        what has no translation yet is almost always the resident's own English."""
        return self.language != ENGLISH and self._find(source) is None

    def _find(self, source: str) -> str | None:
        if source not in self._found:
            found = self._translations.in_language([source], self.language)
            self._found[source] = found.get(source)
        return self._found[source]
