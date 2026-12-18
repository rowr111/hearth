import http.client
import json
import socket
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pytest
from fakes import APP_PAGE, APP_SCRIPT, APP_STYLES, built_app
from loop_town import make_loop

from hearth import storage
from hearth.cli import build_parser
from hearth.config import PROJECT_ROOT
from hearth.mail.board import Board
from hearth.mail.letters import MAX_LETTER_CHARS, Letters
from hearth.mail.people import KEEPER, People
from hearth.making.works import Occasion, Works
from hearth.remembering.diary import Diary
from hearth.remembering.memory import Memory
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.identity import Identity
from hearth.site.api.days import days
from hearth.site.api.details import details
from hearth.site.api.frame import frame
from hearth.site.api.memories import memories
from hearth.site.context import load_page_context
from hearth.site.language import COOKIE, language_cookie
from hearth.site.townmap import CARDS
from hearth.site.web import (
    HOST,
    as_json,
    error_page,
    esc,
    load_built_app,
    start_page_server,
)
from hearth.town.clock import ManualClock
from hearth.town.world import load_town

TOWN = load_town()
RESIDENT = Identity(name="Juniper", species="raccoon")
MORNING = datetime(2026, 11, 27, 9).astimezone()


@pytest.fixture
def setup(tmp_path):
    """A database with a loop that has run for a while, and a page context for it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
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


def get(server, path, method="GET", headers=None):
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


# --- What the page shows ----------------------------------------------------------


def test_the_details_show_what_juniper_is_told_thinking_and_doing(setup):
    _, loop, context = setup
    shown = details(context)
    [told] = shown["told"]["observation"]
    assert "You could:" in told["text"] or "with " in told["text"]  # idle, or busy
    assert shown["told"]["feelings"] == loop.needs.describe()
    newest = shown["thinking"]["thoughts"][0]
    assert newest["because"]["text"] == loop.last_decision.because
    assert "did" in [line["kind"] for line in shown["feed"]["lines"]]


def test_everything_on_the_page_made_here_is_escaped(setup):
    _, _, context = setup
    page = error_page(context.words, 404, "<script>alert('hi')</script> & more")
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(&#x27;hi&#x27;)&lt;/script&gt; &amp; more" in page


def test_showing_memories_does_not_count_as_recalling_them(setup):
    conn, _, context = setup
    before = conn.execute("SELECT id, strength, recall_days FROM memories").fetchall()
    assert before
    memories(context)
    details(context)
    after = conn.execute("SELECT id, strength, recall_days FROM memories").fetchall()
    assert [tuple(row) for row in after] == [tuple(row) for row in before]


# --- What the server does ---------------------------------------------------------


def test_the_server_listens_only_on_this_machine(server):
    assert server.server_address[0] == "127.0.0.1"


def test_the_stylesheet_is_served_with_safe_headers(server):
    status, headers, body = get(server, "/style.css")
    assert status == 200
    assert headers["Content-Type"] == "text/css; charset=utf-8"
    assert headers["Content-Security-Policy"] == (
        "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    assert headers["Cache-Control"] == "no-store"
    assert body == (PROJECT_ROOT / "web" / "style.css").read_bytes()


def test_the_page_made_here_may_run_no_script(server):
    # Only the app's pages may run scripts, and only its own; hearth's own, none.
    for path in ("/nowhere", "/letters"):
        status, headers, _ = get(server, path)
        assert status in (404, 503)
        assert "script-src" not in headers["Content-Security-Policy"]


def test_the_town_page_s_old_address_sends_the_browser_home(server):
    status, headers, body = get(server, "/town")
    assert status == 301
    assert headers["Location"] == "/"
    assert body == b""


def test_phones_are_asked_not_to_make_links_of_numbers_or_addresses(server):
    _, _, body = get(server, "/nowhere")
    assert (
        b'<meta name="format-detection" content="telephone=no, email=no, address=no">'
        in body
    )


# --- The language ------------------------------------------------------------------


def choose(server, to, back="/days", browser="en-US,en;q=0.9"):
    query = urlencode({"to": to, "back": back})
    return get(server, f"/language?{query}", headers={"Accept-Language": browser})


def test_a_language_chosen_on_the_picker_is_kept_and_the_page_shown_again(server):
    status, headers, body = choose(server, "ja", back="/days")
    assert status == 303
    assert headers["Location"] == "/days"
    assert headers["Set-Cookie"] == language_cookie("ja", "en-US,en;q=0.9")
    assert headers["Set-Cookie"].startswith(f"{COOKIE}=ja; Max-Age=")
    assert body == b""


def test_choosing_the_browser_s_own_language_clears_the_choice(server):
    _, headers, _ = choose(server, "ja", browser="ja-JP")
    assert headers["Set-Cookie"].startswith(f"{COOKIE}=; Max-Age=0;")


@pytest.mark.parametrize(
    "back",
    [
        "https://example.com/",
        "//example.com/?q=moss",
        "/../.env",
        "/days/?x=1",
        "",
        "town",
        "http://[",
    ],
)
def test_the_picker_only_ever_sends_the_browser_back_to_hearth_s_own_pages(
    server, back
):
    status, headers, _ = choose(server, "ja", back=back)
    assert status == 303
    assert headers["Location"] == "/"


@pytest.mark.parametrize(
    ("back", "location"),
    [
        ("/days?thoughts=1&month=2026-11", "/days?thoughts=1&month=2026-11"),
        ("/friends?q=moss", "/friends?q=moss"),
        # A line break in the query stays written as one, never in the header.
        ("/?q=a%0D%0ASet-Cookie:%20x", "/?q=a%0D%0ASet-Cookie%3A%20x"),
    ],
)
def test_the_picker_goes_back_with_what_the_page_had_open(server, back, location):
    _, headers, _ = choose(server, "ja", back=back)
    assert headers["Location"] == location


@pytest.mark.parametrize(
    "path",
    ["/", "/note", "/letters", "/friends", "/details", "/self", "/days", "/memories"],
)
def test_the_picker_sends_the_browser_back_to_any_page(server, path):
    _, headers, _ = choose(server, "ja", back=path)
    assert headers["Location"] == path


@pytest.mark.parametrize("to", ["fr", "de", "", "JA"])
def test_a_language_hearth_does_not_have_is_refused(server, to):
    status, headers, _ = choose(server, to)
    assert status == 400
    assert "Set-Cookie" not in headers


def test_a_page_comes_in_the_browser_s_language(server):
    headers = {"Accept-Language": "ja-JP,ja;q=0.9"}
    _, _, body = get(server, "/nowhere", headers=headers)
    assert b'<html lang="ja">' in body
    _, _, body = get(server, "/nowhere", headers={"Accept-Language": "fr-FR"})
    assert b'<html lang="en">' in body


def test_the_app_s_data_in_japanese_comes_as_its_own_characters(server):
    status, _, body = get(server, "/api/frame", headers={"Accept-Language": "ja-JP"})
    assert status == 200
    assert not body.isascii() and b"\\u" not in body


def test_half_of_a_surrogate_pair_is_sent_as_a_question_mark():
    assert as_json({"said": "a" + chr(0xD800) + "b"}) == '{"said": "a?b"}'


def test_the_picker_s_choice_wins_over_the_browser_s(server):
    _, _, body = get(
        server,
        "/nowhere",
        headers={"Accept-Language": "en-US", "Cookie": f"{COOKIE}=ja"},
    )
    assert b'<html lang="ja">' in body


# --- Error pages -------------------------------------------------------------------


@pytest.mark.parametrize(("browser", "language"), [("en-US", "en"), ("ja-JP", "ja")])
def test_an_error_page_is_hearth_s_own_in_the_reader_s_language(
    server, setup, browser, language
):
    _, _, context = setup
    words = context.assets.wording[language]
    status, headers, body = get(
        server, "/nowhere", headers={"Accept-Language": browser}
    )
    assert status == 404
    page = body.decode("utf-8")
    assert page.startswith("<!doctype html>")
    assert f'<html lang="{language}">' in page
    assert f"<title>{esc(words.say('errors.title'))}</title>" in page
    # One card, the error's number small under what went wrong.
    assert '<section class="error">' in page
    assert f"<h1>{esc(words.say('errors.title'))}</h1>" in page
    assert f"<p>{esc(words.say('errors.status.404'))}</p>" in page
    assert f'<p class="status">{esc(words.say("errors.code", code=404))}</p>' in page
    assert f'<a href="/">{esc(words.say("errors.home"))}</a>' in page
    # It may load its stylesheet, and nothing else.
    assert '<link rel="stylesheet" href="/style.css">' in page
    assert headers["Content-Security-Policy"].startswith("default-src 'none'")


@pytest.mark.parametrize(
    ("note", "key"),
    [
        ("   ", "errors.letter.empty"),
        ("x" * (MAX_LETTER_CHARS + 1), "errors.letter.too_long"),
    ],
)
def test_a_note_refused_says_why_in_the_reader_s_language(server, setup, note, key):
    _, _, context = setup
    words = context.assets.wording["ja"]
    fields = {"token": context.token, "note": note}
    status, headers, body = post(server, fields, language="ja-JP")
    assert status == 400
    # Said to the app, which keeps what was written, in JSON.
    assert headers["Content-Type"] == "application/json"
    assert json.loads(body) == {"refused": [words.say(key, max=MAX_LETTER_CHARS)]}
    assert waiting(setup) == []


def test_an_expired_form_says_so_in_the_reader_s_language(server, setup):
    _, _, context = setup
    words = context.assets.wording["ja"]
    status, _, body = post(server, {"token": "old", "note": "Hi"}, language="ja")
    assert status == 403
    assert json.loads(body) == {"refused": [words.say("errors.expired")]}


def test_a_request_too_broken_to_read_still_gets_an_error_page_in_english(server):
    with socket.create_connection((HOST, server.server_port), timeout=5) as sock:
        sock.sendall(b"NONSENSE\r\n\r\n")
        # Read until the server closes, since the page comes after the headers.
        received = b"".join(iter(lambda: sock.recv(65536), b""))
    answer = received.decode("utf-8", "replace")
    head, _, page = answer.partition("\r\n\r\n")
    assert " 400 " in head.splitlines()[0]
    assert '<html lang="en">' in page
    assert "Bad request syntax" in page


def test_the_town_s_art_and_map_are_served(server):
    status, headers, body = get(server, "/api/town/art")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    art = json.loads(body)
    assert art["tile"] == 32
    assert "grass" in art["tiles"]
    assert all(len(row) == 32 for rows in art["tiles"].values() for row in rows)
    assert "den" in art["objects"]
    status, headers, body = get(server, "/api/town/map")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    town_map = json.loads(body)
    assert set(town_map["spots"]) == set(TOWN.places)
    assert len(town_map["rows"]) == town_map["height"]


def test_the_town_s_state_is_served_fresh_each_time(server):
    status, headers, body = get(server, "/api/town/state")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert headers["Cache-Control"] == "no-store"
    state = json.loads(body)
    assert set(state) == {
        "place",
        "asleep",
        "walk",
        "inside",
        "activity",
        "mail",
        "chores",
        "finds",
        "gift",
        "frames",
        "pins",
        "thought",
        "hour",
        "weather",
        "jukebox",
    }
    assert state["place"] in TOWN.places


def test_the_town_s_panels_are_served_fresh_each_time(server):
    status, headers, body = get(server, "/api/town")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Security-Policy"].startswith("default-src 'none'")
    panels = json.loads(body)
    assert set(panels) == {
        "updated",
        "words",
        "top",
        "waking",
        "needs",
        "right",
        "under",
    }
    assert panels["right"]["thinking"]["heading"] == "Thinking"


def test_the_town_s_cards_are_served_fresh_each_time(server):
    status, headers, body = get(server, "/api/town/cards")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert headers["Cache-Control"] == "no-store"
    assert set(json.loads(body)) == {"updated", *CARDS}


# --- The app ------------------------------------------------------------------------


@pytest.fixture
def built(tmp_path):
    return built_app(tmp_path / "dist")


@pytest.fixture
def app_server(setup, built):
    _, _, context = setup
    page_server = start_page_server(context, port=0, app=built)
    yield page_server
    page_server.shutdown()
    page_server.server_close()


def test_the_app_s_build_is_read_with_only_the_files_hearth_serves(built, tmp_path):
    assert built.page == APP_PAGE
    assert built.files == {
        "/assets/index-abc.css": (APP_STYLES, "text/css; charset=utf-8"),
        "/assets/index-abc.js": (APP_SCRIPT, "text/javascript; charset=utf-8"),
    }
    # Not built yet.
    assert load_built_app(tmp_path / "nowhere") is None


APP_PAGES = ["/", "/details", "/self", "/days", "/memories", "/note", "/friends"]


@pytest.mark.parametrize("path", [*APP_PAGES, "/letters"])
def test_the_app_s_pages_are_its_own_and_may_run_its_scripts(app_server, path):
    status, headers, body = get(app_server, path)
    assert status == 200
    assert body == APP_PAGE
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Content-Security-Policy"] == (
        "default-src 'none'; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; img-src 'self'; form-action 'self'; "
        "frame-ancestors 'none'"
    )
    assert headers["Cache-Control"] == "no-store"


def test_hearth_s_own_page_with_the_app_built_may_still_run_no_script(app_server):
    status, headers, _ = get(app_server, "/nowhere")
    assert status == 404
    assert "script-src" not in headers["Content-Security-Policy"]


def test_a_painting_s_picture_is_served_by_its_number_alone(setup, tmp_path):
    _, _, context = setup
    folder = tmp_path / "paintings"
    folder.mkdir()
    (folder / "7.webp").write_bytes(b"RIFF picture")
    (folder / "7.png").write_bytes(b"another picture")
    (tmp_path / "secret.webp").write_bytes(b"not for anyone")
    page_server = start_page_server(replace(context, paintings_folder=folder), port=0)
    try:
        status, headers, body = get(page_server, "/paintings/7.webp")
        assert (status, body) == (200, b"RIFF picture")
        assert headers["Content-Type"] == "image/webp"
        assert headers["X-Content-Type-Options"] == "nosniff"
        for path in (
            "/paintings/8.webp",
            "/paintings/07.webp",
            "/paintings/0.webp",
            "/paintings/7.png",
            "/paintings/../secret.webp",
            "/paintings/%2e%2e/secret.webp",
            "/paintings/7.webp.part",
        ):
            assert get(page_server, path)[0] == 404, path
    finally:
        page_server.shutdown()
        page_server.server_close()


def test_without_a_paintings_folder_no_picture_is_served(server):
    assert get(server, "/paintings/1.webp")[0] == 404


def test_a_tune_s_notes_are_served_by_its_number_alone(setup, server):
    conn, _, _ = setup
    works = Works(conn)
    tune = works.tune(
        "a lullaby", "Hush", "sound bell\nmelody C4:4", Occasion(MORNING, "x")
    )
    sketch = works.painting(
        "a sketch", "Noon", "sun", "circle 1 1 1 fill #000", Occasion(MORNING, "x")
    )
    status, headers, body = get(server, f"/tunes/{tune.id}.json")
    assert (status, headers["Content-Type"]) == (200, "application/json")
    assert json.loads(body)["sound"] == "bell"
    for path in (
        f"/tunes/{sketch.id}.json",
        f"/tunes/{tune.id + 100}.json",
        f"/tunes/0{tune.id}.json",
        f"/tunes/{tune.id}.js",
    ):
        assert get(server, path)[0] == 404, path


@pytest.mark.parametrize(("browser", "language"), [("en-US", "en"), ("ja-JP", "ja")])
@pytest.mark.parametrize("path", [*APP_PAGES, "/letters"])
def test_the_app_s_pages_say_how_to_build_it_until_it_is_built(
    server, setup, path, browser, language
):
    _, _, context = setup
    status, headers, body = get(server, path, headers={"Accept-Language": browser})
    assert status == 503
    said = context.assets.wording[language].say("errors.app_not_built")
    assert esc(said) in body.decode("utf-8")
    assert "script-src" not in headers["Content-Security-Policy"]


def test_the_app_s_files_are_served_by_the_names_its_build_gave_them(app_server):
    status, headers, body = get(app_server, "/assets/index-abc.js")
    assert status == 200
    assert headers["Content-Type"] == "text/javascript; charset=utf-8"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert body == APP_SCRIPT
    status, headers, _ = get(app_server, "/assets/index-abc.css")
    assert status == 200
    assert headers["Content-Type"] == "text/css; charset=utf-8"


@pytest.mark.parametrize(
    "path",
    [
        "/index.html",
        "/assets/index-abc.js.map",
        "/notes.txt",
        "/assets/other.js",
        "/assets/../index.html",
        "/assets/",
        "/assets",
    ],
)
def test_nothing_else_of_the_app_is_served(app_server, path):
    status, _, _ = get(app_server, path)
    assert status == 404


@pytest.mark.parametrize(
    "path",
    [
        "/api/frame",
        "/api/details",
        "/api/self",
        "/api/days",
        "/api/memories",
        "/api/town",
        "/api/town/state",
        "/api/town/cards",
    ],
)
def test_the_app_s_data_is_served_fresh_as_json(server, path):
    status, headers, body = get(server, path)
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert headers["Cache-Control"] == "no-store"
    assert json.loads(body)


def test_the_town_s_art_and_map_are_served_as_they_were_read(server, setup):
    _, _, context = setup
    for path, made in [
        ("/api/town/art", context.assets.art),
        ("/api/town/map", context.assets.town_map),
    ]:
        status, headers, body = get(server, path)
        assert status == 200
        assert headers["Content-Type"] == "application/json"
        assert body == made


def test_the_version_covers_the_app_s_build_too(setup, tmp_path):
    _, _, context = setup
    first = built_app(tmp_path / "first")
    built_app(tmp_path / "second")
    (tmp_path / "second" / "assets" / "index-abc.js").write_bytes(b"console.log(2);")
    second = load_built_app(tmp_path / "second")
    versions = []
    for app in (None, first, second):
        page_server = start_page_server(context, port=0, app=app)
        try:
            _, _, body = get(page_server, "/api/frame")
        finally:
            page_server.shutdown()
            page_server.server_close()
        versions.append(json.loads(body)["version"])
    # Without the app, hearth's own; with it, another for each build.
    assert versions[0] == context.assets.version
    assert len(set(versions)) == 3


def test_today_s_thoughts_come_only_when_asked_for(server):
    _, _, closed = get(server, "/api/days")
    _, _, opened = get(server, "/api/days?thoughts=1")
    assert json.loads(closed)["thoughts"]["items"] is None
    thoughts = json.loads(opened)["thoughts"]
    assert len(thoughts["items"]) == thoughts["count"] > 0


def test_the_app_s_data_comes_in_the_reader_s_language(server, setup):
    _, _, context = setup
    _, _, body = get(server, "/api/frame", headers={"Accept-Language": "ja"})
    frame = json.loads(body)
    assert frame["lang"] == "ja"
    picker = context.assets.wording["ja"].say("picker.label")
    assert frame["languages"]["label"] == picker


@pytest.mark.parametrize(
    "path",
    [
        "/page.html",
        "/town/panels.html",
        "/town/../style.css",
        # Where the old Town page's scripts and data were.
        "/town.js",
        "/panels.js",
        "/sounds.js",
        "/town/art.json",
        "/town/state.json",
        "/town/panels.json",
        "/../pyproject.toml",
        "/data/hearth.sqlite3",
        "/%2e%2e/.env",
        "/style.css/../../.env",
    ],
)
def test_nothing_else_is_served(server, path):
    status, headers, _ = get(server, path)
    assert status == 404
    # Error pages carry the security headers too.
    assert headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"


def test_a_request_that_never_arrives_does_not_hold_the_server_for_ever(server):
    assert server.RequestHandlerClass.timeout == 10


def test_port_80_is_refused_since_browsers_leave_it_out_of_host_and_origin():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["run", "--port", "80"])
    assert parser.parse_args(["run", "--port", "8080"]).port == 8080


def test_posting_is_only_for_the_forms(server):
    for path in ("/", "/note", "/craft", "/hide", "/api/details"):
        status, _, _ = get(server, path, method="POST")
        assert status == 404, path
    status, _, _ = get(server, "/api/note", method="PUT")
    assert status == 501


def test_today_s_diary_is_on_the_days_page_as_text(setup, tmp_path):
    _, _, context = setup
    diary = Diary(tmp_path / "diary")
    diary.write(context.clock.now(), "I found a <shiny> thing & kept it.")
    [entry] = days(replace(context, diary=diary))["diary"]["items"]
    assert entry["said"] == {"text": "I found a <shiny> thing & kept it."}


def test_no_diary_yet(setup):
    _, _, context = setup
    diary = days(context)["diary"]
    assert (diary["items"], diary["nothing"]) == ([], "Nothing written today yet.")


# --- Leaving a note ---------------------------------------------------------------


def post(
    server,
    fields,
    path="/api/note",
    origin="own",
    content_type=None,
    host=None,
    body=None,
    language=None,
):
    """Send a form as the app does: as JSON, to its address under /api/."""
    if body is None:
        body = json.dumps(fields)
    headers = {"Content-Type": content_type or "application/json"}
    if language is not None:
        headers["Accept-Language"] = language
    if origin == "own":
        headers["Origin"] = f"http://{HOST}:{server.server_port}"
    elif origin is not None:
        headers["Origin"] = origin
    if host is not None:
        headers["Host"] = host
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request("POST", path, body=body, headers=headers)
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
    note = {"path": "/note", "label": "Leave a note", "phone": True}
    assert note in frame(context)["menu"]


def test_the_note_page_s_data_carries_the_token_for_its_forms(server, setup):
    _, _, context = setup
    status, headers, body = get(server, "/api/note")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    shown = json.loads(body)
    assert shown["token"] == context.token
    assert shown["write"]["label"] == "Your note"


def test_the_note_page_s_data_asks_whether_to_take_a_letter_down_when_asked(
    server, setup
):
    conn, _, context = setup
    note = Letters(conn).leave(KEEPER, context.clock.now(), "Hello!")
    _, _, body = get(server, f"/api/note?hide={note.id}")
    assert json.loads(body)["hiding"]["letter"] == note.id
    _, _, body = get(server, "/api/note")
    assert json.loads(body)["hiding"] is None


def test_letters_and_the_note_page_open_the_month_their_address_names(server, setup):
    conn, _, context = setup
    for hours in range(11, 0, -1):
        Letters(conn).leave(KEEPER, context.clock.now() - timedelta(hours=hours), "Hi")
    for path in ("/api/letters", "/api/note"):
        _, _, body = get(server, path)
        listed = json.loads(body)
        earlier = (listed["yours"] if path == "/api/note" else listed)["earlier"]
        [month] = earlier["years"][0]["months"]
        assert month["items"] is None
        _, _, body = get(server, f"{path}?month={month['month']}")
        listed = json.loads(body)
        earlier = (listed["yours"] if path == "/api/note" else listed)["earlier"]
        assert len(earlier["years"][0]["months"][0]["items"]) == 1


def test_a_good_note_lands_in_the_mailbox_and_says_so(server, setup):
    _, _, context = setup
    status, headers, body = post(
        server, {"token": context.token, "note": "Hello <Juniper> & good night"}
    )
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert json.loads(body) == {"said": "Your note is in the mailbox."}
    assert waiting(setup) == ["Hello <Juniper> & good night"]


@pytest.mark.parametrize(
    "token", ["", "wrong", "caf\N{LATIN SMALL LETTER E WITH ACUTE}"]
)
def test_a_note_without_the_right_token_is_refused(server, setup, token):
    status, _, _ = post(server, {"token": token, "note": "hi"})
    assert status == 403
    assert waiting(setup) == []


@pytest.mark.parametrize("origin", [None, "https://example.com", "null"])
def test_a_note_from_anywhere_but_this_page_is_refused(server, setup, origin):
    _, _, context = setup
    status, _, body = post(
        server, {"token": context.token, "note": "hi"}, origin=origin
    )
    assert status == 403
    assert json.loads(body) == {
        "refused": ["This can only be sent from the hearth page."]
    }
    assert waiting(setup) == []


def test_requests_for_another_host_name_are_refused(server, setup):
    _, _, context = setup
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request("GET", "/", headers={"Host": "evil.example"})
        assert connection.getresponse().status == 421
    finally:
        connection.close()
    status, _, _ = post(
        server, {"token": context.token, "note": "hi"}, host="evil.example"
    )
    assert status == 421
    assert waiting(setup) == []


def test_a_full_length_note_in_japanese_gets_through(server, setup):
    # Each of these characters takes 3 bytes.
    _, _, context = setup
    note = "\N{CJK UNIFIED IDEOGRAPH-732B}" * MAX_LETTER_CHARS
    status, _, _ = post(server, {"token": context.token, "note": note})
    assert status == 200
    assert waiting(setup) == [note]


def test_a_huge_request_is_refused_without_reading_it(server, setup):
    _, _, context = setup
    body = json.dumps({"token": context.token, "note": "x" * 40_000})
    status, _, answer = post(server, {}, body=body)
    assert status == 413
    assert json.loads(answer) == {"refused": ["That note is far too long."]}
    assert waiting(setup) == []


def test_the_app_s_forms_are_taken_only_as_json_of_a_few_fields_of_text(server, setup):
    _, _, context = setup
    fields = {"token": context.token, "note": "hi"}
    status, _, _ = post(
        server,
        fields,
        content_type="application/x-www-form-urlencoded",
        body=urlencode(fields),
    )
    assert status == 415
    too_many = {**fields, **{f"more {n}": "" for n in range(4)}}
    for body in ("[]", '"hi"', "{nonsense", json.dumps({**fields, "about": 3})):
        assert post(server, {}, body=body)[0] == 400, body
    assert post(server, too_many)[0] == 400
    assert waiting(setup) == []


def test_a_refusal_comes_with_its_status_and_why_in_parts(server, setup):
    mossy, _ = friend(setup, "Mossy")
    _, _, context = setup
    for number in range(3):
        fields = {"token": context.token, "note": f"Note {number}.", "from": mossy.id}
        assert post(server, fields)[0] == 200
    fields = {"token": context.token, "note": "One more!", "from": mossy.id}
    status, _, body = post(server, fields)
    # A friend who has written their notes for the day has asked too often.
    assert status == 429
    first, when, last = json.loads(body)["refused"]
    assert first.startswith("Mossy has left 3 notes in the last day")
    assert list(when) == ["time"]
    assert last == "."


def test_the_referrer_policy_lets_browsers_send_the_form_s_real_origin(server):
    # Under "no-referrer", browsers send a form's Origin as "null", which the origin
    # check rightly refuses; "same-origin" sends the page's own address.
    _, headers, _ = get(server, "/api/note")
    assert headers["Referrer-Policy"] == "same-origin"


# --- The Friends page ---------------------------------------------------------------


def friend(setup, username="Mossy"):
    """A friend with an invite, and a way to see whether the server revoked it."""
    conn, _, context = setup
    people = People(conn)
    person = people.add(username, context.clock.now())

    def revoked():
        conn.commit()  # see what the server wrote through its own connection
        return people.get(person.id).revoked_at is not None

    return person, revoked


def test_the_friends_page_is_a_tab_of_the_menu(setup):
    _, _, context = setup
    assert {"path": "/friends", "label": "Friends"} in frame(context)["menu"]


def test_the_friends_page_s_data_carries_the_token_its_search_and_its_question(
    server, setup
):
    _, _, context = setup
    mossy, _ = friend(setup, "Mossy")
    friend(setup, "Bea")
    status, headers, body = get(server, f"/api/friends?q=MOSS&revoke={mossy.id}")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    shown = json.loads(body)
    assert shown["token"] == context.token
    assert [item["name"] for item in shown["friends"]["items"]] == ["Mossy"]
    assert shown["confirm"]["person"] == mossy.id


def test_a_friend_s_invite_is_revoked_and_says_so(server, setup):
    _, _, context = setup
    mossy, revoked = friend(setup)
    fields = {"token": context.token, "person": mossy.id}
    status, _, body = post(server, fields, path="/api/revoke")
    assert status == 200
    assert json.loads(body) == {"said": "Mossy's invite is revoked."}
    assert revoked()


@pytest.mark.parametrize("token", ["", "wrong"])
def test_a_revoke_without_the_right_token_is_refused(server, setup, token):
    mossy, revoked = friend(setup)
    status, _, _ = post(
        server, {"token": token, "person": mossy.id}, path="/api/revoke"
    )
    assert status == 403
    assert not revoked()


@pytest.mark.parametrize("origin", [None, "https://example.com", "null"])
def test_a_revoke_from_anywhere_but_this_page_is_refused(server, setup, origin):
    _, _, context = setup
    mossy, revoked = friend(setup)
    status, _, _ = post(
        server,
        {"token": context.token, "person": mossy.id},
        origin=origin,
        path="/api/revoke",
    )
    assert status == 403
    assert not revoked()


def test_revoking_no_one_s_invite_says_so(server, setup):
    _, _, context = setup
    fields = {"token": context.token, "person": "nobody"}
    status, _, body = post(server, fields, path="/api/revoke")
    assert status == 404
    assert json.loads(body) == {"refused": ["There is no one with that invite."]}


# --- Friends' notes not passed ----------------------------------------------------------


def unpassed_note(setup, text="Call me on 555-0100!", checked=True):
    """A friend's note the check discarded (or not checked yet), and the friend."""
    conn, _, context = setup
    mossy, _ = friend(setup)
    letters = Letters(conn)
    note = letters.leave(mossy.id, context.clock.now(), text)
    if checked:
        letters.screened(note, False, context.clock.now())
    return note, mossy


def screening_of(setup, note):
    conn, _, _ = setup
    conn.commit()  # see what the server wrote through its own connection
    [row] = conn.execute("SELECT screening FROM letters WHERE id = ?", (note.id,))
    return row[0]


@pytest.mark.parametrize("checked", [True, False])
def test_a_friend_s_note_not_passed_never_reaches_the_owner(server, setup, checked):
    unpassed_note(setup, checked=checked)
    for path in ("/api/frame", "/api/friends", "/api/note"):
        _, _, body = get(server, path)
        assert b"555-0100" not in body, path
    _, _, body = get(server, "/api/frame")
    assert {"path": "/friends", "label": "Friends"} in json.loads(body)["menu"]


def test_there_is_no_deciding_what_becomes_of_a_friend_s_note(server, setup):
    _, _, context = setup
    note, _ = unpassed_note(setup, checked=False)
    fields = {"token": context.token, "letter": str(note.id), "decision": "let_through"}
    assert post(server, fields, path="/api/decide")[0] == 404
    assert screening_of(setup, note) == "waiting"


# --- Taking letters down ------------------------------------------------------------


def answered_note(setup, text="Herons are tall."):
    """A note from Mossy that Juniper read, remembered and answered, and the reply."""
    conn, _, context = setup
    mossy, _ = friend(setup, "Mossy")
    letters, now = Letters(conn), context.clock.now()
    note = letters.leave(mossy.id, now, text)
    letters.screened(note, True, now)
    letters.mark_read([note], now)
    Memory(conn).note(
        now, "noticed", "home", f'read a note: "{text}"', 0.6, letter=note.id
    )
    reply = letters.reply([note], now, "Herons are lovely.")
    return note, reply


def shown_on_the_note_page(server, setup, text):
    conn, _, _ = setup
    conn.commit()  # see what the server wrote through its own connection
    _, _, body = get(server, "/api/note")
    return text.encode() in body


def test_a_letter_taken_down_is_gone_and_forgotten(server, setup):
    conn, _, context = setup
    note, _ = answered_note(setup)
    fields = {"token": context.token, "letter": str(note.id)}
    status, _, body = post(server, fields, path="/api/hide")
    assert status == 200
    assert json.loads(body) == {"said": "Hidden."}
    assert not shown_on_the_note_page(server, setup, "Herons are tall.")
    assert not shown_on_the_note_page(server, setup, "Herons are lovely.")
    assert (
        conn.execute(
            "SELECT count(*) FROM memories WHERE letter = ?", (note.id,)
        ).fetchone()[0]
        == 0
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM feed WHERE letter = ?", (note.id,)
        ).fetchone()[0]
        == 0
    )
    # It cannot be taken down twice.
    status, _, body = post(server, fields, path="/api/hide")
    assert status == 409
    assert json.loads(body) == {"refused": ["That letter is no longer shown."]}


@pytest.mark.parametrize("token", ["", "wrong"])
def test_a_letter_cannot_be_taken_down_without_the_right_token(server, setup, token):
    note, _ = answered_note(setup)
    status, _, _ = post(
        server, {"token": token, "letter": str(note.id)}, path="/api/hide"
    )
    assert status == 403
    assert shown_on_the_note_page(server, setup, "Herons are tall.")


def test_revoking_a_friend_takes_down_everything_of_theirs(server, setup):
    conn, _, context = setup
    note, _ = answered_note(setup)
    [mossy] = People(conn).search("Mossy")
    Memory(conn).remember(
        context.clock.now(), "home", "Mossy likes herons", 0.6, person=mossy.id
    )
    fields = {"token": context.token, "person": mossy.id}
    assert post(server, fields, path="/api/revoke")[0] == 200
    assert not shown_on_the_note_page(server, setup, "Herons are")
    assert (
        conn.execute(
            "SELECT count(*) FROM memories WHERE person = ? OR letter = ?",
            (mossy.id, note.id),
        ).fetchone()[0]
        == 0
    )
    # Revoked already, there is nothing to ask.
    _, _, body = get(server, f"/api/friends?revoke={mossy.id}")
    assert json.loads(body)["confirm"] is None


# --- The noticeboard --------------------------------------------------------------


def test_the_noticeboard_is_on_the_days_page_as_text(setup):
    conn, _, context = setup
    Board(conn).pin(context.clock.now(), "wish", "I wish for <b>cake</b> & tea")
    [pin] = days(context)["board"]["items"]
    assert pin["said"] == {"text": "I wish for <b>cake</b> & tea"}


# --- Answering an ask to learn a craft ----------------------------------------------


def ask(setup):
    """An ask to learn whittling, waiting for an answer."""
    conn, _, context = setup
    craft = Crafts(conn, TOWN).ask(
        ProposedCraft(
            "whittling",
            "workshop",
            "I want to shape <driftwood> & sticks.",
            "a smooth piece of",
        ),
        ["I found a smooth piece of driftwood."],
        context.clock.now(),
    )
    assert craft is not None
    return craft


def answer(server, setup, craft, value="yes", **more):
    _, _, context = setup
    fields = {"token": context.token, "craft": str(craft.id), "answer": value}
    return post(server, fields, path="/api/craft", **more)


def fails_for_now(error):
    def failing(*args, **kwargs):
        raise error

    return failing


@pytest.mark.parametrize(
    "error",
    [
        sqlite3.OperationalError("database is locked"),
        storage.StorageError("The database cannot be opened."),
    ],
)
def test_a_note_that_cannot_be_saved_just_now_says_to_try_again(
    server, setup, monkeypatch, error
):
    _, _, context = setup
    monkeypatch.setattr(Letters, "leave", fails_for_now(error))
    status, _, body = post(server, {"token": context.token, "note": "Hello"})
    assert status == 503
    assert json.loads(body) == {"refused": ["Try again in a moment."]}
    assert waiting(setup) == []


def test_an_answer_that_cannot_be_saved_just_now_says_to_try_again(
    server, setup, monkeypatch
):
    craft = ask(setup)
    locked = sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(Crafts, "answer", fails_for_now(locked))
    status, _, _ = answer(server, setup, craft)
    assert status == 503
    assert still_waiting(setup) is not None


@pytest.mark.parametrize(
    "path",
    [
        "/api/details",
        "/api/days",
        "/api/note",
        "/api/town",
        "/api/town/state",
        "/api/town/cards",
        "/api/friends",
        "/api/letters",
    ],
)
def test_what_cannot_be_read_just_now_says_to_try_again(setup, tmp_path, path):
    _, _, context = setup
    unreadable = replace(context, database=tmp_path / "not-there.sqlite3")
    page_server = start_page_server(unreadable, port=0)
    try:
        status, _, body = get(page_server, path)
    finally:
        page_server.shutdown()
        page_server.server_close()
    assert status == 503
    assert b"Try again in a moment" in body


def still_waiting(setup):
    conn, _, _ = setup
    conn.commit()  # see what the server wrote through its own connection
    return Crafts(conn, TOWN).waiting()


@pytest.mark.parametrize("value", ["yes", "no"])
def test_an_answer_is_given_and_says_so(server, setup, value):
    conn, _, _ = setup
    craft = ask(setup)
    status, _, body = answer(server, setup, craft, value)
    assert status == 200
    assert json.loads(body) == {
        "said": "Your answer is given. Juniper will hear it in a moment."
    }
    assert still_waiting(setup) is None
    [heard] = Crafts(conn, TOWN).untold()
    assert heard.answer == value


def test_an_answer_to_an_ask_no_longer_waiting_is_refused(server, setup):
    craft = ask(setup)
    assert answer(server, setup, craft)[0] == 200
    status, _, body = answer(server, setup, craft, "no")
    assert status == 409
    assert json.loads(body) == {
        "refused": ["That ask is no longer waiting for an answer."]
    }


def test_an_answer_without_the_right_token_is_refused(server, setup):
    craft = ask(setup)
    fields = {"token": "wrong", "craft": str(craft.id), "answer": "yes"}
    assert post(server, fields, path="/api/craft")[0] == 403
    assert still_waiting(setup) == craft


@pytest.mark.parametrize("origin", [None, "https://example.com", "null"])
def test_an_answer_from_anywhere_but_this_page_is_refused(server, setup, origin):
    craft = ask(setup)
    assert answer(server, setup, craft, origin=origin)[0] == 403
    assert still_waiting(setup) == craft


@pytest.mark.parametrize("path", ["/api/invite", "/api/link"])
def test_invites_and_new_links_are_not_made_at_home(server, setup, path):
    """Only the front door checks links, so only it makes them (see DOOR_ACTIONS)."""
    conn, _, context = setup
    fields = {"token": context.token, "username": "Moss", "person": "x"}
    assert post(server, fields, path=path)[0] == 404
    conn.commit()
    assert People(conn).everyone() == []
