"""Fetching the den's books once (`hearth books fetch`), each into the data folder
as plain text named by its key (paragraphs a blank line apart), so reading never
touches the web: Standard Ebooks' EPUB, Aozora Bunko's XHTML (with its credits, as
it asks), and Project Gutenberg's plain text from its mirror, as its website bans
programs.

It asks a few seconds apart and follows no link but the EPUB's and the XHTML's:
Standard Ebooks' pages hide one that bans whoever follows it.
"""

import io
import posixpath
import re
import time
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from hearth import outbound
from hearth.html_text import Attrs, HTMLReader
from hearth.reading.books import AOZORA, GUTENBERG, STANDARD_EBOOKS, Book
from hearth.words import INVISIBLE, one_line

PAUSE = 3.0
# What Standard Ebooks adds to an EPUB's link to send the file.
DOWNLOAD = "?source=download"
# A Gutenberg ebook's plain text by number, on its mirror, not its website.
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
# Its marks for pictures, notes and footnote references; how its credit begins.
GUTENBERG_MARKS = re.compile(
    r"\[(?:Illustration|Footnote|Sidenote)[^\]]*\]|\[\d+\]|\{\d+\}"
)
CREDITS = ("Produced by", "E-text prepared by", "Transcribed from")
# The least length of a line wrapped to the page, as prose is; verse runs shorter.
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
# What a book's page leaves out, ruby readings and Aozora Bunko's notes among it;
# and the mark for a character Aozora Bunko shows as a picture.
LEFT_OUT = frozenset({"head", "script", "style", "rt", "rp"})
LEFT_OUT_CLASSES = frozenset({"notes", "notation_notes"})
PICTURED = chr(0x203B)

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
    """Fetch each of `books` not yet in `folder`, pausing between asks: how many
    could not be fetched."""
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
    """What `url` answers with, up to MOST_BYTES; raises FetchError if it cannot."""
    try:
        return outbound.get(url, FetchError, url, TIMEOUT, MOST_BYTES)
    except FetchError as error:
        raise FetchError(f"{error}.") from error


def book_text(book: Book, get: Get) -> str:
    """`book`'s text from its source; raises FetchError if there is none."""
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
    """The EPUB a Standard Ebooks page links to for most readers (not its advanced
    or Kobo ones); raises FetchError if none."""
    for found in re.finditer(r'href="(/ebooks/[a-z0-9_/-]+/downloads/[^"?#]+)"', page):
        link = found.group(1)
        if link.endswith(".epub") and not link.endswith(
            ("_advanced.epub", ".kepub.epub")
        ):
            return urljoin(page_url, link)
    raise FetchError(f"{page_url} links to no EPUB.")


def aozora_file(card_url: str, card: str) -> str:
    """The XHTML file an Aozora Bunko card links to; raises FetchError if none."""
    found = re.search(r'href="(\./files/[0-9_]+\.html)"', card)
    if found is None:
        raise FetchError(f"{card_url} links to no XHTML file.")
    return urljoin(card_url, found.group(1))


def epub_text(data: bytes) -> str:
    """An EPUB's text, its parts in reading order but SKIPPED_PARTS."""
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
    """An Aozora Bunko file's text under its title and author, a line a paragraph."""
    main = re.search(r'<div class="main_text">(.*)', page, re.DOTALL)
    return page_text(main.group(1) if main else page, line_break="\n\n")


def gutenberg_text(
    text: str, verse: bool = False, begins: str | None = None, ends: str | None = None
) -> str:
    """A Project Gutenberg plain text's book, from `begins` to `ends` if given,
    without its credit, marks or italic underscores; each paragraph's lines joined,
    but in `verse` and in indented blocks not wrapped to the page (WRAPPED).
    Raises FetchError if its start, end, `begins` or `ends` is missing."""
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
    """Where `words` first are in `book`, whatever the spacing; FetchError if none."""
    found = re.search(r"\s+".join(map(re.escape, words.split())), book)
    if found is None:
        raise FetchError(f"It has no {words!r} to {to}.")
    return found


def page_text(page: str, line_break: str = "\n") -> str:
    """A book's HTML page as text, but LEFT_OUT, a <br> as `line_break`."""
    return _BookReader(line_break).read(page)


class _BookReader(HTMLReader):
    """Reads a book's page, skipping LEFT_OUT and endnote marks."""

    def skips(self, tag: str, attrs: Attrs) -> bool:
        # Standard Ebooks marks a reference to an endnote with its number.
        noteref = "noteref" in (attrs.get("epub:type") or "").split()
        return tag in LEFT_OUT or bool(_classes(attrs) & LEFT_OUT_CLASSES) or noteref

    def stands_for(self, tag: str, attrs: Attrs) -> str:
        return PICTURED if tag == "img" and "gaiji" in _classes(attrs) else ""


def _classes(attrs: Attrs) -> set[str]:
    return set((attrs.get("class") or "").split())
