"""The text of an HTML page, read with Python's own HTML parser: its title, and its
words, a paragraph for each block and a line for each line break.

Each reader says what it skips. A skipped element is skipped with all it holds,
even what is left open inside it, and ends when it closes or an element around it
does, as in a browser.
"""

from html.parser import HTMLParser

from hearth.words import INVISIBLE, one_line

# Elements that start a paragraph of their own.
BLOCKS = frozenset(
    {
        "address",
        "article",
        "blockquote",
        "dd",
        "details",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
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

Attrs = dict[str, str | None]


class HTMLReader(HTMLParser):
    """Reads a page's title and text (see read), skipping what `skips` says, with a
    line break (<br>) as `line_break`."""

    def __init__(self, line_break: str = "\n") -> None:
        super().__init__(convert_charrefs=True)
        self.line_break = line_break
        self.parts: list[str] = []
        self.titled: list[str] = []
        self.in_title = False
        # The elements open, outermost first, and where the outermost skipped one
        # is among them, while one is open.
        self.open: list[str] = []
        self.skipped_at: int | None = None

    def read(self, page: str) -> str:
        """The text of `page`: paragraphs apart by a blank line, and the spaces
        within a line made one."""
        self.feed(page)
        self.close()
        paragraphs = []
        for paragraph in "".join(self.parts).split("\n\n"):
            lines = (one_line(line) for line in paragraph.split("\n"))
            if kept := "\n".join(line for line in lines if line):
                paragraphs.append(kept)
        return "\n\n".join(paragraphs)

    @property
    def title(self) -> str | None:
        """The page's own title, once it is read, if it has one."""
        return one_line("".join(self.titled)) or None

    def skips(self, tag: str, attrs: Attrs) -> bool:
        """Whether an element is skipped, with all it holds: none, unless a reader
        says."""
        return False

    def stands_for(self, tag: str, attrs: Attrs) -> str:
        """What an element puts in the text in place of words, such as a mark for a
        picture: nothing, unless a reader says."""
        return ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, dict(attrs), holds=tag not in VOID)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, dict(attrs), holds=False)

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCKS and self.skipped_at is None:
            self.parts.append("\n\n")
        if tag not in self.open:
            return
        if tag == "title":
            self.in_title = False
        # It closes what was left open inside it too.
        at = len(self.open) - 1 - self.open[::-1].index(tag)
        del self.open[at:]
        if self.skipped_at is not None and at <= self.skipped_at:
            self.skipped_at = None

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.titled.append(data)
        elif self.skipped_at is None:
            text = data.translate(INVISIBLE)
            # Outside preformatted text, a line break in the page is a space.
            if "pre" not in self.open:
                text = text.replace("\r", " ").replace("\n", " ")
            self.parts.append(text)

    def _start(self, tag: str, attrs: Attrs, holds: bool) -> None:
        """An element starts, which `holds` what follows until it ends, unless it is
        void or closed at once."""
        if self.skipped_at is None:
            if self.skips(tag, attrs):
                if holds:
                    self.skipped_at = len(self.open)
            elif tag == "br":
                self.parts.append(self.line_break)
            elif tag in BLOCKS:
                self.parts.append("\n\n")
            else:
                self.parts.append(self.stands_for(tag, attrs))
                # Only the page's own title: a drawing (svg) may have titles of its
                # own.
                if tag == "title" and holds:
                    self.in_title = True
        if holds:
            self.open.append(tag)
