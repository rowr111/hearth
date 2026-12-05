"""Fetching the books on the den's bookshelf, once (see `hearth books fetch`): each
book's text, from its source, into the data folder as plain text, one file a book,
named by its key (see reading.books), so that reading never touches the web.
Paragraphs are kept apart by a blank line, and lines within one (of a poem, say)
by a line break.

From Standard Ebooks, the book's page, for the link to its EPUB (its download for
most readers), and the EPUB itself, asked for as the site's own download page asks
for it once it has thanked the reader (DOWNLOAD); and from it the text of each part
of the book in reading order, as the EPUB's own list of them (its spine) gives it,
but for the pages round the book (SKIPPED_PARTS: its title page, imprint,
colophon, endnotes and the like). From Aozora Bunko, the
book's card, for the name of its XHTML file, and that file, in Shift_JIS: its text,
each line a paragraph, without the readings over its words (ruby) or the editors'
notes, and with the credits at its end kept, as Aozora Bunko asks. From Project
Gutenberg, the ebook's plain text, from Project Gutenberg's own mirror
(GUTENBERG_TEXT), never its website, which it keeps for people alone and bans
programs from; and of it only what lies between its start and end lines, without
Project Gutenberg's header, footer and license (which its license says leaves the
text free to use), from where the book itself begins to where it ends if the list
says (`begins` and `ends`, past a title page and the like, and short of an index
or advertisements), without the credit for who produced it or its marks for
pictures, footnotes, notes in the margin and italics. Its lines, wrapped to fit a
page, are joined into paragraphs, but for a book of poetry, and for an indented
block in any book (verse, as Project Gutenberg sets it inside prose), whose lines
are kept unless they run the page's width (WRAPPED: prose, as a poetry book's
preface or a long quotation is).

It asks for nothing but those, a few seconds apart (PAUSE), naming itself plainly
(see outbound), and follows no link but the EPUB's and the XHTML file's (Standard
Ebooks' pages hide one that bans whoever follows it); a Project Gutenberg ebook's
plain text it asks for straight from the mirror, following nothing. What it gets
is limited in size (MOST_BYTES: an EPUB with many pictures in it is big), and each
of an EPUB's files it reads, unpacked, more tightly (MOST_PART_BYTES). A book
already fetched is let be, so running it again fetches only what is missing; one
that cannot be fetched is said so, and the rest go on.
"""

import io
import posixpath
import re
import time
import zipfile
from collections.abc import Callable, Sequence
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from hearth import outbound
from hearth.reading.books import AOZORA, GUTENBERG, STANDARD_EBOOKS, Book
from hearth.words import one_line

PAUSE = 3.0
# What Standard Ebooks' download page adds to an EPUB's link to send the file.
DOWNLOAD = "?source=download"
# Where a Project Gutenberg ebook's plain text is, by its number: on Project
# Gutenberg's own mirror, not its website (see the module).
GUTENBERG_TEXT = "https://gutenberg.pglaf.org/cache/epub/{number}/pg{number}.txt"
# The lines a Project Gutenberg plain text's book lies between.
GUTENBERG_START = re.compile(
    r"^\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG E-?BOOK\b.*$",
    re.MULTILINE | re.IGNORECASE,
)
GUTENBERG_END = re.compile(
    r"^\*\*\* ?END OF (?:THE|THIS) PROJECT GUTENBERG E-?BOOK\b.*$",
    re.MULTILINE | re.IGNORECASE,
)
# What its plain text marks a picture, a footnote or a note in the margin with, and
# a reference to a footnote; and how the credit for who produced it begins, at the
# top of the book.
GUTENBERG_MARKS = re.compile(
    r"\[(?:Illustration|Footnote|Sidenote)[^\]]*\]|\[\d+\]|\{\d+\}"
)
CREDITS = ("Produced by", "E-text prepared by", "Transcribed from")
# How many characters a line of its plain text runs to, at least, its spacing made
# single, when it was wrapped to fit the page, as prose is; a line of verse, or of a
# table, is most often shorter.
WRAPPED = 48
TIMEOUT = 60
MOST_BYTES = 200_000_000
MOST_PART_BYTES = 30_000_000
# The parts of a Standard Ebooks EPUB that are not the book itself, by file name.
SKIPPED_PARTS = frozenset(
    {
        "titlepage",
        "halftitlepage",
        "imprint",
        "colophon",
        "uncopyright",
        "endnotes",
        "loi",
        "toc",
    }
)
# What the EPUB's own files name things by.
CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
OPF = "{http://www.idpf.org/2007/opf}"
# Where an HTML page's text breaks into paragraphs; what is left out of it, as the
# readings over words and an Aozora Bunko page's notes on its notation; and the
# mark Aozora Bunko puts for a character it shows as a picture.
BLOCKS = frozenset(
    {
        "p",
        "div",
        "section",
        "article",
        "header",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "blockquote",
        "pre",
        "tr",
        "dt",
        "dd",
        "figcaption",
        "hr",
        "table",
    }
)
LEFT_OUT = frozenset({"head", "script", "style", "rt", "rp"})
LEFT_OUT_CLASSES = frozenset({"notes", "notation_notes"})
VOID = frozenset({"br", "img", "hr", "meta", "link", "input", "wbr", "area", "col"})
PICTURED = chr(0x203B)
# Characters that show as nothing (a word joiner, as before a dash, a soft hyphen,
# zero-width spaces), left out of the text, so a line copied from it matches.
INVISIBLE = dict.fromkeys(map(ord, (chr(0x2060), chr(0xFEFF), chr(0xAD), chr(0x200B))))

Get = Callable[[str], bytes]


class FetchError(Exception):
    """A book could not be fetched: why, in a sentence."""


def fetch_books(
    books: Sequence[Book],
    folder: Path,
    get: Get | None = None,
    pause: float = PAUSE,
    sleep: Callable[[float], None] = time.sleep,
    say: Callable[[str], None] = print,
) -> int:
    """Fetch each of `books` not yet in `folder` (see the module), saying how each
    went; return how many could not be fetched. `get` asks for one address (by
    default, over the web, see fetch); `sleep` waits `pause` seconds between asks."""
    folder.mkdir(parents=True, exist_ok=True)
    asked = False
    failed = 0

    def ask(url: str) -> bytes:
        nonlocal asked
        if asked:
            sleep(pause)
        asked = True
        return (get or fetch)(url)

    for book in books:
        path = folder / f"{book.key}.txt"
        if path.is_file():
            say(f"{book.title}: already on the shelf.")
            continue
        try:
            text = book_text(book, ask)
        except FetchError as error:
            failed += 1
            say(f"{book.title}: not fetched. {error}")
            continue
        part = path.with_suffix(".part")
        part.write_text(text, encoding="utf-8")
        part.replace(path)
        say(f"{book.title}: fetched, {len(text):,} characters.")
    return failed


def fetch(url: str) -> bytes:
    """What `url` answers with, up to MOST_BYTES; raises FetchError if it cannot
    be had, saying why in a sentence, as the others do."""
    try:
        return outbound.get(url, FetchError, url, TIMEOUT, MOST_BYTES)
    except FetchError as error:
        raise FetchError(f"{error}.") from error


def book_text(book: Book, get: Get) -> str:
    """`book`'s text, fetched with `get` from its source (see the module). Raises
    FetchError if it cannot be had, or has no text."""
    host = urlsplit(book.source).netloc
    if host == STANDARD_EBOOKS:
        page = get(book.source).decode("utf-8", "replace")
        text = epub_text(get(epub_link(book.source, page) + DOWNLOAD))
    elif host == AOZORA:
        card = get(book.source).decode("utf-8", "replace")
        text = aozora_text(
            get(aozora_file(book.source, card)).decode("cp932", "replace")
        )
    elif host == GUTENBERG:
        number = urlsplit(book.source).path.rstrip("/").rsplit("/", 1)[-1]
        plain = get(GUTENBERG_TEXT.format(number=number)).decode("utf-8", "replace")
        text = gutenberg_text(
            plain, verse=book.kind == "poetry", begins=book.begins, ends=book.ends
        )
    else:
        raise FetchError(f"{book.source} is not a page hearth fetches books from.")
    if not text.strip():
        raise FetchError("It had no text in it.")
    return text


def epub_link(page_url: str, page: str) -> str:
    """The address of the EPUB a Standard Ebooks ebook's page (`page`) links to for
    most readers (not its advanced EPUB, nor its Kobo one); raises FetchError if it
    links to none."""
    for found in re.finditer(r'href="(/ebooks/[a-z0-9_/-]+/downloads/[^"?#]+)"', page):
        link = found.group(1)
        if link.endswith(".epub") and not link.endswith(
            ("_advanced.epub", ".kepub.epub")
        ):
            return urljoin(page_url, link)
    raise FetchError(f"{page_url} links to no EPUB.")


def aozora_file(card_url: str, card: str) -> str:
    """The address of the XHTML file an Aozora Bunko card (`card`, its page) links
    to; raises FetchError if it links to none."""
    found = re.search(r'href="(\./files/[0-9_]+\.html)"', card)
    if found is None:
        raise FetchError(f"{card_url} links to no XHTML file.")
    return urljoin(card_url, found.group(1))


def epub_text(data: bytes) -> str:
    """The text of an EPUB (`data`): each part of the book in reading order, but
    SKIPPED_PARTS. Raises FetchError if it cannot be read."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as epub:
            container = ElementTree.fromstring(_read(epub, "META-INF/container.xml"))
            rootfile = container.find(f".//{CONTAINER}rootfile")
            opf_path = rootfile.get("full-path") if rootfile is not None else None
            if not opf_path:
                raise FetchError("Its EPUB names no list of its parts.")
            opf = ElementTree.fromstring(_read(epub, opf_path))
            hrefs = {
                item.get("id"): item.get("href") for item in opf.iter(f"{OPF}item")
            }
            base = posixpath.dirname(opf_path)
            texts = []
            for itemref in opf.iter(f"{OPF}itemref"):
                href = hrefs.get(itemref.get("idref"))
                if not href:
                    continue
                name = posixpath.splitext(posixpath.basename(href))[0]
                if name in SKIPPED_PARTS:
                    continue
                page = _read(epub, posixpath.join(base, href)).decode("utf-8")
                texts.append(page_text(page))
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError) as error:
        raise FetchError(f"Its EPUB could not be read: {error}.") from error
    return "\n\n".join(text for text in texts if text)


def _read(epub: zipfile.ZipFile, name: str) -> bytes:
    """One file of an EPUB, refused past MOST_PART_BYTES unpacked."""
    if epub.getinfo(name).file_size > MOST_PART_BYTES:
        raise FetchError(
            f"Its EPUB's {name} is over {MOST_PART_BYTES:,} bytes unpacked."
        )
    return epub.read(name)


def aozora_text(page: str) -> str:
    """The text of an Aozora Bunko XHTML file (`page`): what is under its title
    and author, each line a paragraph, without readings or notes, and its credits
    at the end."""
    main = re.search(r'<div class="main_text">(.*)', page, re.DOTALL)
    return page_text(main.group(1) if main else page, line_break="\n\n")


def gutenberg_text(
    text: str, verse: bool = False, begins: str | None = None, ends: str | None = None
) -> str:
    """The text of a Project Gutenberg plain-text ebook (`text`): what lies between
    its start and end lines, from `begins` to `ends` if given, without the credit
    at its top or its marks for pictures, footnotes, notes in the margin and
    italics (which it marks with underscores, as these books have no other use for
    them); each paragraph's lines joined into one, but kept as they are in `verse`,
    and in a block whose every line is indented, unless they were wrapped to fit
    the page (see WRAPPED). Raises FetchError if it has no start and end lines, or
    no `begins` or `ends`."""
    text = text.replace("\r\n", "\n")
    start = GUTENBERG_START.search(text)
    end = GUTENBERG_END.search(text, start.end()) if start else None
    if start is None or end is None:
        raise FetchError("It has no Project Gutenberg start and end lines.")
    book = GUTENBERG_MARKS.sub("", text[start.end() : end.start()]).replace("_", "")
    if begins is not None:
        book = book[_found(begins, book, "begin at").start() :]
    if ends is not None:
        book = book[: _found(ends, book, "end with").end()]
    paragraphs: list[str] = []
    for block in re.split(r"\n[ \t]*\n", book.translate(INVISIBLE)):
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines or (not paragraphs and lines[0].lstrip().startswith(CREDITS)):
            continue
        indented = all(line[0] in " \t" for line in lines)
        wrapped = all(len(one_line(line)) >= WRAPPED for line in lines[:-1])
        if (verse or indented) and not (len(lines) > 1 and wrapped):
            paragraphs.append("\n".join(one_line(line) for line in lines))
        else:
            paragraphs.append(one_line(" ".join(lines)))
    return "\n\n".join(paragraphs)


def _found(words: str, book: str, to: str) -> re.Match[str]:
    """Where `words` first are in `book`, whatever the spacing and line breaks
    between them; raises FetchError, saying what they were `to` do, if nowhere."""
    found = re.search(r"\s+".join(map(re.escape, words.split())), book)
    if found is None:
        raise FetchError(f"It has no {words!r} to {to}.")
    return found


def page_text(page: str, line_break: str = "\n") -> str:
    """The text of an HTML page: paragraphs apart by a blank line, a line break
    (<br>) as `line_break`, the spaces within a line made one, and what is left
    out of it (see LEFT_OUT, and INVISIBLE) left out."""
    reader = _PageText(line_break)
    reader.feed(page)
    reader.close()
    paragraphs = []
    for paragraph in "".join(reader.parts).split("\n\n"):
        lines = [one_line(line) for line in paragraph.split("\n")]
        kept = "\n".join(line for line in lines if line)
        if kept:
            paragraphs.append(kept)
    return "\n\n".join(paragraphs)


class _PageText(HTMLParser):
    """Gathers a page's text, as page_text says."""

    def __init__(self, line_break: str) -> None:
        super().__init__(convert_charrefs=True)
        self.line_break = line_break
        self.parts: list[str] = []
        # How deep inside something left out it is, if it is.
        self.left_out = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, void=tag in VOID)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, void=True)

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], void: bool) -> None:
        if self.left_out:
            self.left_out += 0 if void else 1
            return
        named = dict(attrs)
        classes = set((named.get("class") or "").split())
        # Standard Ebooks marks a reference to an endnote with its number.
        noteref = "noteref" in (named.get("epub:type") or "").split()
        if tag in LEFT_OUT or classes & LEFT_OUT_CLASSES or noteref:
            self.left_out = 0 if void else 1
            return
        if tag == "br":
            self.parts.append(self.line_break)
        elif tag == "img" and "gaiji" in classes:
            self.parts.append(PICTURED)
        elif tag in BLOCKS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if self.left_out:
            self.left_out -= 1
            return
        if tag in BLOCKS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self.left_out:
            seen = data.translate(INVISIBLE)
            self.parts.append(seen.replace("\n", " ").replace("\r", " "))
