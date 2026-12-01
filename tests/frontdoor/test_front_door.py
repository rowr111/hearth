"""The front door's PHP, run with PHP's own test server. Skipped without PHP: set
HEARTH_PHP to its command, or have php on the PATH."""

import hashlib
import hmac
import http.client
import json
import os
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from hearth.config import PROJECT_ROOT
from hearth.site.language import chosen

FRONT_DOOR = PROJECT_ROOT / "frontdoor"
PHP = os.environ.get("HEARTH_PHP") or shutil.which("php")
SECRET = "a secret only the two share"
# The app's own content security policy, as hearth sends it.
APP_POLICY = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
# What hearth sends: the shell, and the public view's data, with "Details" in
# Japanese written by its characters' numbers, as JSON does.
SHELL = {
    "version": "abc123",
    "page": "<!doctype html><title>the town</title>",
    "files": {
        "/assets/index-1.js": "console.log('town')",
        "/assets/index-1.css": "a{}",
    },
    "stylesheet": "body {}",
    "art": '{"tiles": []}',
    "map": '{"rows": []}',
}
DETAILS = {"en": '{"heading": "Details"}', "ja": '{"heading": "\\u8a73\\u7d30"}'}
DATA = {
    "data": {
        "en": {"/api/details": DETAILS["en"], "/api/days?thoughts=1": '{"open": 1}'},
        "ja": {"/api/details": DETAILS["ja"]},
    }
}

pytestmark = pytest.mark.skipif(PHP is None, reason="no PHP to run the front door")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextmanager
def running_front_door(folder, secret=SECRET):
    """The front door, served by PHP's test server, with settings of its own in
    `folder`, where it keeps what it is sent too; its port."""
    config = folder / "config.php"
    src = (FRONT_DOOR / "src").as_posix()
    config.write_text(
        f"<?php\nreturn ['src' => '{src}', 'data' => '{folder.as_posix()}', "
        f"'secret' => '{secret}'];\n",
        encoding="utf-8",
    )
    port = free_port()
    public = FRONT_DOOR / "public"
    server = subprocess.Popen(
        [PHP, "-S", f"127.0.0.1:{port}", "-t", str(public), str(public / "index.php")],
        env={**os.environ, "HEARTH_FRONT_DOOR_CONFIG": str(config)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    try:
        yield port
    finally:
        server.terminate()
        server.wait(timeout=10)


@pytest.fixture
def front_door(tmp_path):
    """The front door, served by PHP's test server, with settings of its own."""
    with running_front_door(tmp_path) as port:
        yield port


def ask(port, path, method="GET", headers=None, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read().decode()
    finally:
        connection.close()


# The moment of the last push, so each is later than the one before.
_last_push = [0]


def push(port, path, sent, at=None, secret=SECRET, body=None):
    """Send the front door `sent` (or the bytes `body`), to `path`, signed as hearth
    signs it, at `at` (milliseconds since 1970; by default now, and later than any
    push before): its status and answer."""
    raw = body if body is not None else json.dumps(sent).encode()
    if at is None:
        at = max(int(time.time() * 1000), _last_push[0] + 1)
        _last_push[0] = at
    signed = f"{at}\n{path}\n".encode() + raw
    signature = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Hearth-Time": str(at),
        "X-Hearth-Signature": signature,
    }
    status, _, answer = ask(port, path, "POST", headers, raw)
    return status, json.loads(answer)


@pytest.mark.parametrize("php_file", sorted(FRONT_DOOR.rglob("*.php")), ids=str)
def test_every_php_file_is_well_formed(php_file: Path):
    checked = subprocess.run(
        [PHP, "-l", str(php_file)], check=False, capture_output=True, text=True
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_the_opening_page_is_served_with_safe_headers(front_door):
    status, headers, body = ask(front_door, "/")
    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Content-Security-Policy"] == (
        "default-src 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"
    assert "A small town is opening here soon." in body


def test_the_health_check_says_which_version_is_deployed(front_door, tmp_path):
    status, _, body = ask(front_door, "/health")
    assert status == 200
    assert body == "ok not deployed\n"


@pytest.mark.parametrize(
    "path",
    [
        "/nowhere",
        "/index.php/x",
        "/../src/front_door.php",
        "/src/front_door.php",
        "/config.php",
        "/.htaccess",
    ],
)
def test_nothing_else_is_served(front_door, path):
    status, headers, body = ask(front_door, path)
    assert status == 404
    assert "<?php" not in body
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_only_looking_for_now(front_door):
    status, headers, _ = ask(front_door, "/", method="POST")
    assert status == 405
    assert headers["Allow"] == "GET, HEAD"


def test_the_web_folder_sends_everything_to_its_one_file():
    rules = (FRONT_DOOR / "public" / ".htaccess").read_text(encoding="utf-8")
    assert "Options -Indexes" in rules
    assert "RewriteRule ^ index.php [L]" in rules
    assert sorted(p.name for p in (FRONT_DOOR / "public").iterdir()) == [
        ".htaccess",
        "index.php",
    ]


# --- What hearth sends, and serving it ---------------------------------------------


def test_before_hearth_sends_anything_its_pages_say_the_town_is_opening(front_door):
    for page in ("/", "/details", "/letters"):
        status, headers, body = ask(front_door, page)
        assert status == 200
        assert "A small town is opening here soon." in body
        assert "script-src" not in headers["Content-Security-Policy"]
    assert ask(front_door, "/api/details")[0] == 503
    assert ask(front_door, "/style.css")[0] == 404


def test_a_signed_shell_is_taken_and_the_app_served(front_door):
    assert push(front_door, "/from-hearth/shell", SHELL) == (200, {"shell": "abc123"})
    for page in ("/", "/details", "/self", "/days", "/memories", "/letters"):
        status, headers, body = ask(front_door, page)
        assert (status, body) == (200, SHELL["page"])
        assert headers["Content-Security-Policy"] == APP_POLICY
        assert headers["Cache-Control"] == "no-store"
    status, headers, body = ask(front_door, "/assets/index-1.js")
    assert (status, body) == (200, "console.log('town')")
    assert headers["Content-Type"] == "text/javascript; charset=utf-8"
    assert headers["X-Content-Type-Options"] == "nosniff"
    status, headers, body = ask(front_door, "/assets/index-1.css")
    assert (body, headers["Content-Type"]) == ("a{}", "text/css; charset=utf-8")
    status, headers, body = ask(front_door, "/style.css")
    assert (body, headers["Content-Type"]) == ("body {}", "text/css; charset=utf-8")
    for path, sent in (
        ("/api/town/art", SHELL["art"]),
        ("/api/town/map", SHELL["map"]),
    ):
        status, headers, body = ask(front_door, path)
        assert (status, body, headers["Content-Type"]) == (
            200,
            sent,
            "application/json",
        )
    assert ask(front_door, "/assets/index-2.js")[0] == 404


def test_a_new_shell_takes_the_place_of_the_old(front_door, tmp_path):
    push(front_door, "/from-hearth/shell", SHELL)
    newer = {**SHELL, "version": "def456", "files": {"/assets/index-2.js": "2"}}
    assert push(front_door, "/from-hearth/shell", newer) == (200, {"shell": "def456"})
    assert ask(front_door, "/assets/index-1.js")[0] == 404
    assert ask(front_door, "/assets/index-2.js")[2] == "2"
    push(front_door, "/from-hearth/shell", {**newer, "version": "ghi789"})
    # The one before is kept a while for visitors still reading it, no more.
    folders = [path for path in (tmp_path / "shells").iterdir() if path.is_dir()]
    assert len(folders) == 2


def test_data_is_served_as_sent_in_the_visitor_s_language(front_door):
    assert push(front_door, "/from-hearth/data", DATA) == (200, {"shell": None})
    status, headers, body = ask(front_door, "/api/details")
    assert (status, body) == (200, DETAILS["en"])
    assert headers["Content-Type"] == "application/json"
    japanese = {"Accept-Language": "ja-JP, en;q=0.5"}
    assert ask(front_door, "/api/details", headers=japanese)[2] == DETAILS["ja"]
    chose = {**japanese, "Cookie": "other=1; hearth_language=en"}
    assert ask(front_door, "/api/details", headers=chose)[2] == DETAILS["en"]
    # Its days with today's thoughts open are sent apart from it without them.
    assert ask(front_door, "/api/days?thoughts=1")[2] == '{"open": 1}'
    assert ask(front_door, "/api/days")[0] == 503
    assert ask(front_door, "/api/self")[0] == 503


@pytest.mark.parametrize(
    ("cookie", "accept"),
    [
        (None, None),
        (None, "ja"),
        (None, "JA-jp"),
        (None, "en-GB, ja;q=0.9"),
        (None, "fr-FR, ja;q=0.9, en;q=0.8"),
        (None, "ja;q=0, en"),
        (None, "ja;q=abc, en;q=0.3"),
        (None, "en;q=0.5, ja;q=0.5"),
        (None, "ja;q=0.5, en;q=0.5"),
        (None, " ja ;q=0.7, en;q=0.6"),
        (None, "ja;q=2"),
        ("hearth_language=ja", None),
        ('hearth_language="ja"', "en"),
        ("hearth_language=fr", "ja"),
        ("x=1; hearth_language=en", "ja"),
    ],
)
def test_the_visitor_s_language_is_chosen_as_hearth_chooses_it(
    front_door, cookie, accept
):
    push(front_door, "/from-hearth/data", DATA)
    headers = {}
    if cookie is not None:
        headers["Cookie"] = cookie
    if accept is not None:
        headers["Accept-Language"] = accept
    body = ask(front_door, "/api/details", headers=headers)[2]
    assert body == DETAILS[chosen(cookie, accept)]


def test_the_owner_s_pages_are_not_here(front_door):
    push(front_door, "/from-hearth/shell", SHELL)
    for path in ("/note", "/friends", "/api/note", "/api/friends", "/from-hearth/data"):
        assert ask(front_door, path)[0] == 404


# --- What is refused ---------------------------------------------------------------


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
    assert push(front_door, "/from-hearth/data", None, body=b"not json")[0] == 400


def test_a_push_too_big_is_refused(front_door):
    big = b'{"data": "' + b"x" * (4 * 1024 * 1024) + b'"}'
    assert push(front_door, "/from-hearth/data", None, body=big)[0] == 413


def test_without_a_secret_it_takes_nothing(tmp_path):
    with running_front_door(tmp_path, secret="") as port:
        assert push(port, "/from-hearth/data", DATA, secret="")[0] == 403
        assert ask(port, "/api/details")[0] == 503


# --- The language picker -----------------------------------------------------------


def test_the_picker_keeps_the_choice_and_goes_back_to_the_page(front_door):
    status, headers, _ = ask(front_door, "/language?to=ja&back=/details")
    assert (status, headers["Location"]) == (303, "/details")
    assert headers["Set-Cookie"] == (
        "hearth_language=ja; Max-Age=31536000; Path=/; SameSite=Lax; HttpOnly"
    )
    # Choosing what the browser asks for anyway lets the browser choose again.
    asks = {"Accept-Language": "ja"}
    headers = ask(front_door, "/language?to=ja&back=/", headers=asks)[1]
    assert headers["Set-Cookie"] == (
        "hearth_language=; Max-Age=0; Path=/; SameSite=Lax; HttpOnly"
    )


@pytest.mark.parametrize(
    "back", ["/note", "/friends", "https://elsewhere.example/", "//elsewhere", ""]
)
def test_the_picker_goes_back_only_to_a_public_page(front_door, back):
    headers = ask(front_door, f"/language?to=en&back={back}")[1]
    assert headers["Location"] == "/"


def test_the_picker_refuses_a_language_it_does_not_have(front_door):
    assert ask(front_door, "/language?to=fr&back=/")[0] == 400
