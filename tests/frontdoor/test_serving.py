"""What the front door serves: its own pages before hearth sends anything, then
what hearth last sent, in each visitor's language, over HTTPS alone."""

import base64
import gzip
import http.client
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from front_door import (
    DATA,
    DETAILS,
    FRONT_DOOR,
    NEEDS_PHP,
    PHP,
    SHELL,
    ask,
    at_front_door,
    push,
    running_front_door,
)

from hearth.site.language import chosen

# The app's own content security policy, as hearth sends it.
APP_POLICY = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "img-src 'self'; form-action 'self'; frame-ancestors 'none'"
)

pytestmark = NEEDS_PHP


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
    # Over plain HTTP, as PHP's own server serves it here, nothing says to keep to
    # HTTPS.
    assert "Strict-Transport-Security" not in headers


def at_door(folder, code, given=None):
    """What the PHP `code` at the front door kept in `folder` echoes, as JSON."""
    done = at_front_door(folder, code, given)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout)


def test_over_https_a_browser_is_told_to_keep_to_it_for_a_year(front_door, tmp_path):
    code = (
        r"echo json_encode([\FrontDoor\security_headers(true), "
        r"\FrontDoor\security_headers(false)]);"
    )
    over_https, over_http = at_door(tmp_path, code)
    # For this site alone, and not preloaded.
    assert over_https.pop("Strict-Transport-Security") == "max-age=31536000"
    assert over_https == over_http
    assert "Strict-Transport-Security" not in over_http


@pytest.mark.parametrize(
    ("host", "uri", "sent_to"),
    [
        ("example.org", "/letters?about=3", "https://example.org/letters?about=3"),
        ("example.org:8443", "/", "https://example.org:8443/"),
        ("example.org", "letters", "https://example.org/"),
        (None, "/", None),
        ("", "/", None),
        ("evil.example/x", "/", None),
        ("someone@evil.example", "/", None),
        ("example.org\r\nX: y", "/", None),
    ],
)
def test_plain_http_is_sent_to_https_on_a_host_this_could_be(
    front_door, tmp_path, host, uri, sent_to
):
    code = r"echo json_encode(\FrontDoor\https_address(...$given));"
    assert at_door(tmp_path, code, [host, uri]) == sent_to


# Code in place of the front door's own that goes wrong: a warning, then a fault,
# each saying the file it is in.
BROKEN = """<?php
namespace FrontDoor;
function serve(array $config): void
{
    trigger_error('a warning in ' . __FILE__, E_USER_WARNING);
    throw new \\RuntimeException('it broke in ' . __FILE__);
}
"""


def broken_front_door(tmp_path, code=BROKEN):
    """A folder of front door code whose serving is `code` (with the front door's own
    logging), and a folder for its settings and what it keeps: both."""
    src = tmp_path / "src"
    src.mkdir()
    shutil.copy(FRONT_DOOR / "src" / "errors.php", src / "errors.php")
    (src / "front_door.php").write_bytes(code.encode())
    folder = tmp_path / "door"
    folder.mkdir()
    return src, folder


def logged_lines(folder, name="errors.log"):
    """The entries in a log in `folder`, each without the time PHP puts before it."""
    text = (folder / name).read_bytes().decode("ascii")
    return [line.split("] ", 1)[1] for line in text.splitlines()]


def test_what_goes_wrong_is_logged_in_the_data_folder_and_never_shown(tmp_path):
    src, folder = broken_front_door(tmp_path)
    with running_front_door(folder, src=src) as port:
        status, _, body = ask(port, "/")
    assert status == 500
    for told in ("warning", "broke", "front_door.php"):
        assert told not in body
    warning, broke = logged_lines(folder)
    assert warning.startswith("Warning: a warning in ")
    assert broke.startswith("Uncaught RuntimeException: it broke in ")


# Code that goes wrong with whatever it was sent, as huge as can be, with what would
# pass for another entry in the log, and many times over.
FLOODING = """<?php
namespace FrontDoor;
function serve(array $config): void
{
    $sent = str_repeat('x', 100000) . "\\n[01-Dec-2026 00:00:00 UTC] made up";
    for ($n = 0; $n < 100; $n++) {
        trigger_error('a warning ' . $n . ' about ' . $sent, E_USER_WARNING);
    }
    throw new \\RuntimeException('it broke with ' . $sent);
}
"""


def test_the_log_takes_little_of_whatever_a_request_sets_off(tmp_path):
    src, folder = broken_front_door(tmp_path, FLOODING)
    with running_front_door(folder, src=src) as port:
        assert ask(port, "/")[0] == 500
    lines = logged_lines(folder)
    # Twenty entries, each one line, no longer than the most an entry may be, cut
    # short; then that there was more, and nothing after it.
    assert len(lines) == 21
    assert all(line.startswith("Warning: a warning ") for line in lines[:20])
    assert all(len(line) == 2048 and line.endswith(" (cut)") for line in lines[:20])
    assert lines[20] == "More went wrong in this request, not logged."
    assert "made up" not in (folder / "errors.log").read_text()


def test_a_log_grown_too_big_is_moved_aside_for_a_new_one(tmp_path):
    src, folder = broken_front_door(tmp_path)
    old = b"[01-Dec-2026 00:00:00 UTC] old\n" * 40000
    (folder / "errors.log").write_bytes(old)
    (folder / "errors.old.log").write_bytes(b"older still\n")
    with running_front_door(folder, src=src) as port:
        ask(port, "/")
    # The one before it is let go, and the new one has only this request's.
    assert (folder / "errors.old.log").read_bytes() == old
    assert len(logged_lines(folder)) == 2
    assert sorted(path.name for path in folder.glob("*.log")) == [
        "errors.log",
        "errors.old.log",
    ]


@pytest.mark.parametrize(
    ("entry", "line"),
    [
        ("plain", "plain"),
        ("two\nlines\r\n", "two\\x0Alines\\x0D\\x0A"),
        ("a tab\tand a null\x00", "a tab\\x09and a null\\x00"),
        ("caf" + chr(0xE9), "caf\\xC3\\xA9"),
        ("x" * 2048, "x" * 2048),
        ("x" * 2049, "x" * 2042 + " (cut)"),
        ("\n" * 1000, "\\x0A" * 510 + "\\x" + " (cut)"),
    ],
)
def test_an_entry_is_one_line_of_plain_text_cut_short(
    front_door, tmp_path, entry, line
):
    code = r"echo json_encode(\FrontDoor\log_line($given));"
    assert at_door(tmp_path, code, entry) == line


def test_the_health_check_says_it_is_up_and_no_more_over_the_web(front_door, tmp_path):
    status, headers, body = ask(front_door, "/health")
    assert status == 200
    assert body == "ok\n"
    # Nor does any answer say which PHP it is.
    assert "X-Powered-By" not in headers
    # Asked on the host's command line, as deploy asks it, it says which version.
    code = r"echo json_encode(\FrontDoor\health($config, 'cli'));"
    assert at_door(tmp_path, code) == "ok not deployed\n"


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
    assert push(front_door, "/from-hearth/shell", SHELL) == (
        200,
        {"shell": "abc123", "paintings": [], "tunes": []},
    )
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
    assert push(front_door, "/from-hearth/shell", newer) == (
        200,
        {"shell": "def456", "paintings": [], "tunes": []},
    )
    assert ask(front_door, "/assets/index-2.js")[2] == "2"
    # A page loaded from the one before still gets its files.
    old_script = SHELL["files"]["/assets/index-1.js"]
    assert ask(front_door, "/assets/index-1.js")[2] == old_script
    push(front_door, "/from-hearth/shell", {**newer, "version": "ghi789"})
    # The one before is kept a while for visitors still reading it, no more.
    folders = [path for path in (tmp_path / "shells").iterdir() if path.is_dir()]
    assert len(folders) == 2
    assert ask(front_door, "/assets/index-1.js")[0] == 404


def test_the_app_s_page_names_its_shell_s_version(front_door):
    page = "<!doctype html><html><head><title>the town</title></head><body></body>"
    push(front_door, "/from-hearth/shell", {**SHELL, "page": page})
    served = ask(front_door, "/letters")[2]
    named = re.search(r'<meta name="hearth-version" content="([^"]*)">', served)
    assert named is not None
    assert named[1] == SHELL["version"]
    assert served.replace(named[0], "") == page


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
    for path in (
        "/note",
        "/friends",
        "/api/note",
        "/api/friends",
        "/from-hearth/data",
        "/from-hearth/queue",
    ):
        assert ask(front_door, path)[0] == 404


@pytest.mark.parametrize("address", ["//", "http://elsewhere.example", "///x"])
def test_an_address_with_no_path_that_can_be_read_is_not_here(
    front_door, tmp_path, address
):
    status, _, body = ask(front_door, address)
    assert status == 404
    assert "There is nothing here." in body
    # Nothing went wrong to log.
    assert not (tmp_path / "errors.log").exists()


# --- The resident's paintings -------------------------------------------------------

PICTURE = b"RIFF\x10\x00\x00\x00WEBPVP8 a picture"


def picture_at(port, path):
    """The status, type and bytes of what the front door serves at `path`."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()
    finally:
        connection.close()


def painting(number, picture=PICTURE):
    return {"number": number, "picture": base64.b64encode(picture).decode()}


def test_a_painting_is_kept_by_its_number_and_served_to_anyone(front_door):
    assert push(front_door, "/from-hearth/painting", painting(7))[0] == 200
    assert picture_at(front_door, "/paintings/7.webp") == (200, "image/webp", PICTURE)
    for path in (
        "/paintings/8.webp",
        "/paintings/07.webp",
        "/paintings/0.webp",
        "/paintings/7.png",
    ):
        assert picture_at(front_door, path)[0] == 404, path
    # Taking the shell, it says which paintings it has.
    push(front_door, "/from-hearth/painting", painting(3))
    assert push(front_door, "/from-hearth/shell", SHELL) == (
        200,
        {"shell": "abc123", "paintings": [3, 7], "tunes": []},
    )


@pytest.mark.parametrize(
    "sent",
    [
        {"number": "7", "picture": base64.b64encode(PICTURE).decode()},
        {"number": 0, "picture": base64.b64encode(PICTURE).decode()},
        {"number": 7, "picture": base64.b64encode(b"<svg/>").decode()},
        {"number": 7, "picture": base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()},
        {
            "number": 7,
            "picture": base64.b64encode(b"RIFF\x10\x00\x00\x00WAVE").decode(),
        },
        {"number": 7, "picture": "not base64!"},
        {"number": 7},
    ],
)
def test_a_painting_that_is_not_a_numbered_picture_is_refused(front_door, sent):
    assert push(front_door, "/from-hearth/painting", sent)[0] == 400
    assert picture_at(front_door, "/paintings/7.webp")[0] == 404


# --- The resident's tunes -----------------------------------------------------------

NOTES = '{"sound":"bell","underSound":"bell","seconds":2.0,"notes":[]}'


def test_tunes_are_kept_by_their_numbers_and_served_to_anyone(front_door):
    sent = {"tunes": [{"number": 7, "tune": NOTES}, {"number": 3, "tune": NOTES}]}
    assert push(front_door, "/from-hearth/tunes", sent)[0] == 200
    assert picture_at(front_door, "/tunes/7.json") == (
        200,
        "application/json",
        NOTES.encode(),
    )
    for path in (
        "/tunes/8.json",
        "/tunes/07.json",
        "/tunes/0.json",
        "/tunes/7.js",
        "/paintings/7.webp",
    ):
        assert picture_at(front_door, path)[0] == 404, path
    # Taking the shell, it says which tunes it has.
    assert push(front_door, "/from-hearth/shell", SHELL)[1]["tunes"] == [3, 7]


@pytest.mark.parametrize(
    "sent",
    [
        {},
        {"tunes": []},
        {"tunes": {"7": NOTES}},
        {"tunes": [NOTES]},
        {"tunes": [{"number": "7", "tune": NOTES}]},
        {"tunes": [{"number": 0, "tune": NOTES}]},
        {"tunes": [{"number": 7}]},
        {"tunes": [{"number": 7, "tune": {"sound": "bell"}}]},
        {"tunes": [{"number": 7, "tune": NOTES}, {"number": 8, "tune": "{"}]},
    ],
)
def test_tunes_that_are_not_numbered_notes_are_refused_whole(front_door, sent):
    assert push(front_door, "/from-hearth/tunes", sent)[0] == 400
    assert picture_at(front_door, "/tunes/7.json")[0] == 404


# --- How long a browser keeps what it is sent, and compressing it -----------------

GZIP = {"Accept-Encoding": "gzip, deflate, br"}


def raw_at(port, path, headers=None):
    """The status, headers and bytes of what the front door serves at `path`."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def test_the_app_s_files_are_kept_a_year_and_the_rest_checked_each_time(front_door):
    push(front_door, "/from-hearth/shell", SHELL)
    push(front_door, "/from-hearth/painting", painting(7))
    push(front_door, "/from-hearth/tunes", {"tunes": [{"number": 7, "tune": NOTES}]})
    kept = {
        "/assets/index-1.js": "public, max-age=31536000, immutable",
        "/style.css": "no-cache",
        "/api/town/art": "no-cache",
        "/api/town/map": "no-cache",
        "/paintings/7.webp": "no-cache",
        "/tunes/7.json": "no-cache",
    }
    for path, cache in kept.items():
        status, headers, _ = raw_at(front_door, path)
        assert (status, headers["Cache-Control"]) == (200, cache), path
        # Asked again with its ETag, it is not sent again while unchanged.
        tag = headers["ETag"]
        status, headers, body = raw_at(front_door, path, {"If-None-Match": tag})
        assert (status, body, headers["ETag"]) == (304, b"", tag), path
        assert raw_at(front_door, path, {"If-None-Match": 'W/"other"'})[0] == 200
    # The page names the app's files of the moment, so it is never kept.
    status, headers, _ = raw_at(front_door, "/")
    assert headers["Cache-Control"] == "no-store"
    assert "ETag" not in headers


def test_data_is_never_kept_but_not_sent_again_while_unchanged(front_door):
    push(front_door, "/from-hearth/data", DATA)
    status, headers, _ = raw_at(front_door, "/api/details")
    assert (status, headers["Cache-Control"]) == (200, "no-store")
    tag = headers["ETag"]
    for named in (tag, tag.removeprefix("W/"), f'W/"other", {tag}'):
        assert raw_at(front_door, "/api/details", {"If-None-Match": named})[0] == 304
    changed = {"data": {"en": {"/api/details": '{"heading": "More details"}'}}}
    push(front_door, "/from-hearth/data", changed)
    status, headers, body = raw_at(front_door, "/api/details", {"If-None-Match": tag})
    assert (status, json.loads(body)) == (200, {"heading": "More details"})
    assert headers["ETag"] != tag


def test_text_is_gzipped_for_a_browser_that_takes_it(front_door):
    art = json.dumps({"tiles": ["grass"] * 400})
    push(front_door, "/from-hearth/shell", {**SHELL, "art": art})
    big = PICTURE + bytes(2000)
    push(front_door, "/from-hearth/painting", painting(7, big))
    status, headers, body = raw_at(front_door, "/api/town/art", GZIP)
    assert (headers["Content-Encoding"], headers["Vary"]) == ("gzip", "Accept-Encoding")
    assert gzip.decompress(body).decode() == art
    for refusing in ({}, {"Accept-Encoding": "gzip;q=0"}, {"Accept-Encoding": "br"}):
        status, headers, body = raw_at(front_door, "/api/town/art", refusing)
        assert "Content-Encoding" not in headers
        assert body.decode() == art
    # Not what is too small to gain by it, nor a painting, compressed already.
    assert "Content-Encoding" not in raw_at(front_door, "/style.css", GZIP)[1]
    status, headers, body = raw_at(front_door, "/paintings/7.webp", GZIP)
    assert (status, "Content-Encoding" in headers, body) == (200, False, big)


def test_the_host_s_own_cache_headers_are_turned_off():
    rules = (FRONT_DOOR / "public" / ".htaccess").read_text(encoding="utf-8")
    assert "ExpiresActive Off" in rules
