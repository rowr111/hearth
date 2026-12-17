import http.client
import json
from dataclasses import replace

import pytest
from fakes import NOW, RESIDENT, TOWN, built_app

from hearth import storage
from hearth.cli import DEFAULT_PUBLIC_PORT, build_parser
from hearth.mail.letters import Letters
from hearth.site.api.frame import me
from hearth.site.context import Viewer, load_page_context
from hearth.site.web import HOST, start_page_server
from hearth.town.clock import ManualClock


@pytest.fixture
def town(tmp_path):
    """A database, and the owner's page context and a visitor's for it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    loaded = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    owner = replace(loaded, allowance=3.0)
    yield conn, owner, replace(owner, viewer=Viewer(person=None))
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
            body=json.dumps(fields),
            headers={
                "Content-Type": "application/json",
                "Origin": f"http://{HOST}:{server.server_port}",
            },
        )
        response = connection.getresponse()
        return response.status
    finally:
        connection.close()


# --- What is served ------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/note",
        "/api/note",
        "/api/note?hide=1",
        "/friends",
        "/friends?q=moss",
        "/api/friends",
        "/api/friends?q=moss&revoke=x",
    ],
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
    "path",
    ["/api/note", "/api/craft", "/api/hide", "/api/revoke", "/note"],
)
def test_nothing_can_be_sent_to_the_public_view(town, public, path):
    conn, _, visitor = town
    fields = {"token": visitor.token, "note": "Hello!", "person": "x"}
    assert post(public, path, fields) == 404
    assert Letters(conn).latest() == []


def test_the_app_s_data_in_the_public_view_leaves_out_what_is_the_owner_s(public):
    status, body = get(public, "/api/details")
    assert status == 200
    assert json.loads(body)["told"] is None
    # The letters are everyone's, with nothing on them for sending anything.
    status, body = get(public, "/api/letters")
    assert status == 200
    assert "token" not in json.loads(body)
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


def test_who_is_logged_in_here_is_the_owner_and_in_the_public_view_no_one(town, public):
    _, owner, visitor = town
    assert me(owner) == {"name": owner.names.keeper}
    assert me(visitor) == {"name": None}
    status, body = get(public, "/api/me")
    assert (status, json.loads(body)) == (200, {"name": None})
