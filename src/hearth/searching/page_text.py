"""What a page says, as plain text: its title and the words of its body, a line for
each paragraph, heading or item, read with Python's own HTML parser.

Only what a reader would read is kept: scripts, styles, menus, headers and footers,
sidebars, forms and anything marked hidden are skipped. A plain-text page is kept as
it is, its spaces tidied. The page's own character set is used when it says one,
in its headers or near the top of the page itself, otherwise UTF-8.
"""

import codecs
import re
from dataclasses import dataclass
from html.parser import HTMLParser

from hearth.searching.opening import Fetched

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
# Elements that start a line of their own.
BLOCKS = frozenset(
    {
        "address",
        "article",
        "blockquote",
        "br",
        "dd",
        "details",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "li",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)
# Elements that never have an end tag.
VOID = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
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
    reader.feed(words)
    reader.close()
    title = " ".join("".join(reader.title).split())
    return PageText(title or None, _tidy("".join(reader.text)))


def cut(text: str, limit: int) -> str:
    """The text, at most `limit` characters of it, ending on a whole word."""
    if len(text) <= limit:
        return text
    kept = text[:limit]
    space = max(kept.rfind(" "), kept.rfind("\n"))
    return (kept[:space] if space > 0 else kept).rstrip() + " ..."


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
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


class _Reader(HTMLParser):
    """Gathers a page's title and the words a reader reads, a line for each block.
    Each skipped element is skipped with all it holds, however its tags nest, and
    even when what it holds is left open."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.text: list[str] = []
        self.in_title = False
        # How many of each element are open, and for each skipped element open,
        # its name and how many of that name were open with it.
        self.open: dict[str, int] = {}
        self.skipping: list[tuple[str, int]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in BLOCKS:
            self.text.append("\n")
        if tag in VOID:
            return
        self.open[tag] = self.open.get(tag, 0) + 1
        # Only the page's own title: a drawing (svg) may have titles of its own.
        if tag == "title" and not self.skipping:
            self.in_title = True
        hidden = any(
            name == "hidden" or (name == "aria-hidden" and value == "true")
            for name, value in attrs
        )
        if tag in SKIPPED or hidden:
            self.skipping.append((tag, self.open[tag]))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in BLOCKS:
            self.text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCKS:
            self.text.append("\n")
        if not self.open.get(tag):
            return
        if tag == "title":
            self.in_title = False
        # A skipped element closing ends its skipping, and that of any skipped
        # element left open inside it.
        for index in range(len(self.skipping) - 1, -1, -1):
            name, count = self.skipping[index]
            if name == tag and count == self.open[tag]:
                del self.skipping[index:]
                break
        self.open[tag] -= 1

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title.append(data)
        elif not self.skipping:
            self.text.append(data)
