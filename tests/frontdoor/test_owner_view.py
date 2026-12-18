"""The owner's and friends' own views at the front door: their forms and searches
queued for hearth, revoking, a friend's notes and gifts counted, and data wanted
while looked at."""

import copy
import hashlib
import json
import os
import sqlite3
import time

import pytest
from front_door import (
    COOKIE,
    FRIEND,
    NEEDS_PHP,
    NO_ONE,
    SHELL,
    ask,
    device_of,
    door_constant,
    enqueue,
    invite,
    log_in,
    me,
    owner_link,
    push,
    queued,
    revoke,
    used_up,
)

pytestmark = NEEDS_PHP

QUEUE = "/from-hearth/queue"
PUBLIC_VIEW = {"en": {"/api/frame": '{"menu": "everyone"}'}}
# The owner's view, with an empty object in it, which must stay one.
OWNER_VIEW = {
    "en": {
        "/api/frame": '{"menu": "the owner"}',
        "/api/note": '{"page": "note", "nothing": {}}',
        "/api/friends": '{"page": "friends"}',
    }
}


@pytest.fixture
def owner(front_door, tmp_path):
    """A device the owner is logged in on, once hearth sent the shell: its token."""
    push(front_door, "/from-hearth/shell", SHELL)
    return device_of(log_in(front_door, owner_link(tmp_path))[1])


@pytest.fixture
def friend(front_door, tmp_path):
    """A device a friend is logged in on: its token."""
    return device_of(log_in(front_door, invite(tmp_path))[1])


def on(device, **more):
    """The headers a request from `device` comes with (none for no one's)."""
    return {**({"Cookie": f"{COOKIE}={device}"} if device else {}), **more}


def form(port, device, path, fields, **headers):
    """Send a form, as the owner's page does, from `device`."""
    sent = on(
        device,
        **{
            "Origin": f"http://127.0.0.1:{port}",
            "Content-Type": "application/json",
            **headers,
        },
    )
    body = fields if isinstance(fields, bytes) else json.dumps(fields).encode()
    return ask(port, path, "POST", sent, body)


def turn(port, answers=None, revoked=None):
    """Hearth's turn at the queue: what the front door answers."""
    sent = {"answers": answers or {}, "revoked": revoked or []}
    status, said = push(port, QUEUE, sent)
    assert status == 200
    return said


def queued_id(answer):
    status, _, body = answer
    assert status == 202
    return json.loads(body)["queued"]


def away(folder):
    """Make hearth's last push long enough ago that it is away."""
    long_ago = time.time() - door_constant("from_hearth.php", "AWAY_AFTER_SECONDS") - 2
    os.utime(folder / "last-push.txt", (long_ago, long_ago))


def test_the_owner_s_pages_and_view_are_theirs_alone(front_door, owner, friend):
    push(
        front_door,
        "/from-hearth/data",
        {"data": PUBLIC_VIEW, "views": {"keeper": OWNER_VIEW}},
    )
    for page in ("/note", "/friends"):
        assert ask(front_door, page, headers=on(owner))[2] == SHELL["page"]
    assert (
        ask(front_door, "/api/frame", headers=on(owner))[2] == '{"menu": "the owner"}'
    )
    assert (
        ask(front_door, "/api/note", headers=on(owner))[2]
        == OWNER_VIEW["en"]["/api/note"]
    )
    for someone in (friend, None):
        for path in ("/note", "/friends", "/api/note", "/api/friends"):
            assert ask(front_door, path, headers=on(someone))[0] == 404
        assert ask(front_door, "/api/frame", headers=on(someone))[2] == (
            '{"menu": "everyone"}'
        )


def test_the_owner_s_view_alone_may_be_sent_and_only_its_own_paths(front_door, owner):
    owners = {"views": {"keeper": OWNER_VIEW}}
    assert push(front_door, "/from-hearth/data", owners)[0] == 200
    not_theirs = {"views": {"keeper": {"en": {"/api/me": "{}"}}}}
    assert push(front_door, "/from-hearth/data", not_theirs)[0] == 400


def test_the_owner_s_view_is_not_given_once_it_is_old(front_door, tmp_path, owner):
    push(
        front_door,
        "/from-hearth/data",
        {"data": PUBLIC_VIEW, "views": {"keeper": OWNER_VIEW}},
    )
    frame = tmp_path / "sent-views" / "keeper" / "en" / "frame.json"
    long_ago = time.time() - 91
    os.utime(frame, (long_ago, long_ago))
    assert (
        ask(front_door, "/api/frame", headers=on(owner))[2]
        == PUBLIC_VIEW["en"]["/api/frame"]
    )
    # Hearth sends it again while the owner is watching.
    push(front_door, "/from-hearth/data", {"views": {"keeper": OWNER_VIEW}})
    assert (
        ask(front_door, "/api/frame", headers=on(owner))[2]
        == OWNER_VIEW["en"]["/api/frame"]
    )


def test_a_view_not_sent_for_a_while_is_deleted(front_door, tmp_path):
    push(front_door, DATA, {"views": {"keeper": OWNER_VIEW, FRIEND: MOSSYS}})
    views = tmp_path / "sent-views"
    # The owner stopped watching ten minutes ago; the friend is still watching.
    long_ago = time.time() - 10 * 60
    for piece in (views / "keeper").rglob("*.json"):
        os.utime(piece, (long_ago, long_ago))
    push(front_door, DATA, {"data": EVERYONE})
    assert not (views / "keeper").exists()
    assert (views / FRIEND / "en" / "letters.json").is_file()


def test_hearth_is_told_who_is_watching(front_door, tmp_path):
    push(front_door, "/from-hearth/shell", SHELL)
    assert turn(front_door)["watching"] == []
    device = device_of(log_in(front_door, owner_link(tmp_path))[1])
    assert turn(front_door)["watching"] == ["keeper"]
    # Friends too, each once, however many devices they watch on.
    for _ in range(2):
        log_in(front_door, invite(tmp_path))
    assert turn(front_door)["watching"] == [FRIEND, "keeper"]
    conn = sqlite3.connect(tmp_path / "store.sqlite3")
    with conn:
        conn.execute("UPDATE sessions SET seen_at = seen_at - 120000")
    conn.close()
    assert turn(front_door)["watching"] == []
    # Back again: anything asked from their device.
    me(front_door, device)
    assert turn(front_door)["watching"] == ["keeper"]
    # A friend revoked is not watching.
    friend = device_of(log_in(front_door, invite(tmp_path))[1])
    me(front_door, friend)
    revoke(tmp_path, FRIEND)
    assert turn(front_door)["watching"] == ["keeper"]


def test_the_owner_s_form_is_queued_and_answered_once_hearth_has(
    front_door, tmp_path, owner
):
    item = queued_id(form(front_door, owner, "/api/note", {"note": "Hi!", "token": ""}))
    (kept,) = queued(tmp_path)
    assert {key: kept[key] for key in ("id", "kind", "method", "person", "device")} == {
        "id": item,
        "kind": "/api/note",
        "method": "POST",
        "person": "keeper",
        "device": hashlib.sha256(owner.encode()).hexdigest(),
    }
    # The token hearth's own page sends its forms with stays out of the queue.
    assert json.loads(kept["fields"]) == {"note": "Hi!"}
    asking = f"/api/answer?id={item}"
    assert queued_id(ask(front_door, asking, headers=on(owner))) == item
    said = {"said": "It is in the mailbox.", "nothing": {}}
    turn(front_door, {item: {"status": 200, "body": said}})
    status, headers, body = ask(front_door, asking, headers=on(owner))
    assert (status, headers["Content-Type"]) == (200, "application/json")
    assert json.loads(body) == said
    assert '"nothing":{}' in body
    # Hearth's refusal, as hearth's own page gives it.
    item = queued_id(form(front_door, owner, "/api/hide", {"letter": "9"}))
    refused = {"refused": ["That letter is no longer shown."]}
    turn(front_door, {item: {"status": 409, "body": refused}})
    status, _, body = ask(front_door, f"/api/answer?id={item}", headers=on(owner))
    assert (status, json.loads(body)) == (409, refused)


def test_an_answer_is_told_only_to_the_device_that_asked(front_door, tmp_path, owner):
    item = queued_id(form(front_door, owner, "/api/note", {"note": "Hi!"}))
    turn(front_door, {item: {"status": 200, "body": {"said": "Done."}}})
    another = device_of(log_in(front_door, owner_link(tmp_path))[1])
    for device in (another, None):
        assert ask(front_door, f"/api/answer?id={item}", headers=on(device))[0] == 404


def test_a_form_is_refused_while_hearth_is_away_and_taken_once_it_is_back(
    front_door, tmp_path, owner
):
    away(tmp_path)
    status, _, body = form(front_door, owner, "/api/note", {"note": "Hi!"})
    [said] = json.loads(body)["refused"]
    assert (status, bool(said)) == (503, True)
    assert queued(tmp_path) == []
    # Back again: taken, with what the app says while it waits, asked again too.
    turn(front_door)
    status, _, body = form(front_door, owner, "/api/note", {"note": "Hi!"})
    taken = json.loads(body)
    assert status == 202
    assert taken["waiting"]
    asking = f"/api/answer?id={taken['queued']}"
    status, _, body = ask(front_door, asking, headers=on(owner))
    assert (status, json.loads(body)["waiting"]) == (202, taken["waiting"])


@pytest.mark.parametrize(
    ("who", "fields", "headers", "status"),
    [
        (None, {"note": "Hi"}, {}, 404),
        ("friend", {"note": "Hi"}, {"Origin": "https://elsewhere.example"}, 403),
        ("owner", {"note": "Hi"}, {"Origin": "https://elsewhere.example"}, 403),
        ("owner", {"note": "Hi"}, {"Origin": "null"}, 403),
        ("owner", {"note": "Hi"}, {"Sec-Fetch-Site": "cross-site"}, 403),
        ("friend", {"note": "Hi"}, {"Sec-Fetch-Site": "same-site"}, 403),
        ("owner", {"note": "Hi"}, {"Content-Type": "text/plain"}, 415),
        ("owner", b"not json", {}, 400),
        ("owner", ["Hi"], {}, 400),
        ("owner", {str(n): "" for n in range(6)}, {}, 400),
        ("owner", {"note": 1}, {}, 400),
        ("owner", {"note": "x" * 17_000}, {}, 400),
    ],
)
def test_only_the_door_s_own_page_sends_forms_for_someone_logged_in(
    front_door, tmp_path, owner, friend, who, fields, headers, status
):
    device = {"owner": owner, "friend": friend, None: None}[who]
    assert form(front_door, device, "/api/note", fields, **headers)[0] == status
    assert queued(tmp_path) == []


def test_revoking_a_friend_at_the_door_waits_for_hearth(
    front_door, tmp_path, owner, friend
):
    # Only hearth can check the owner's signature, so the friend stays logged in
    # until hearth revokes them.
    queued_id(form(front_door, owner, "/api/revoke", {"person": FRIEND}))
    assert me(front_door, friend)["name"] == "Mossy"
    assert [item["kind"] for item in queued(tmp_path)] == ["/api/revoke"]
    turn(front_door, revoked=[FRIEND])
    assert me(front_door, friend) == NO_ONE


def test_pairing_the_owner_s_device_is_left_to_hearth(
    front_door, tmp_path, owner, friend
):
    # The front door cannot check it, so hearth is given it, from the owner alone.
    pairing = {"signed": "0.1764590400000.nonce.signature"}
    queued_id(form(front_door, owner, "/api/pair", pairing))
    assert form(front_door, friend, "/api/pair", pairing)[0] == 404
    assert [(item["kind"], item["person"]) for item in queued(tmp_path)] == [
        ("/api/pair", "keeper")
    ]


def test_a_friend_revoked_at_home_is_logged_out_at_hearth_s_next_turn(
    front_door, friend
):
    turn(front_door)
    assert me(front_door, friend)["name"] == "Mossy"
    turn(front_door, revoked=[FRIEND])
    assert me(front_door, friend) == NO_ONE


def test_the_owner_s_search_or_question_is_asked_of_hearth(
    front_door, tmp_path, owner, friend
):
    push(front_door, "/from-hearth/data", {"views": {"keeper": OWNER_VIEW}})
    item = queued_id(ask(front_door, "/api/friends?q=moss", headers=on(owner)))
    # Asked again soon, as the page asks every two seconds: the same asking.
    assert queued_id(ask(front_door, "/api/friends?q=moss", headers=on(owner))) == item
    queued_id(
        ask(front_door, f"/api/friends?q=moss&revoke={FRIEND}&x=1", headers=on(owner))
    )
    queued_id(ask(front_door, "/api/note?hide=4", headers=on(owner)))
    asked = [
        (row["kind"], row["method"], json.loads(row["fields"]))
        for row in queued(tmp_path)
    ]
    assert asked == [
        ("/api/friends", "GET", {"q": "moss"}),
        ("/api/friends", "GET", {"q": "moss", "revoke": FRIEND}),
        ("/api/note", "GET", {"hide": "4"}),
    ]
    # Without either, the owner's view, as sent.
    assert (
        ask(front_door, "/api/friends", headers=on(owner))[2] == '{"page": "friends"}'
    )
    turn(front_door, {item: {"status": 200, "body": {"found": ["Mossy"]}}})
    status, _, body = ask(front_door, f"/api/answer?id={item}", headers=on(owner))
    assert (status, json.loads(body)) == (200, {"found": ["Mossy"]})
    for someone in (friend, None):
        assert ask(front_door, "/api/friends?q=moss", headers=on(someone))[0] == 404


def test_a_search_asked_before_a_form_was_answered_is_asked_again(front_door, owner):
    search = "/api/friends?q=moss"
    before = queued_id(ask(front_door, search, headers=on(owner)))
    revoking = queued_id(form(front_door, owner, "/api/revoke", {"person": FRIEND}))
    # Not yet answered: the same asking.
    assert queued_id(ask(front_door, search, headers=on(owner))) == before
    turn(front_door, {revoking: {"status": 200, "body": {"said": "Revoked."}}})
    after = queued_id(ask(front_door, search, headers=on(owner)))
    assert after != before
    assert queued_id(ask(front_door, search, headers=on(owner))) == after


def test_a_take_down_asked_in_an_open_month_keeps_the_month(
    front_door, tmp_path, owner
):
    push(front_door, "/from-hearth/data", {"views": {"keeper": OWNER_VIEW}})
    queued_id(ask(front_door, "/api/note?hide=4&month=2026-11", headers=on(owner)))
    (kept,) = queued(tmp_path)
    assert json.loads(kept["fields"]) == {"hide": "4", "month": "2026-11"}
    # A month alone is not a question: it is not asked of hearth.
    assert ask(front_door, "/api/note?month=2026-11", headers=on(owner))[0] != 202
    assert len(queued(tmp_path)) == 1


def test_the_picker_goes_back_to_the_owner_s_pages_for_the_owner_alone(
    front_door, owner, friend
):
    picking = "/language?to=en&back=/friends%3Fq%3Dmoss"
    back = "/friends?q=moss"
    assert ask(front_door, picking, headers=on(owner))[1]["Location"] == back
    for someone in (friend, None):
        assert ask(front_door, picking, headers=on(someone))[1]["Location"] == "/"


def answer_to(port, device, item):
    status, _, body = ask(port, f"/api/answer?id={item}", headers=on(device))
    return status, json.loads(body)


def invites(folder):
    conn = sqlite3.connect(folder / "store.sqlite3")
    try:
        return conn.execute("SELECT person, name FROM invites ORDER BY id").fetchall()
    finally:
        conn.close()


def test_an_invite_s_link_is_made_once_hearth_has_kept_the_friend(
    front_door, tmp_path, owner
):
    item = queued_id(form(front_door, owner, "/api/invite", {"username": "Moss"}))
    said = {"said": "Moss's invite is made.", "person": FRIEND, "name": "Moss"}
    turn(front_door, {item: {"status": 200, "body": said}})
    status, answer = answer_to(front_door, owner, item)
    link = answer.pop("link")
    assert (status, answer) == (200, said)
    assert link.startswith(f"http://127.0.0.1:{front_door}/welcome?invite=")
    # Given once: not again, nor kept.
    assert "link" not in answer_to(front_door, owner, item)[1]
    token = link.split("invite=")[1]
    assert token.encode() not in (tmp_path / "store.sqlite3").read_bytes()
    device = device_of(log_in(front_door, token)[1])
    assert me(front_door, device)["name"] == "Moss"


def test_a_new_link_stops_the_one_before_but_keeps_its_devices_in(
    front_door, tmp_path, owner
):
    before = invite(tmp_path)
    device = device_of(log_in(front_door, before)[1])
    item = queued_id(form(front_door, owner, "/api/link", {"person": FRIEND}))
    said = {"said": "A new link for Mossy.", "person": FRIEND, "name": "Mossy"}
    turn(front_door, {item: {"status": 200, "body": said}})
    token = answer_to(front_door, owner, item)[1]["link"].split("invite=")[1]
    assert log_in(front_door, before)[0] == 404
    assert me(front_door, device)["name"] == "Mossy"
    # Its devices counted afresh.
    for _ in range(3):
        assert log_in(front_door, token)[0] == 303
    assert log_in(front_door, token)[0] == 403


def test_a_new_link_can_log_out_the_devices_the_one_before_logged_in(
    front_door, tmp_path, owner
):
    before = invite(tmp_path)
    device = device_of(log_in(front_door, before)[1])
    item = queued_id(
        form(front_door, owner, "/api/link", {"person": FRIEND, "devices": "log_out"})
    )
    said = {
        "said": "A new link for Mossy, the old devices logged out.",
        "person": FRIEND,
        "name": "Mossy",
        "devices": "logged_out",
    }
    turn(front_door, {item: {"status": 200, "body": said}})
    # Logged out only once the new link is made, with it.
    assert me(front_door, device)["name"] == "Mossy"
    token = answer_to(front_door, owner, item)[1]["link"].split("invite=")[1]
    assert me(front_door, device) == NO_ONE
    assert log_in(front_door, before)[0] == 404
    assert log_in(front_door, token)[0] == 303


def test_no_link_is_made_for_a_refusal_or_an_answer_naming_no_friend(
    front_door, tmp_path, owner
):
    refusing = queued_id(form(front_door, owner, "/api/invite", {"username": "admin"}))
    naming = queued_id(form(front_door, owner, "/api/invite", {"username": "Moss"}))
    turn(
        front_door,
        {
            refusing: {"status": 400, "body": {"refused": ["That cannot be one."]}},
            naming: {"status": 200, "body": {"said": "Made.", "person": "someone"}},
        },
    )
    assert answer_to(front_door, owner, refusing) == (
        400,
        {"refused": ["That cannot be one."]},
    )
    assert answer_to(front_door, owner, naming) == (
        200,
        {"said": "Made.", "person": "someone"},
    )
    assert invites(tmp_path) == [("keeper", None)]


# --- A friend's view -----------------------------------------------------------------

DATA = "/from-hearth/data"
# Another friend; what everyone sees, and what of it is Mossy's alone.
BEA = "5d1e2f3a-4b5c-4d6e-8f70-8192a3b4c5d6"
EVERYONE = {
    "en": {
        "/api/frame": '{"menu": "everyone"}',
        "/api/letters": '{"page": "the letters"}',
        "/api/town/cards": '{"board": "to read"}',
    }
}
MOSSYS = {
    "en": {
        "/api/letters": '{"page": "the letters, with Mossy\'s form"}',
        "/api/town/cards": '{"board": "to answer on Letters"}',
    }
}


def test_a_friend_s_view_is_theirs_alone(front_door, tmp_path, friend):
    push(front_door, DATA, {"data": EVERYONE, "views": {FRIEND: MOSSYS}})
    for path in ("/api/letters", "/api/town/cards"):
        assert ask(front_door, path, headers=on(friend))[2] == MOSSYS["en"][path]
    # The rest of what they see is what everyone sees.
    frame = ask(front_door, "/api/frame", headers=on(friend))[2]
    assert frame == EVERYONE["en"]["/api/frame"]
    # Another friend never sees it: until hearth sends theirs, they see everyone's.
    bea = device_of(log_in(front_door, invite(tmp_path, BEA, "Bea"))[1])
    letters = ask(front_door, "/api/letters", headers=on(bea))[2]
    assert letters == EVERYONE["en"]["/api/letters"]
    for path in ("/api/letters", "/api/town/cards"):
        assert ask(front_door, path)[2] == EVERYONE["en"][path]


def test_a_friend_s_view_may_be_sent_with_only_their_own_paths(front_door, tmp_path):
    assert push(front_door, DATA, {"views": {FRIEND: MOSSYS}})[0] == 200
    for views in (
        {FRIEND: {"en": {"/api/note": "{}"}}},
        {FRIEND: {"en": {"/api/frame": "{}"}}},
        {FRIEND: ["not a view"]},
        {"../sent": MOSSYS},
        {"someone": MOSSYS},
        [MOSSYS],
    ):
        assert push(front_door, DATA, {"views": views})[0] == 400
    # Kept apart, in a folder named by whom it is for, and nothing else.
    assert [folder.name for folder in (tmp_path / "sent-views").iterdir()] == [FRIEND]


def test_a_friend_s_view_is_not_given_once_it_is_old(front_door, tmp_path, friend):
    push(front_door, DATA, {"views": {FRIEND: MOSSYS}})
    letters = tmp_path / "sent-views" / FRIEND / "en" / "letters.json"
    long_ago = time.time() - 91
    os.utime(letters, (long_ago, long_ago))
    assert ask(front_door, "/api/letters", headers=on(friend))[0] == 503
    push(front_door, DATA, {"views": {FRIEND: MOSSYS}})
    assert ask(front_door, "/api/letters", headers=on(friend))[0] == 200


def test_while_hearth_is_away_what_was_sent_is_given_however_old(
    front_door, tmp_path, owner, friend
):
    piece = "/api/writing?work=12"
    everyone = {"en": {**EVERYONE["en"], piece: '{"text": "A poem"}'}}
    views = {"keeper": OWNER_VIEW, FRIEND: MOSSYS}
    push(front_door, DATA, {"data": everyone, "views": views})
    long_ago = time.time() - 10 * 60
    for kept in ("sent", "sent-views"):
        for piece_file in (tmp_path / kept).rglob("*.json"):
            os.utime(piece_file, (long_ago, long_ago))
    away(tmp_path)
    for device, path, given in (
        (owner, "/api/frame", OWNER_VIEW),
        (owner, "/api/note", OWNER_VIEW),
        (friend, "/api/letters", MOSSYS),
        (None, piece, everyone),
    ):
        assert ask(front_door, path, headers=on(device))[2] == given["en"][path]


# --- A month of earlier letters -----------------------------------------------------

MONTH = "/api/letters?month=2026-11"
NOTE_MONTH = "/api/note?month=2026-11"


def asked_ago(folder, milliseconds):
    """Make everything wanted in `folder` asked `milliseconds` earlier."""
    conn = sqlite3.connect(folder / "store.sqlite3")
    with conn:
        conn.execute("UPDATE wanted SET asked_at = asked_at - ?", (milliseconds,))
    conn.close()


def test_a_month_is_given_once_hearth_sends_it_while_it_is_wanted(front_door, tmp_path):
    assert turn(front_door)["wanted"] == []
    # Not here until hearth sends it, which it does once it is wanted.
    assert ask(front_door, MONTH)[0] == 503
    assert turn(front_door)["wanted"] == [{"person": "", "path": MONTH}]
    push(front_door, DATA, {"data": {"en": {MONTH: '{"page": "November"}'}}})
    assert ask(front_door, MONTH)[2] == '{"page": "November"}'
    # Not given once it is old, as a view's pieces are not.
    kept = tmp_path / "sent" / "en" / "letters-2026-11.json"
    long_ago = time.time() - 91
    os.utime(kept, (long_ago, long_ago))
    assert ask(front_door, MONTH)[0] == 503
    # No longer wanted once no one has asked for it for a while.
    asked_ago(tmp_path, 120 * 1000)
    assert turn(front_door)["wanted"] == []


def test_a_month_is_wanted_in_the_view_it_is_asked_in(
    front_door, tmp_path, owner, friend
):
    for device, month in ((owner, MONTH), (owner, NOTE_MONTH), (friend, MONTH)):
        ask(front_door, month, headers=on(device))
    # The owner's note page's month is not here for anyone else.
    for someone in (friend, None):
        assert ask(front_door, NOTE_MONTH, headers=on(someone))[0] == 404
    # Nor is a month that is not one: that is the page without it.
    ask(front_door, "/api/letters?month=2026-13")
    assert turn(front_door)["wanted"] == [
        {"person": FRIEND, "path": MONTH},
        {"person": "keeper", "path": MONTH},
        {"person": "keeper", "path": NOTE_MONTH},
    ]
    # Each is given from that view alone.
    push(front_door, DATA, {"views": {FRIEND: {"en": {MONTH: '{"for": "Mossy"}'}}}})
    assert ask(front_door, MONTH, headers=on(friend))[2] == '{"for": "Mossy"}'
    assert ask(front_door, MONTH)[0] == 503


def test_a_month_may_be_sent_only_in_a_view_with_its_page(front_door):
    for sent in (
        {"data": {"en": {MONTH: "{}"}}},
        {"views": {"keeper": {"en": {NOTE_MONTH: "{}"}}}},
    ):
        assert push(front_door, DATA, sent)[0] == 200
    for sent in (
        {"data": {"en": {NOTE_MONTH: "{}"}}},
        {"views": {FRIEND: {"en": {NOTE_MONTH: "{}"}}}},
        {"data": {"en": {"/api/frame?month=2026-11": "{}"}}},
        {"data": {"en": {"/api/letters?month=2026-13": "{}"}}},
        {"data": {"en": {"/api/letters?month=../2026-11": "{}"}}},
    ):
        assert push(front_door, DATA, sent)[0] == 400


def test_past_a_few_months_wanted_in_a_view_the_one_asked_longest_ago_gives_way(
    front_door,
):
    most = door_constant("store.php", "MOST_WANTED")
    months = [f"/api/letters?month=2026-{month:02}" for month in range(1, most + 2)]
    for month in months:
        ask(front_door, month)
    assert [wanted["path"] for wanted in turn(front_door)["wanted"]] == months[1:]


def test_a_month_not_sent_for_a_while_is_deleted(front_door, tmp_path):
    push(front_door, DATA, {"data": {"en": {**EVERYONE["en"], MONTH: "{}"}}})
    kept = tmp_path / "sent" / "en"
    long_ago = time.time() - 10 * 60
    for name in ("letters.json", "letters-2026-11.json"):
        os.utime(kept / name, (long_ago, long_ago))
    push(front_door, DATA, {"data": PUBLIC_VIEW})
    assert not (kept / "letters-2026-11.json").exists()
    # The public view's own data is kept, however old.
    assert (kept / "letters.json").is_file()


def test_a_piece_of_writing_is_wanted_and_given_as_a_month_is(front_door, friend):
    piece = "/api/writing?work=12"
    assert ask(front_door, piece)[0] == 503
    # A friend's view has the town's cards, so they may ask for one there too.
    ask(front_door, piece, headers=on(friend))
    assert turn(front_door)["wanted"] == [
        {"person": "", "path": piece},
        {"person": FRIEND, "path": piece},
    ]
    push(front_door, DATA, {"data": {"en": {piece: '{"parts": []}'}}})
    assert ask(front_door, piece)[2] == '{"parts": []}'
    # Not a number: nothing here.
    assert ask(front_door, "/api/writing?work=x")[0] == 404


# --- A friend's note ----------------------------------------------------------------

# What the front door says to a friend who has left the day's notes.
WRITTEN_OUT = (
    "You have written as many notes as a friend can for now. The page says when you "
    "can write again."
)


def age(folder, milliseconds):
    """Make everything in the front door's queue `milliseconds` older."""
    conn = sqlite3.connect(folder / "store.sqlite3")
    with conn:
        conn.execute(
            "UPDATE queue SET asked_at = asked_at - ?, answered_at = answered_at - ?",
            (milliseconds, milliseconds),
        )
    conn.close()


def test_a_friend_s_note_is_queued_as_theirs_and_answered_once_hearth_has(
    front_door, tmp_path, friend
):
    push(front_door, "/from-hearth/shell", SHELL)
    fields = {"note": "Hello, Juniper!", "about": "", "token": ""}
    item = queued_id(form(front_door, friend, "/api/note", fields))
    (kept,) = queued(tmp_path)
    assert (kept["kind"], kept["person"], kept["method"]) == (
        "/api/note",
        FRIEND,
        "POST",
    )
    assert json.loads(kept["fields"]) == {"note": "Hello, Juniper!", "about": ""}
    said = {"said": "Your note will be in the mailbox once it has been checked."}
    turn(front_door, {item: {"status": 200, "body": said}})
    assert answer_to(front_door, friend, item) == (200, said)


def test_a_friend_may_send_only_a_note_or_a_gift(front_door, tmp_path, friend):
    push(front_door, "/from-hearth/shell", SHELL)
    for path in (
        "/api/hide",
        "/api/craft",
        "/api/revoke",
        "/api/invite",
        "/api/link",
    ):
        assert form(front_door, friend, path, {"person": FRIEND})[0] == 404
    assert queued(tmp_path) == []
    assert me(front_door, friend)["name"] == "Mossy"


def test_a_friend_s_notes_are_counted_before_another_is_taken(
    front_door, tmp_path, friend
):
    push(front_door, "/from-hearth/shell", SHELL)
    notes = [
        queued_id(form(front_door, friend, "/api/note", {"note": f"Note {n}"}))
        for n in range(SHELL["notes_a_day"])
    ]
    status, _, body = form(front_door, friend, "/api/note", {"note": "One more"})
    assert (status, json.loads(body)) == (429, {"refused": [WRITTEN_OUT]})
    assert len(queued(tmp_path)) == SHELL["notes_a_day"]
    # One hearth refused was never left, so it does not count; one it took does.
    turn(
        front_door,
        {
            notes[0]: {"status": 400, "body": {"refused": ["No links."]}},
            notes[1]: {"status": 200, "body": {"said": "Checked first."}},
        },
    )
    queued_id(form(front_door, friend, "/api/note", {"note": "Without the link"}))
    assert form(front_door, friend, "/api/note", {"note": "And more"})[0] == 429
    # Each counts for a day.
    age(tmp_path, 24 * 60 * 60 * 1000)
    queued_id(form(front_door, friend, "/api/note", {"note": "A day on"}))
    # Another friend's notes are their own.
    bea = device_of(log_in(front_door, invite(tmp_path, BEA, "Bea"))[1])
    queued_id(form(front_door, bea, "/api/note", {"note": "Bea's first"}))


def test_a_friend_s_note_waits_until_hearth_says_how_many_they_may_leave(
    front_door, tmp_path, friend
):
    # hearth has sent no shell, so it has not said.
    assert form(front_door, friend, "/api/note", {"note": "Hi"})[0] == 503
    assert queued(tmp_path) == []


def test_a_friend_s_notes_and_gifts_are_kept_a_day_to_be_counted(
    front_door, tmp_path, owner, friend
):
    theirs = queued_id(form(front_door, friend, "/api/note", {"note": "Hi"}))
    owners = queued_id(form(front_door, owner, "/api/note", {"note": "Mine"}))
    gift = queued_id(form(front_door, friend, "/api/gift", {"offering": "1"}))
    done = {"status": 200, "body": {"said": "Done."}}
    turn(front_door, {theirs: done, owners: done, gift: done})
    # Answered two hours ago: the owner's is let go, a friend's kept.
    age(tmp_path, 2 * 60 * 60 * 1000)
    turn(front_door)
    assert [item["id"] for item in queued(tmp_path)] == [theirs, gift]
    # Once it was asked a day ago, it is let go too.
    age(tmp_path, 22 * 60 * 60 * 1000)
    turn(front_door)
    assert queued(tmp_path) == []


def test_a_friend_s_forms_too_often_from_one_address_are_refused_not_the_owner_s(
    front_door, tmp_path, owner, friend
):
    used_up(tmp_path)
    status, _, body = form(front_door, friend, "/api/note", {"note": "Hi"})
    assert (status, json.loads(body)) == (
        429,
        {
            "refused": [
                "Too many tries from here just now. Wait a few minutes and try again."
            ]
        },
    )
    assert queued(tmp_path) == []
    # The owner's are not counted.
    queued_id(form(front_door, owner, "/api/hide", {"letter": "3"}))


def test_a_device_with_as_much_waiting_as_it_may_have_is_refused_more(
    front_door, tmp_path, owner
):
    queued_id(form(front_door, owner, "/api/hide", {"letter": "3"}))
    [item] = queued(tmp_path)
    most = door_constant("store.php", "MOST_UNANSWERED")
    note = ["/api/note", "keeper", "en", {"note": "Hi"}, "POST", item["device"]]
    enqueue(tmp_path, *[note] * (most - 1))
    status, _, body = form(front_door, owner, "/api/hide", {"letter": "3"})
    assert (status, json.loads(body)) == (
        429,
        {
            "refused": [
                "Too many tries from here just now. Wait a few minutes and try again."
            ]
        },
    )
    # And so is a page's question.
    assert ask(front_door, "/api/friends?q=moss", headers=on(owner))[0] == 429
    assert len(queued(tmp_path)) == most


def test_a_read_left_unanswered_is_let_go_after_thirty_seconds(
    front_door, tmp_path, owner
):
    # The owner's search, while hearth is away; and a note, which waits for it.
    read = queued_id(ask(front_door, "/api/friends?q=moss", headers=on(owner)))
    note = queued_id(form(front_door, owner, "/api/note", {"note": "Hi"}))
    age(tmp_path, 31 * 1000)
    turn(front_door)
    assert [item["id"] for item in queued(tmp_path)] == [note]
    assert ask(front_door, f"/api/answer?id={read}", headers=on(owner))[0] == 404


def test_no_link_is_made_for_a_friend_revoked_since_hearth_answered(
    front_door, tmp_path, owner
):
    invite(tmp_path)
    item = queued_id(form(front_door, owner, "/api/link", {"person": FRIEND}))
    said = {"said": "A new link for Mossy.", "person": FRIEND, "name": "Mossy"}
    turn(front_door, {item: {"status": 200, "body": said}})
    # Revoked at home meanwhile, and the front door told at hearth's turn.
    turn(front_door, revoked=[FRIEND])
    assert answer_to(front_door, owner, item) == (200, said)
    assert [person for person, _ in invites(tmp_path)].count(FRIEND) == 1


# --- A friend's gift ----------------------------------------------------------------

# What the front door says to a friend out of gifts, or giving one again.
GIFTED_OUT = (
    "You have left as many gifts as a friend can for now. You can leave another a "
    "day after you left the first of these."
)
GIFT_LEFT = "You already left that one today; choose another."


def gift(port, device, offering, **more):
    """Leave the day's gift `offering` from `device`, as the Town page's form does."""
    return form(port, device, "/api/gift", {"offering": offering, "token": "", **more})


def test_a_friend_s_gift_is_queued_as_theirs_named_or_not(front_door, tmp_path, friend):
    push(front_door, "/from-hearth/shell", SHELL)
    named = queued_id(gift(front_door, friend, "1"))
    queued_id(gift(front_door, friend, "2", anonymous="1"))
    # As theirs, to count it, even left anonymously.
    assert [
        (item["kind"], item["person"], json.loads(item["fields"]))
        for item in queued(tmp_path)
    ] == [
        ("/api/gift", FRIEND, {"offering": "1"}),
        ("/api/gift", FRIEND, {"offering": "2", "anonymous": "1"}),
    ]
    said = {"said": "You left a brass bell in the willow's hollow for Juniper to find."}
    turn(front_door, {named: {"status": 200, "body": said}})
    assert answer_to(front_door, friend, named) == (200, said)


def test_a_friend_s_gifts_are_counted_and_each_left_once(front_door, tmp_path, friend):
    push(front_door, "/from-hearth/shell", SHELL)
    first = queued_id(gift(front_door, friend, "1", anonymous="1"))
    # The same one again, named or not, is refused: each of the day's is left once.
    for more in ({}, {"anonymous": "1"}):
        status, _, body = gift(front_door, friend, "1", **more)
        assert (status, json.loads(body)) == (409, {"refused": [GIFT_LEFT]})
    rest = [
        queued_id(gift(front_door, friend, str(offering)))
        for offering in range(2, SHELL["gifts_a_day"] + 1)
    ]
    status, _, body = gift(front_door, friend, "9")
    assert (status, json.loads(body)) == (429, {"refused": [GIFTED_OUT]})
    assert len(queued(tmp_path)) == SHELL["gifts_a_day"]
    # One hearth refused was never left; one it took counts.
    turn(
        front_door,
        {
            first: {"status": 409, "body": {"refused": ["Gone."]}},
            rest[0]: {"status": 200, "body": {"said": "Left."}},
        },
    )
    assert gift(front_door, friend, "2")[0] == 409
    queued_id(gift(front_door, friend, "1"))
    assert gift(front_door, friend, "9")[0] == 429


def test_a_gift_not_written_as_hearth_takes_it_is_refused(front_door, tmp_path, friend):
    # Refused before it is counted, so one gift written two ways counts once.
    push(front_door, "/from-hearth/shell", SHELL)
    queued_id(gift(front_door, friend, "1"))
    for other in ("01", chr(0xFF11), "1 ", 1):
        assert gift(front_door, friend, other)[0] == 400
    assert len(queued(tmp_path)) == 1


def test_a_friend_s_gifts_count_for_a_day_apart_from_notes_and_other_friends(
    front_door, tmp_path, friend
):
    push(front_door, "/from-hearth/shell", SHELL)
    for offering in range(1, SHELL["gifts_a_day"] + 1):
        queued_id(gift(front_door, friend, str(offering)))
    assert gift(front_door, friend, "9")[0] == 429
    # Their notes are counted apart, and another friend's gifts are their own.
    queued_id(form(front_door, friend, "/api/note", {"note": "And a note"}))
    bea = device_of(log_in(front_door, invite(tmp_path, BEA, "Bea"))[1])
    queued_id(gift(front_door, bea, "1"))
    # Each counts for a day.
    age(tmp_path, 24 * 60 * 60 * 1000)
    queued_id(gift(front_door, friend, "9"))


# A friend's Town page panels with their gift form, none left yet, and an empty
# object that must stay one.
THEIR_PANELS = {
    "updated": "Updated just now",
    "right": {
        "gift": {
            "heading": "Leave a gift for Juniper",
            "kinds": [
                {
                    "kind": "food",
                    "gifts": [{"id": number, "left": False} for number in (1, 2)],
                },
                {"kind": "trinket", "gifts": [{"id": 3, "left": False}]},
            ],
        },
        "words": {},
    },
}
PUBLIC_PANELS = '{"updated": "Updated just now", "right": {"gift": null}}'


def their_panels(port, device):
    """The Town page's panels, as `device` is given them."""
    status, _, body = ask(port, "/api/town", headers=on(device))
    assert status == 200
    return json.loads(body)


def marked(*left):
    """THEIR_PANELS with the gifts whose ids are `left` marked left."""
    panels = copy.deepcopy(THEIR_PANELS)
    for kind in panels["right"]["gift"]["kinds"]:
        for each in kind["gifts"]:
            each["left"] = each["id"] in left
    return panels


def test_a_friend_s_gift_form_marks_what_they_left_and_says_when_they_may_not(
    front_door, friend
):
    push(front_door, "/from-hearth/shell", SHELL)
    push(
        front_door,
        DATA,
        {
            "data": {"en": {"/api/town": PUBLIC_PANELS}},
            "views": {FRIEND: {"en": {"/api/town": json.dumps(THEIR_PANELS)}}},
        },
    )
    # Nothing left yet: as hearth sent it.
    assert their_panels(front_door, friend) == marked()
    queued_id(gift(front_door, friend, "2", anonymous="1"))
    assert their_panels(front_door, friend) == marked(2)
    # Once they have left as many as a friend may, the form says so.
    queued_id(gift(front_door, friend, "3"))
    shown = their_panels(front_door, friend)
    assert shown["right"]["gift"].pop("spent") == GIFTED_OUT
    assert shown == marked(2, 3)
    # What everyone sees is never marked.
    assert ask(front_door, "/api/town")[2] == PUBLIC_PANELS
