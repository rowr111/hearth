import http.client
import random
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.clock import ManualClock
from hearth.config import PROJECT_ROOT
from hearth.diary import Diary
from hearth.identity import Identity
from hearth.loop import Loop
from hearth.memory import Memory
from hearth.mind import ScriptedMind
from hearth.web import HOST, load_page_context, render_page, start_page_server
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


def test_a_page_before_anything_happens(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    try:
        page = render_page(
            load_page_context(path, TOWN, RESIDENT, ManualClock(MORNING))
        )
    finally:
        conn.close()
    assert "Juniper is just waking up." in page
    assert "No memories yet." in page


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
    assert headers["Content-Security-Policy"] == "default-src 'none'; style-src 'self'"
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


def test_only_reading_is_allowed(server):
    status, _, _ = get(server, "/", method="POST")
    assert status == 501


def test_today_s_diary_is_on_the_page_and_escaped(setup, tmp_path):
    _, _, context = setup
    diary = Diary(tmp_path / "diary")
    diary.write(context.clock.now(), "I found a <shiny> thing & kept it.")
    page = render_page(replace(context, diary=diary))
    assert "I found a &lt;shiny&gt; thing &amp; kept it." in page
    assert "<shiny>" not in page


def test_no_diary_yet(setup):
    _, _, context = setup
    assert "Nothing written today yet." in render_page(context)
