import http.client
import json
from dataclasses import replace
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pytest
from fakes import built_app

from hearth import storage
from hearth.cli import DEFAULT_PUBLIC_PORT, build_parser
from hearth.config import PROJECT_ROOT
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.resident.identity import CharacterLine, Identity
from hearth.site.pages import load_page_context
from hearth.site.web import HOST, render_letters_page, start_page_server
from hearth.town.clock import ManualClock
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
RESIDENT = Identity("Juniper", "raccoon", (CharacterLine("Juniper mends things."),))
NOW = datetime(2026, 11, 30, 15).astimezone()


@pytest.fixture
def town(tmp_path):
    """A database, and the owner's page context and a visitor's for it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    owner = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW), allowance=3.0)
    yield conn, owner, replace(owner, visitor=True)
    conn.close()


@pytest.fixture
def public(town, tmp_path):
    """The public view, served as hearth serves it, with the app built."""
    _, _, visitor = town
    server = start_page_server(visitor, port=0, app=built_app(tmp_path / "dist"))
    yield server
    server.shutdown()
    server.server_close()


def get(server, path):
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


def post(server, path, fields):
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        connection.request(
            "POST",
            path,
            body=urlencode(fields),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": f"http://{HOST}:{server.server_port}",
            },
        )
        response = connection.getresponse()
        return response.status
    finally:
        connection.close()


# --- What is served ------------------------------------------------------------------


@pytest.mark.parametrize(
    "path", ["/note", "/api/note", "/api/note?hide=1", "/friends", "/friends?q=moss"]
)
def test_the_owner_s_pages_are_not_in_the_public_view(public, path):
    status, _ = get(public, path)
    assert status == 404


@pytest.mark.parametrize(
    "path", ["/", "/self", "/days", "/memories", "/details", "/letters"]
)
def test_the_public_pages_are_served(public, path):
    status, _ = get(public, path)
    assert status == 200


@pytest.mark.parametrize(
    "path", ["/api/note", "/api/craft", "/api/hide", "/friends", "/note"]
)
def test_nothing_can_be_sent_to_the_public_view(town, public, path):
    conn, _, visitor = town
    fields = {"token": visitor.token, "note": "Hello!", "action": "revoke"}
    assert post(public, path, fields) == 404
    assert Letters(conn).latest() == []


def test_the_public_menu_has_the_letters_and_none_of_the_owner_s_pages(town):
    _, owner, visitor = town
    page = render_letters_page(visitor)
    assert '<a href="/letters" aria-current="page">Letters</a>' in page
    assert 'href="/note"' not in page
    assert 'href="/friends"' not in page
    page = render_letters_page(owner)
    assert 'href="/note"' in page
    assert 'href="/friends"' in page


def test_the_app_s_data_in_the_public_view_leaves_out_what_is_the_owner_s(public):
    status, body = get(public, "/api/details")
    assert status == 200
    assert json.loads(body)["told"] is None
    status, body = get(public, "/api/frame")
    assert status == 200
    paths = [link["path"] for link in json.loads(body)["menu"]]
    assert "/letters" in paths
    assert "/note" not in paths
    assert "/friends" not in paths


def test_the_public_view_is_served_on_its_own_port_by_default():
    args = build_parser().parse_args(["run"])
    assert args.public_port == DEFAULT_PUBLIC_PORT
    assert (
        build_parser().parse_args(["run", "--public-port", "9000"]).public_port == 9000
    )


# --- The letters ---------------------------------------------------------------------


def test_the_letters_page_shows_only_what_everyone_may_see(town):
    conn, _, visitor = town
    letters = Letters(conn)
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    mine = letters.leave(KEEPER, NOW - timedelta(hours=4), "Hello from the Keeper.")
    theirs = letters.leave(mossy.id, NOW - timedelta(hours=3), "Hello from Mossy.")
    letters.screened(theirs, True, NOW)
    held = letters.leave(mossy.id, NOW - timedelta(hours=2), "Call me on 555-0100.")
    letters.screened(held, False, NOW, "shares a phone number")
    letters.leave(mossy.id, NOW - timedelta(hours=1), "Not checked yet.")
    letters.mark_read([mine, theirs], NOW)
    letters.reply([theirs], NOW, "Hello, Mossy.")
    page = render_letters_page(visitor)
    assert "from the Keeper" in page
    assert "Hello from the Keeper." in page
    assert "from Mossy" in page
    assert "Juniper wrote back to Mossy" in page
    assert "555-0100" not in page
    assert "Not checked yet." not in page
    assert "Writing to Juniper needs an invite." in page
    assert "<form" not in page
    assert 'class="hide"' not in page
