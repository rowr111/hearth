"""The front door's PHP, run with PHP's own test server. Skipped without PHP: set
HEARTH_PHP to its command, or have php on the PATH."""

import http.client
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

from hearth.config import PROJECT_ROOT

FRONT_DOOR = PROJECT_ROOT / "frontdoor"
PHP = os.environ.get("HEARTH_PHP") or shutil.which("php")

pytestmark = pytest.mark.skipif(PHP is None, reason="no PHP to run the front door")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def front_door(tmp_path):
    """The front door, served by PHP's test server, with settings of its own."""
    config = tmp_path / "config.php"
    src = (FRONT_DOOR / "src").as_posix()
    config.write_text(
        f"<?php\nreturn ['src' => '{src}', 'data' => '{tmp_path.as_posix()}'];\n",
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
    yield port
    server.terminate()
    server.wait(timeout=10)


def ask(port, path, method="GET"):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read().decode()
    finally:
        connection.close()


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
