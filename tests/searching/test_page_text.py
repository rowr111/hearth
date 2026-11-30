"""What a page says, as plain text."""

from hearth.searching.opening import Fetched
from hearth.searching.page_text import PageText, cut, page_text


def read(html, charset="utf-8", kind="text/html"):
    return page_text(Fetched("https://example.org/", kind, charset, html.encode()))


def test_the_title_and_each_block_on_a_line_of_its_own():
    html = """<html><head><title> Moss
      - Wikipedia </title><meta charset="utf-8"></head>
      <body><h1>Moss</h1><p>Moss has   no roots.<br>It likes shade.</p>
      <ul><li>Damp</li><li>Shady &amp; cool</li></ul></body></html>"""
    assert read(html) == PageText(
        "Moss - Wikipedia",
        "Moss\nMoss has no roots.\nIt likes shade.\nDamp\nShady & cool",
    )


def test_what_a_reader_does_not_read_is_left_out():
    html = """<header>Site name</header><nav><a>Home</a></nav>
      <script>var x = "<p>not this</p>";</script><style>p { color: red }</style>
      <main><p>Moss grows slowly.</p></main>
      <form><label>Search</label><input name=q></form>
      <aside>Ads</aside><footer>Copyright</footer>"""
    assert read(html).text == "Moss grows slowly."


def test_anything_marked_hidden_is_left_out_however_it_nests():
    html = """<div hidden><div>inner</div><p>still hidden</p></div>
      <p>shown</p><span aria-hidden="true">icon</span><span>also shown</span>"""
    assert read(html).text == "shown\nalso shown"


def test_a_skipped_part_left_open_inside_another_ends_with_it():
    html = "<nav><form><p>menu</nav><p>The page goes on.</p>"
    assert read(html).text == "The page goes on."


def test_a_drawing_s_own_title_is_not_the_page_s():
    html = "<svg><title>icon</title></svg><p>Moss.</p>"
    assert read(html) == PageText(None, "Moss.")


def test_plain_text_is_kept_as_it_is_with_its_spaces_tidied():
    assert read("Moss   facts\n\n\n  It is <green>. ", kind="text/plain") == PageText(
        None, "Moss facts\nIt is <green>."
    )


def test_the_character_set_the_page_gives_is_used():
    body = "<p>caf\u00e9</p>".encode("latin-1")
    fetched = Fetched("https://example.org/", "text/html", "iso-8859-1", body)
    assert page_text(fetched).text == "caf\u00e9"


def test_the_character_set_near_the_top_of_the_page_is_used_if_none_is_sent():
    body = '<meta charset="windows-1252"><p>caf\u00e9</p>'.encode("cp1252")
    fetched = Fetched("https://example.org/", "text/html", None, body)
    assert page_text(fetched).text == "caf\u00e9"


def test_an_unknown_character_set_is_read_as_utf_8():
    assert read("<p>Moss</p>", charset="no-such-charset").text == "Moss"


def test_a_long_text_is_cut_on_a_whole_word():
    assert cut("Moss likes shade.", 100) == "Moss likes shade."
    assert cut("Moss likes shade and damp.", 15) == "Moss likes ..."
    assert cut("Mosslikesshade", 6) == "Mossli ..."
