"""What a page says, as plain text: its title and the words of its body, a line for
each paragraph, heading or item.

Only what a reader would read is kept: scripts, styles, menus, headers and footers,
sidebars, forms and anything marked hidden are skipped. A plain-text page is kept as
it is, its spaces tidied. The page's own character set is used when it says one,
in its headers or near the top of the page itself, otherwise UTF-8.
"""

import codecs
import re
from dataclasses import dataclass

from hearth.html_text import Attrs, HTMLReader
from hearth.searching.opening import Fetched
from hearth.words import one_line

# Elements whose words a reader does not read.
SKIPPED = frozenset(
    {
        "aside",
        "button",
        "canvas",
        "footer",
        "form",
        "header",
        "iframe",
        "nav",
        "noscript",
        "object",
        "script",
        "select",
        "style",
        "svg",
        "template",
        "textarea",
    }
)
# How far into a page to look for the character set it says it is in.
SNIFF_BYTES = 2048
CHARSET = re.compile(
    rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class PageText:
    """A page's title, if it has one, and its text."""

    title: str | None
    text: str


def page_text(fetched: Fetched) -> PageText:
    """What the page says."""
    words = fetched.body.decode(_charset(fetched), errors="replace")
    if fetched.kind == "text/plain":
        return PageText(None, _tidy(words))
    reader = _Reader()
    text = reader.read(words)
    return PageText(reader.title, _tidy(text))


def _charset(fetched: Fetched) -> str:
    """The character set the page says it is in, if it is one Python knows,
    else UTF-8."""
    named = fetched.charset
    if named is None and fetched.kind != "text/plain":
        found = CHARSET.search(fetched.body[:SNIFF_BYTES])
        named = found.group(1).decode("ascii") if found else None
    if named:
        try:
            return codecs.lookup(named).name
        except LookupError:
            pass
    return "utf-8"


def _tidy(text: str) -> str:
    """Each line's spaces run together, and the empty lines left out."""
    lines = (one_line(line) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


class _Reader(HTMLReader):
    """Reads what a reader would, skipping SKIPPED and anything marked hidden."""

    def skips(self, tag: str, attrs: Attrs) -> bool:
        return tag in SKIPPED or "hidden" in attrs or attrs.get("aria-hidden") == "true"
