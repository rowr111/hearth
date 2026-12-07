"""What the front door refuses: a push not signed just now by hearth, one sent
again, one too big, not packed or not JSON, what hearth may not send, and
everything while it has no secret."""

import hashlib
import hmac
import json
import time

import pytest
from front_door import (
    DATA,
    NEEDS_PHP,
    SECRET,
    SHELL,
    ask,
    push,
    running_front_door,
)

from hearth.frontdoor.sending import packed

pytestmark = NEEDS_PHP


def test_a_push_not_signed_now_by_hearth_is_refused(front_door):
    path = "/from-hearth/data"
    assert push(front_door, path, DATA, secret="a guess")[0] == 403
    ten_minutes_ago = int(time.time() * 1000) - 10 * 60 * 1000
    assert push(front_door, path, DATA, at=ten_minutes_ago)[0] == 403
    # Signed for one path, and sent to another.
    raw = json.dumps(DATA).encode()
    at = int(time.time() * 1000)
    signature = hmac.new(
        SECRET.encode(), f"{at}\n/from-hearth/shell\n".encode() + raw, hashlib.sha256
    ).hexdigest()
    headers = {"X-Hearth-Time": str(at), "X-Hearth-Signature": signature}
    assert ask(front_door, path, "POST", headers, raw)[0] == 403
    assert ask(front_door, path, "POST", {}, raw)[0] == 403
    assert ask(front_door, "/api/details")[0] == 503


def test_a_push_cannot_be_sent_again(front_door):
    at = int(time.time() * 1000)
    assert push(front_door, "/from-hearth/data", DATA, at=at)[0] == 200
    assert push(front_door, "/from-hearth/data", DATA, at=at)[0] == 409
    assert push(front_door, "/from-hearth/shell", SHELL, at=at - 1)[0] == 409
    assert ask(front_door, "/")[2] != SHELL["page"]


@pytest.mark.parametrize(
    ("path", "sent"),
    [
        ("/from-hearth/data", {"data": {"en": {"/api/note": "{}"}}}),
        ("/from-hearth/data", {"data": {"fr": {"/api/details": "{}"}}}),
        ("/from-hearth/data", {"data": {"en": {"/api/details": "{not json"}}}),
        ("/from-hearth/data", {"data": {"en": {"/api/details": {"heading": 1}}}}),
        ("/from-hearth/data", {"data": {}}),
        ("/from-hearth/shell", {**SHELL, "files": {"/assets/../config.js": "x"}}),
        ("/from-hearth/shell", {**SHELL, "files": {"/assets/index.php": "x"}}),
        ("/from-hearth/shell", {**SHELL, "files": {"/index-1.js": "x"}}),
        ("/from-hearth/shell", {**SHELL, "version": "../up"}),
        ("/from-hearth/shell", {**SHELL, "art": "not json"}),
        ("/from-hearth/shell", {k: v for k, v in SHELL.items() if k != "map"}),
    ],
)
def test_what_hearth_may_not_send_is_refused(front_door, tmp_path, path, sent):
    assert push(front_door, path, sent)[0] == 400
    assert not (tmp_path / "sent").exists()
    assert not (tmp_path / "shells").exists()


def test_a_push_that_is_not_json_is_refused(front_door):
    not_json = push(front_door, "/from-hearth/data", None, body=packed(b"not json"))
    assert not_json == (400, {"refused": "not JSON"})


def test_a_push_that_is_not_packed_is_refused(front_door):
    raw = json.dumps(DATA).encode()
    for body in (raw, packed(raw) + b"=", b"x" + packed(raw)):
        not_packed = push(front_door, "/from-hearth/data", None, body=body)
        assert not_packed == (400, {"refused": "not packed"})


def test_a_push_too_big_is_refused(front_door):
    big = b'{"data": "' + b"x" * (4 * 1024 * 1024) + b'"}'
    assert push(front_door, "/from-hearth/data", None, body=big)[0] == 413


def test_without_a_secret_it_takes_nothing(tmp_path):
    with running_front_door(tmp_path, secret="") as port:
        assert push(port, "/from-hearth/data", DATA, secret="")[0] == 403
        assert ask(port, "/api/details")[0] == 503
