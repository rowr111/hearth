"""The front door and hearth together: what hearth sends it, served as hearth's
own public view serves it; and what comes in at the door, done by hearth and
answered."""

import json
from contextlib import closing
from dataclasses import replace

from fakes import NOW, RESIDENT, TOWN, built_app
from front_door import (
    COOKIE,
    NEEDS_PHP,
    PHP,
    SECRET,
    ask,
    device_of,
    enqueue,
    free_port,
    log_in,
    owner_link,
    paired_device,
    pairing,
    queued,
    signed,
    wait_for,
)

from hearth import storage
from hearth.frontdoor.devices import PAIR, Devices
from hearth.frontdoor.local import start_front_door
from hearth.frontdoor.sending import Sender
from hearth.languages import LANGUAGES
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.site.context import Viewer, load_page_context
from hearth.site.paths import APP_PAGES
from hearth.site.routes import OWNERS_PAGES, PUBLIC_DATA
from hearth.site.web import start_page_server
from hearth.town.clock import ManualClock

pytestmark = NEEDS_PHP


def test_what_hearth_sends_it_is_served_as_the_public_view_serves_it(tmp_path):
    """The front door run as `hearth front-door serve` runs it, sent a round by
    hearth's sender, beside the public view, made from the same database."""
    database = tmp_path / "hearth.sqlite3"
    conn = storage.connect(database)
    Letters(conn).leave(KEEPER, NOW, "Good morning, Juniper.")
    context = load_page_context(database, TOWN, RESIDENT, ManualClock(NOW))
    app = built_app(tmp_path / "dist")
    anyone = replace(context, viewer=Viewer(person=None))
    public = start_page_server(anyone, 0, app)
    port = free_port()
    door = start_front_door(PHP, tmp_path / "door", SECRET, port)
    try:
        wait_for(port)
        with closing(
            Sender(f"http://127.0.0.1:{port}", SECRET, context, app)
        ) as sender:
            sender.send_round()
        pages = sorted(APP_PAGES - OWNERS_PAGES)
        shell = ["/style.css", "/api/town/art", "/api/town/map", *app.files]
        for path in [*pages, *shell, *PUBLIC_DATA]:
            for language in LANGUAGES:
                asks = {"Accept-Language": language}
                status, headers, body = ask(port, path, headers=asks)
                assert status == 200, path
                there, theirs, served = ask(public.server_port, path, headers=asks)
                assert (status, body) == (there, served), path
                assert headers["Content-Type"] == theirs["Content-Type"], path
                if path in pages:
                    policy = theirs["Content-Security-Policy"]
                    assert headers["Content-Security-Policy"] == policy
        letters = json.loads(ask(port, "/api/letters")[2])
        assert "Good morning, Juniper." in json.dumps(letters)
    finally:
        door.terminate()
        door.wait(timeout=10)
        public.shutdown()
        public.server_close()
        conn.close()


def test_a_note_left_at_the_front_door_reaches_the_mailbox_and_is_answered(tmp_path):
    """A friend's note, queued at the front door as its form will queue it, done by
    hearth at its next turn there, and its answer kept at the front door."""
    database = tmp_path / "hearth.sqlite3"
    conn = storage.connect(database)
    mossy = People(conn).add("Mossy", NOW)
    context = load_page_context(database, TOWN, RESIDENT, ManualClock(NOW))
    folder, port = tmp_path / "door", free_port()
    door = start_front_door(PHP, folder, SECRET, port)
    try:
        wait_for(port)
        note = ["/api/note", mossy.id, "ja", {"note": "Hello from the door!"}]
        (queued_id,) = enqueue(folder, note)
        app = built_app(tmp_path / "dist")
        with closing(
            Sender(f"http://127.0.0.1:{port}", SECRET, context, app)
        ) as sender:
            sender.send_round()
        [sent] = Letters(conn).waiting_to_screen()
        assert (sent.person, sent.text) == (mossy.id, "Hello from the door!")
        (kept,) = queued(folder)
        # Said to the friend, in the language they wrote from, with their note.
        japanese = replace(context, language="ja").words
        assert (kept["id"], json.loads(kept["answer"])) == (
            queued_id,
            {
                "status": 200,
                "body": {
                    "said": japanese.say("note.sent_yours"),
                    "letter": sent.id,
                    "checked": japanese.say("note.checked_yours"),
                },
            },
        )
    finally:
        door.terminate()
        door.wait(timeout=10)
        conn.close()


def test_the_owner_s_note_at_the_front_door_is_done_and_answered_with_their_view(
    tmp_path,
):
    """The owner, logged in at the front door, leaves a note there: hearth does it at
    its next turn, and the owner's page is told; the owner watching, hearth sends
    their view, which the front door gives them alone."""
    database = tmp_path / "hearth.sqlite3"
    conn = storage.connect(database)
    paired_device(conn)
    context = load_page_context(database, TOWN, RESIDENT, ManualClock(NOW))
    folder, port = tmp_path / "door", free_port()
    door = start_front_door(PHP, folder, SECRET, port)
    app = built_app(tmp_path / "dist")
    sender = Sender(f"http://127.0.0.1:{port}", SECRET, context, app)
    try:
        wait_for(port)
        sender.send_round()
        owner = {"Cookie": f"{COOKIE}={device_of(log_in(port, owner_link(folder))[1])}"}
        sent = {
            **owner,
            "Origin": f"http://127.0.0.1:{port}",
            "Content-Type": "application/json",
        }
        note = signed({"note": "Hello from the door."}, "/api/note")
        fields = json.dumps({**note, "token": ""}).encode()
        status, _, body = ask(port, "/api/note", "POST", sent, fields)
        assert status == 202
        item = json.loads(body)["queued"]
        sender.send_round()
        status, _, body = ask(port, f"/api/answer?id={item}", headers=owner)
        assert (status, json.loads(body)) == (
            200,
            {"said": "Your note is in the mailbox."},
        )
        assert [letter.text for letter in Letters(conn).latest()] == [
            "Hello from the door."
        ]
        sender.send_round()
        menu = json.loads(ask(port, "/api/frame", headers=owner)[2])["menu"]
        assert "/friends" in [link["path"] for link in menu]
        menu = json.loads(ask(port, "/api/frame")[2])["menu"]
        assert "/friends" not in [link["path"] for link in menu]
    finally:
        sender.close()
        door.terminate()
        door.wait(timeout=10)
        conn.close()


def test_an_invite_made_at_the_front_door_logs_the_friend_in(tmp_path):
    """The owner invites someone new at the front door: hearth keeps them, by the
    username it checked, and the front door makes the link that logs them in."""
    database = tmp_path / "hearth.sqlite3"
    conn = storage.connect(database)
    paired_device(conn)
    context = load_page_context(database, TOWN, RESIDENT, ManualClock(NOW))
    folder, port = tmp_path / "door", free_port()
    door = start_front_door(PHP, folder, SECRET, port)
    app = built_app(tmp_path / "dist")
    sender = Sender(f"http://127.0.0.1:{port}", SECRET, context, app)
    try:
        wait_for(port)
        sender.send_round()
        owner = {"Cookie": f"{COOKIE}={device_of(log_in(port, owner_link(folder))[1])}"}
        sent = {
            **owner,
            "Origin": f"http://127.0.0.1:{port}",
            "Content-Type": "application/json",
        }
        invite = signed({"username": " Moss "}, "/api/invite")
        fields = json.dumps({**invite, "token": ""}).encode()
        item = json.loads(ask(port, "/api/invite", "POST", sent, fields)[2])["queued"]
        sender.send_round()
        status, _, body = ask(port, f"/api/answer?id={item}", headers=owner)
        answer = json.loads(body)
        (moss,) = People(conn).everyone()
        assert (status, answer["person"], answer["name"]) == (200, moss.id, "Moss")
        token = answer["link"].split("invite=")[1]
        friend = {"Cookie": f"{COOKIE}={device_of(log_in(port, token)[1])}"}
        assert json.loads(ask(port, "/api/me", headers=friend)[2])["name"] == "Moss"
    finally:
        sender.close()
        door.terminate()
        door.wait(timeout=10)
        conn.close()


def test_a_device_paired_at_the_front_door_signs_the_owner_s_forms(tmp_path):
    """The owner types a code made at home into the front door's Friends page:
    hearth pairs the device, which then signs their forms there, and those hearth
    does; a form it did not sign is refused, and not done."""
    database = tmp_path / "hearth.sqlite3"
    conn = storage.connect(database)
    context = load_page_context(database, TOWN, RESIDENT, ManualClock(NOW))
    code = Devices(conn).new_code("phone", NOW)
    folder, port = tmp_path / "door", free_port()
    door = start_front_door(PHP, folder, SECRET, port)
    app = built_app(tmp_path / "dist")
    sender = Sender(f"http://127.0.0.1:{port}", SECRET, context, app)
    try:
        wait_for(port)
        sender.send_round()
        owner = {"Cookie": f"{COOKIE}={device_of(log_in(port, owner_link(folder))[1])}"}
        sent = {
            **owner,
            "Origin": f"http://127.0.0.1:{port}",
            "Content-Type": "application/json",
        }

        def done(path, fields):
            """What hearth answered to `fields`, sent to `path` at the front door."""
            body = json.dumps({**fields, "token": ""}).encode()
            item = json.loads(ask(port, path, "POST", sent, body)[2])["queued"]
            sender.send_round()
            status, _, said = ask(port, f"/api/answer?id={item}", headers=owner)
            return status, json.loads(said)

        status, answer = done(PAIR, pairing(code))
        assert (status, answer["device"]) == (200, "1")
        assert answer["said"] == "This device is paired as phone."
        note = signed({"note": "Paired."}, "/api/note")
        assert done("/api/note", note)[0] == 200
        assert done("/api/note", {"note": "Not signed."})[0] == 403
        assert [letter.text for letter in Letters(conn).latest()] == ["Paired."]
    finally:
        sender.close()
        door.terminate()
        door.wait(timeout=10)
        conn.close()
