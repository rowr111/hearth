"""What the pages show of what was written (the resident's words and the owner's),
in the page's language: from the translations table (see translations), or as it
was written while there is no translation yet.

Each page makes its own, with its read-only connection. A text is looked up by its
words, once, and remembered for the rest of the page.
"""

import html
import sqlite3

from hearth.site.language import ENGLISH


class Translated:
    """What was written, as a page in `language` shows it."""

    def __init__(self, conn: sqlite3.Connection, language: str) -> None:
        self.conn = conn
        self.language = language
        self._found: dict[str, str | None] = {}

    def text(self, source: str) -> str:
        """`source` in the page's language, or as it was written: plain text, which
        the page escapes."""
        found = self._find(source)
        return found if found is not None else source

    def block(self, source: str) -> str:
        """`source` as HTML, escaped: in the page's language, or as it was written,
        marked (see marking)."""
        marked = self.marking(source)
        shown = html.escape(self.text(source))
        return f"<span{marked}>{shown}</span>" if marked else shown

    def marking(self, source: str) -> str:
        """The attribute that marks `source` as English where it shows as it was
        written on a page in another language (since what has no translation yet
        is almost always the resident's own English), or nothing: for an element
        built around it, such as a part of it."""
        if self.language == ENGLISH or self._find(source) is not None:
            return ""
        return f' lang="{ENGLISH}"'

    def _find(self, source: str) -> str | None:
        if source not in self._found:
            row = self.conn.execute(
                "SELECT text FROM translations WHERE source = ? AND language = ?",
                (source, self.language),
            ).fetchone()
            self._found[source] = row[0] if row is not None else None
        return self._found[source]
