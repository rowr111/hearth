import http.client
import random
from dataclasses import replace
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pytest

from hearth import storage
from hearth.board import Board
from hearth.clock import ManualClock
from hearth.config import PROJECT_ROOT
from hearth.diary import Diary
from hearth.identity import Identity
from hearth.letters import KEEPER, MAX_LETTER_CHARS, Letters
from hearth.loop import Loop
from hearth.memory import Memory
from hearth.mind import ScriptedMind
from hearth.pages import PAGES, load_page_context, render_page
from hearth.web import HOST, start_page_server
from hearth.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
RESIDENT = Identity(name="Juniper", species="raccoon", lines=())
MORNING = datetime(2026, 11, 27, 9).astimezone()


@pytest.fixture
def setup(tmp_path):
    """A database with a loop that has run for a while, and a page context for it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    clock = ManualClock(MORNING)
    loop = Loop(conn, TOWN, clock, ScriptedMind(random.Random(1)))
    for _ in range(180):
        clock.advance(timedelta(minutes=1))
        loop.step()
    context = load_page_context(path, TOWN, RESIDENT, clock)
    yield conn, loop, context
    conn.close()


@pytest.fixture
def server(setup):
    _, _, context = setup
    page_server = start_page_server(context, port=0)
    yield page_server
    page_server.shutdown()
    page_server.server_close()


def get(server, path, method="GET"):
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


# --- What the page shows ----------------------------------------------------------


def test_the_page_shows_what_juniper_is_told_thinking_and_doing(setup):
    _, loop, context = setup
    page = render_page(context)
    assert "What Juniper is told" in page
    assert "You could:" in page or "with " in page  # idle with choices, or busy
    assert loop.needs.describe() in page
    assert loop.last_decision.because.replace("'", "&#x27;") in page
    assert '<span class="kind kind-did">did</span>' in page


def test_everything_on_the_page_is_escaped(setup):
    conn, _, context = setup
    Memory(conn).add_feed(MORNING, "did", "<script>alert('hi')</script> & more")
    risky = load_page_context(
        context.database,
        TOWN,
        Identity(name="<b>Juniper</b>", species="raccoon", lines=()),
        context.clock,
    )
    page = render_page(risky)
    assert "<script>" not in page
    assert "&lt;script&gt;alert(&#x27;hi&#x27;)&lt;/script&gt; &amp; more" in page
    assert "<b>Juniper</b>" not in page
    assert "&lt;b&gt;Juniper&lt;/b&gt;" in page


def test_the_pages_before_anything_happens(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(MORNING))
    try:
        pages = {path: render_page(context, path) for path in PAGES}
    finally:
        conn.close()
    assert "Juniper is just waking up." in pages["/"]
    assert "Nothing yet: Juniper is still who you wrote." in pages["/self"]
    assert "Juniper has not looked back on a day yet." in pages["/days"]
    assert "No memories yet." in pages["/memories"]


def test_showing_memories_does_not_count_as_recalling_them(setup):
    conn, _, context = setup
    before = conn.execute("SELECT id, strength, recalls FROM memories").fetchall()
    assert before
    render_page(context)
    after = conn.execute("SELECT id, strength, recalls FROM memories").fetchall()
    assert [tuple(row) for row in after] == [tuple(row) for row in before]


# --- What the server does ---------------------------------------------------------


def test_the_server_listens_only_on_this_machine(server):
    assert server.server_address[0] == "127.0.0.1"


def test_the_page_and_stylesheet_are_served_with_safe_headers(server):
    status, headers, body = get(server, "/")
    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Content-Security-Policy"] == (
        "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    assert headers["Cache-Control"] == "no-store"
    assert b"What Juniper is told" in body

    status, headers, body = get(server, "/style.css")
    assert status == 200
    assert headers["Content-Type"] == "text/css; charset=utf-8"
    assert body == (PROJECT_ROOT / "web" / "style.css").read_bytes()


@pytest.mark.parametrize(
    "path",
    [
        "/page.html",
        "/../pyproject.toml",
        "/data/hearth.sqlite3",
        "/%2e%2e/.env",
        "/style.css/../../.env",
    ],
)
def test_nothing_else_is_served(server, path):
    status, _, _ = get(server, path)
    assert status == 404


def test_posting_is_only_for_the_note_form(server):
    status, _, _ = get(server, "/", method="POST")
    assert status == 404
    status, _, _ = get(server, "/note", method="PUT")
    assert status == 501


def test_today_s_diary_is_on_the_days_page_and_escaped(setup, tmp_path):
    _, _, context = setup
    diary = Diary(tmp_path / "diary")
    diary.write(context.clock.now(), "I found a <shiny> thing & kept it.")
    page = render_page(replace(context, diary=diary), "/days")
    assert "I found a &lt;shiny&gt; thing &amp; kept it." in page
    assert "<shiny>" not in page


def test_no_diary_yet(setup):
    _, _, context = setup
    assert "Nothing written today yet." in render_page(context, "/days")


# --- Leaving a note ---------------------------------------------------------------


def post_note(server, fields, origin="own", content_type=None, host=None, body=None):
    headers = {"Content-Type": content_type or "application/x-www-form-urlencoded"}
    if origin == "own":
        headers["Origin"] = f"http://{HOST}:{server.server_port}"
    elif origin is not None:
        headers["Origin"] = origin
    if host is not None:
        headers["Host"] = host
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request(
            "POST",
            "/note",
            body=body if body is not None else urlencode(fields),
            headers=headers,
        )
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def waiting(setup):
    """The notes in the mailbox, as the page's own connection left them."""
    conn, _, _ = setup
    conn.commit()  # see what the server wrote through its own connection
    return [letter.text for letter in Letters(conn).unread()]


def test_the_note_page_is_a_tab_of_the_menu(setup):
    _, _, context = setup
    assert '<a href="/note">Leave a note</a>' in render_page(context)


def test_the_note_page_shows_the_menu_and_never_reloads_itself(server):
    _, _, body = get(server, "/note")
    assert b'<a href="/note" aria-current="page">Leave a note</a>' in body
    assert b'<a href="/">Now</a>' in body
    assert b'http-equiv="refresh"' not in body
    assert b"reloads every" not in body


def test_the_note_page_has_a_form_carrying_the_token(server, setup):
    _, _, context = setup
    status, _, body = get(server, "/note")
    assert status == 200
    assert f'name="token" value="{context.token}"'.encode() in body
    assert b"Your note, from the Keeper" in body


def test_a_good_note_lands_in_the_mailbox(server, setup):
    _, _, context = setup
    status, headers, _ = post_note(
        server, {"token": context.token, "note": "Hello <Juniper> & good night"}
    )
    assert status == 303
    assert headers["Location"] == "/note?sent=1"
    assert waiting(setup) == ["Hello <Juniper> & good night"]

    _, _, page = get(server, "/note?sent=1")
    assert b"Your note is in the mailbox." in page
    assert b"Hello &lt;Juniper&gt; &amp; good night" in page
    assert b"in the mailbox" in page


@pytest.mark.parametrize(
    "token", ["", "wrong", "caf\N{LATIN SMALL LETTER E WITH ACUTE}"]
)
def test_a_note_without_the_right_token_is_refused(server, setup, token):
    status, _, _ = post_note(server, {"token": token, "note": "hi"})
    assert status == 403
    assert waiting(setup) == []


@pytest.mark.parametrize("origin", [None, "https://example.com", "null"])
def test_a_note_from_anywhere_but_this_page_is_refused(server, setup, origin):
    _, _, context = setup
    status, _, _ = post_note(
        server, {"token": context.token, "note": "hi"}, origin=origin
    )
    assert status == 403
    assert waiting(setup) == []


def test_requests_for_another_host_name_are_refused(server, setup):
    _, _, context = setup
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request("GET", "/", headers={"Host": "evil.example"})
        assert connection.getresponse().status == 421
    finally:
        connection.close()
    status, _, _ = post_note(
        server, {"token": context.token, "note": "hi"}, host="evil.example"
    )
    assert status == 421
    assert waiting(setup) == []


@pytest.mark.parametrize("note", ["", "   ", "x" * (MAX_LETTER_CHARS + 1)])
def test_an_empty_or_overlong_note_is_refused(server, setup, note):
    _, _, context = setup
    status, _, _ = post_note(server, {"token": context.token, "note": note})
    assert status == 400
    assert waiting(setup) == []


def test_a_full_length_note_in_japanese_gets_through(server, setup):
    # Each of these characters takes 3 bytes, and 9 once the form encodes them.
    _, _, context = setup
    note = "\N{CJK UNIFIED IDEOGRAPH-732B}" * MAX_LETTER_CHARS
    status, _, _ = post_note(server, {"token": context.token, "note": note})
    assert status == 303
    assert waiting(setup) == [note]


def test_a_huge_request_is_refused_without_reading_it(server, setup):
    _, _, context = setup
    body = urlencode({"token": context.token, "note": "x" * 40_000})
    status, _, _ = post_note(server, {}, body=body)
    assert status == 413
    assert waiting(setup) == []


def test_only_form_posts_are_accepted(server, setup):
    _, _, context = setup
    status, _, _ = post_note(
        server, {"token": context.token, "note": "hi"}, content_type="application/json"
    )
    assert status == 415
    assert waiting(setup) == []


def test_juniper_s_replies_show_on_the_note_page(server, setup):
    conn, _, context = setup
    letters = Letters(conn)
    note = letters.leave(KEEPER, context.clock.now(), "Hello!")
    letters.mark_read([note], context.clock.now())
    letters.reply([note], context.clock.now(), "Hello back <3")
    _, _, page = get(server, "/note")
    assert b"Juniper wrote back" in page
    assert b"Hello back &lt;3" in page
    assert b"answered" in page


def test_the_referrer_policy_lets_browsers_send_the_form_s_real_origin(server):
    # Under "no-referrer", browsers send the note form's Origin as "null", which the
    # origin check rightly refuses; "same-origin" sends the page's own address.
    _, headers, _ = get(server, "/note")
    assert headers["Referrer-Policy"] == "same-origin"


# --- The noticeboard --------------------------------------------------------------


def test_the_noticeboard_is_on_the_days_page_escaped(setup):
    conn, _, context = setup
    Board(conn).pin(context.clock.now(), "wish", "I wish for <b>cake</b> & tea")
    page = render_page(context, "/days")
    assert "I wish for &lt;b&gt;cake&lt;/b&gt; &amp; tea" in page
    assert "<b>cake</b>" not in page


def test_the_note_form_offers_what_is_pinned(server, setup):
    conn, _, context = setup
    pin = Board(conn).pin(context.clock.now(), "question", "Why is the moon <round>?")
    _, _, page = get(server, "/note")
    assert (
        f'<option value="{pin.id}">(question) Why is the moon &lt;round&gt;?</option>'.encode()
        in page
    )


def test_a_note_can_answer_a_pin(server, setup):
    conn, _, context = setup
    pin = Board(conn).pin(context.clock.now(), "wish", "I wish for a pond.")
    status, _, _ = post_note(
        server,
        {"token": context.token, "note": "Digging tomorrow!", "about": str(pin.id)},
    )
    assert status == 303
    conn.commit()  # see what the server wrote through its own connection
    [note] = Letters(conn).unread()
    assert note.about_wish == pin.id
    _, _, page = get(server, "/note")
    assert b"Answering: I wish for a pond." in page


@pytest.mark.parametrize("about", ["999", "not a number"])
def test_a_note_cannot_answer_something_not_pinned(server, setup, about):
    _, _, context = setup
    status, _, _ = post_note(
        server, {"token": context.token, "note": "hi", "about": about}
    )
    assert status == 400
    assert waiting(setup) == []


@pytest.mark.parametrize("path", ["/", "/self", "/days", "/memories"])
def test_every_page_is_served_with_safe_headers(server, path):
    status, headers, body = get(server, path)
    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Content-Security-Policy"] == (
        "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    assert f'<a href="{path}" aria-current="page">'.encode() in body
