"""Fetching the books on the shelf, once (see reading.fetching): what it asks for, and
the text it makes of a Standard Ebooks EPUB and an Aozora Bunko page, with no
network: each test hands it what the web would answer."""

import http.client
import io
import urllib.error
import zipfile

import pytest

from hearth import outbound
from hearth.outbound import USER_AGENT
from hearth.reading import fetching
from hearth.reading.books import Book
from hearth.reading.fetching import (
    DOWNLOAD,
    PICTURED,
    FetchError,
    aozora_file,
    aozora_text,
    epub_link,
    epub_text,
    fetch_books,
    page_text,
)

WALDEN = Book(
    key="henry-david-thoreau-walden",
    title="Walden",
    author="Henry David Thoreau",
    about="A cabin by a pond.",
    kind="nature",
    language="en",
    source="https://standardebooks.org/ebooks/henry-david-thoreau/walden",
)
MITTENS = Book(
    key="aozora-637",
    title="Buying Mittens",
    author="Niimi Nankichi",
    about="A fox cub buys mittens.",
    kind="childrens",
    language="ja",
    source="https://www.aozora.gr.jp/cards/000121/card637.html",
)
WALDEN_EPUB = (
    "https://standardebooks.org/ebooks/henry-david-thoreau/walden/downloads/"
    "henry-david-thoreau_walden.epub"
)
MITTENS_FILE = "https://www.aozora.gr.jp/cards/000121/files/637_13341.html"
# A book's page on Standard Ebooks, as it links to its downloads (and hides a link
# that bans whoever follows it).
WALDEN_PAGE = (
    '<a href="/honeypot" hidden="hidden">Following this link will ban your IP</a>'
    '<a href="/ebooks/henry-david-thoreau/walden/downloads/'
    'henry-david-thoreau_walden_advanced.epub">Advanced epub</a>'
    '<a href="/ebooks/henry-david-thoreau/walden/downloads/'
    'henry-david-thoreau_walden.kepub.epub">kepub</a>'
    '<a href="/ebooks/henry-david-thoreau/walden/downloads/'
    'henry-david-thoreau_walden.epub">Compatible epub</a>'
)
CARD = '<td><a href="./files/637_13341.html">637_13341.html</a></td>'
IDEOGRAPHIC_SPACE = chr(0x3000)

CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="epub/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>'
)
OPF = (
    '<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><manifest>'
    '<item id="titlepage.xhtml" href="text/titlepage.xhtml"/>'
    '<item id="chapter-1.xhtml" href="text/chapter-1.xhtml"/>'
    '<item id="poem.xhtml" href="text/poem.xhtml"/>'
    '<item id="colophon.xhtml" href="text/colophon.xhtml"/>'
    "</manifest><spine>"
    '<itemref idref="titlepage.xhtml"/><itemref idref="chapter-1.xhtml"/>'
    '<itemref idref="poem.xhtml"/><itemref idref="colophon.xhtml"/>'
    "</spine></package>"
)
PAGE = (
    '<html xmlns="http://www.w3.org/1999/xhtml" '
    'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>{title}</title></head>'
    "<body>{body}</body></html>"
)
CHAPTER = (
    "<section><h2>Economy</h2><p>When I wrote the\n    following pages"
    '<a href="endnotes.xhtml#note-1" id="noteref-1" epub:type="noteref">1</a>, '
    "I lived alone.</p><p>Simplify, simplify.</p></section>"
)
POEM = "<p><span>Shadows fall,</span><br/><span>the night is near.</span></p>"


def epub(**more):
    """A small EPUB, as Standard Ebooks makes them: a title page, a chapter, a poem
    and a colophon, in that order, with `more` files in it too."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as book:
        book.writestr("META-INF/container.xml", CONTAINER)
        book.writestr("epub/content.opf", OPF)
        book.writestr(
            "epub/text/titlepage.xhtml", PAGE.format(title="T", body="<h1>Walden</h1>")
        )
        book.writestr("epub/text/chapter-1.xhtml", PAGE.format(title="I", body=CHAPTER))
        book.writestr("epub/text/poem.xhtml", PAGE.format(title="II", body=POEM))
        book.writestr(
            "epub/text/colophon.xhtml",
            PAGE.format(title="C", body="<p>Made by Standard Ebooks.</p>"),
        )
        for name, text in more.items():
            book.writestr(name, text)
    return data.getvalue()


def aozora_page():
    """An Aozora Bunko XHTML file, as its readers see it once decoded: a title and
    author above the text, readings over a word, an editor's note, a character
    shown as a picture, the credits, and notes on its notation."""
    return (
        '<html><head><meta http-equiv="Content-Type" content="text/html;'
        ' charset=Shift_JIS" /><title>Mittens</title></head><body>'
        '<div class="metadata"><h1 class="title">Mittens</h1>'
        '<h2 class="author">Niimi</h2></div>'
        '<div id="contents"></div><div class="main_text"><br />\n'
        f"{IDEOGRAPHIC_SPACE}It was a <ruby><rb>cold</rb><rp>(</rp><rt>samui</rt>"
        "<rp>)</rp></ruby> winter"
        '<span class="notes">[#a note on "winter"]</span> morning.<br />\n'
        '<img class="gaiji" alt="(a character)" src="../../../gaiji/1-01.png" />'
        " came the fox.<br />\n</div>"
        '<div class="bibliographical_information">'
        "Base text: a book, 1943<br />\nInput: someone<br />\n</div>"
        '<div class="notation_notes">On notation: never mind.</div>'
        "</body></html>"
    )


# --- What it asks for --------------------------------------------------------------


def test_a_standard_ebooks_page_names_its_epub_for_most_readers():
    assert epub_link(WALDEN.source, WALDEN_PAGE) == WALDEN_EPUB
    with pytest.raises(FetchError, match="links to no EPUB"):
        epub_link(WALDEN.source, '<a href="/honeypot">Ban me</a>')


def test_an_aozora_bunko_card_names_its_file():
    assert aozora_file(MITTENS.source, CARD) == MITTENS_FILE
    with pytest.raises(FetchError, match="links to no XHTML file"):
        aozora_file(MITTENS.source, "<p>No files here.</p>")


def test_it_fetches_each_book_missing_a_few_seconds_apart(tmp_path):
    folder = tmp_path / "books"
    folder.mkdir()
    (folder / "aozora-1.txt").write_text("Already here.", encoding="utf-8")
    here = Book(
        key="aozora-1",
        title="Already Here",
        author="Someone",
        about="Fetched before.",
        kind="tales",
        language="ja",
        source="https://www.aozora.gr.jp/cards/000001/card1.html",
    )
    answers = {
        WALDEN.source: WALDEN_PAGE.encode(),
        WALDEN_EPUB + DOWNLOAD: epub(),
        MITTENS.source: CARD.encode(),
        MITTENS_FILE: aozora_page().encode("cp932"),
    }
    asked, waits, said = [], [], []

    def get(url):
        asked.append(url)
        return answers[url]

    failed = fetch_books(
        [here, WALDEN, MITTENS],
        folder,
        get,
        pause=2.5,
        sleep=waits.append,
        say=said.append,
    )
    assert failed == 0
    # Only what each book needs, nothing for the one already here, a pause between.
    assert asked == [
        WALDEN.source,
        WALDEN_EPUB + DOWNLOAD,
        MITTENS.source,
        MITTENS_FILE,
    ]
    assert waits == [2.5, 2.5, 2.5]
    assert said[0] == "Already Here: already on the shelf."
    assert (folder / "henry-david-thoreau-walden.txt").read_text(encoding="utf-8")
    assert "fox" in (folder / "aozora-637.txt").read_text(encoding="utf-8")
    assert not list(folder.glob("*.part"))


def test_a_book_that_cannot_be_fetched_is_said_so_and_the_rest_go_on(tmp_path):
    def get(url):
        if url == WALDEN.source:
            raise FetchError(f"{url} answered 503.")
        return {MITTENS.source: CARD.encode(), MITTENS_FILE: aozora_page().encode()}[
            url
        ]

    said = []
    failed = fetch_books(
        [WALDEN, MITTENS], tmp_path, get, sleep=lambda _: None, say=said.append
    )
    assert failed == 1
    assert said[0] == f"Walden: not fetched. {WALDEN.source} answered 503."
    assert not (tmp_path / "henry-david-thoreau-walden.txt").exists()
    assert (tmp_path / "aozora-637.txt").exists()


class CutShort(io.BytesIO):
    """An answer that stops partway, as a dropped download does."""

    def read(self, *_):
        raise http.client.IncompleteRead(b"PK")


@pytest.mark.parametrize(
    ("failure", "said"),
    [
        (
            urllib.error.HTTPError(WALDEN.source, 503, "Busy", None, None),
            "answered 503.",
        ),
        # A download cut short is no book, not a crash.
        (CutShort(), "could not reach"),
    ],
)
def test_a_book_that_cannot_be_had_is_a_fetch_error_in_a_sentence(
    monkeypatch, failure, said
):
    def urlopen(request, timeout):
        assert request.get_header("User-agent") == USER_AGENT
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(outbound.urllib.request, "urlopen", urlopen)
    with pytest.raises(FetchError, match=said) as error:
        fetching.fetch(WALDEN.source)
    assert str(error.value).endswith(".")


# --- The text it makes ---------------------------------------------------------------


def test_an_epub_s_text_is_its_parts_in_order_without_the_pages_round_it():
    assert epub_text(epub()) == (
        "Economy\n\nWhen I wrote the following pages, I lived alone.\n\n"
        "Simplify, simplify.\n\nShadows fall,\nthe night is near."
    )


def test_an_epub_that_cannot_be_read_is_refused(monkeypatch):
    with pytest.raises(FetchError, match="could not be read"):
        epub_text(b"not a zip")
    monkeypatch.setattr(fetching, "MOST_PART_BYTES", 100)
    with pytest.raises(FetchError, match="over 100 bytes unpacked"):
        epub_text(epub())


def test_an_aozora_page_s_text_is_each_line_without_readings_or_notes():
    assert aozora_text(aozora_page()) == (
        "It was a cold winter morning.\n\n"
        f"{PICTURED} came the fox.\n\n"
        "Base text: a book, 1943\n\nInput: someone"
    )


def test_a_page_s_text_keeps_its_paragraphs_and_line_breaks():
    page = "<div><p>One\n  two</p><p>Three<br>four</p></div><script>no()</script>"
    assert page_text(page) == "One two\n\nThree\nfour"


def test_a_page_s_text_leaves_out_what_shows_as_nothing():
    dash = chr(0x2014)
    joined = f"<p>Shoulder{chr(0x2060)}{dash}a sun{chr(0xAD)}rise.</p>"
    assert page_text(joined) == f"Shoulder{dash}a sunrise."
