"""The front door's PHP, run with PHP's own test server. Skipped without PHP: set
HEARTH_PHP to its command, or have php on the PATH (see NEEDS_PHP).

What the tests in tests/frontdoor share: the front door, with settings of its own;
how a test asks it for something, and sends it what hearth sends, signed as hearth
signs it; what hearth sends it in the tests; how a test runs PHP there
(at_front_door), reads one of its constants, queues something, as its forms will, uses up an address's tries
at what is limited, and reads its queue; an item
as it gives one to hearth, the owner's signed by a device of theirs paired in the
test's database; and links made there, and devices logged in with them. The
town and resident hearth sends it from are the shared fakes' (see fakes). The front
door, ready for a test, is a fixture (see tests/frontdoor/conftest.py)."""

import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import time
from contextlib import contextmanager

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fakes import NOW

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.frontdoor.devices import (
    KEY,
    NUMBER_BYTES,
    PAIR,
    SIGNED,
    sign,
    signed_text,
)
from hearth.frontdoor.local import find_php, sqlite_options
from hearth.frontdoor.sending import PACKED_TYPE, packed
from hearth.storage import db_time

FRONT_DOOR = PROJECT_ROOT / "frontdoor"
PHP = find_php()
SECRET = "a secret only the two share"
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
    # The front door's own words: only some, the rest its own English.
    "words": {
        "en": {"owner": "Kit", "welcome": "Hello there, {name}."},
        "ja": {"owner": "Kit", "log_in": "Log in, in Japanese"},
    },
    "notes_a_day": 3,
    "gifts_a_day": 2,
}
DETAILS = {"en": '{"heading": "Details"}', "ja": '{"heading": "\\u8a73\\u7d30"}'}
DATA = {
    "data": {
        "en": {"/api/details": DETAILS["en"], "/api/days?thoughts=1": '{"open": 1}'},
        "ja": {"/api/details": DETAILS["ja"]},
    }
}

# The mark of every test that runs PHP: skipped without it.
NEEDS_PHP = pytest.mark.skipif(PHP is None, reason="no PHP to run the front door")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for(port: int) -> None:
    """Wait, up to ten seconds, until something answers at `port`."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.05)


@contextmanager
def running_front_door(folder, secret=SECRET, src=FRONT_DOOR / "src"):
    """The front door, served by PHP's test server, with settings of its own in
    `folder`, where it keeps what it is sent too, and its code in `src` (its own, by
    default); its port."""
    config = folder / "config.php"
    src = src.as_posix()
    config.write_text(
        f"<?php\nreturn ['src' => '{src}', 'data' => '{folder.as_posix()}', "
        f"'secret' => '{secret}'];\n",
        encoding="utf-8",
    )
    port = free_port()
    public = FRONT_DOOR / "public"
    server = subprocess.Popen(
        [
            PHP,
            *sqlite_options(PHP),
            "-S",
            f"127.0.0.1:{port}",
            "-t",
            str(public),
            str(public / "index.php"),
        ],
        env={**os.environ, "HEARTH_FRONT_DOOR_CONFIG": str(config)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    wait_for(port)
    try:
        yield port
    finally:
        server.terminate()
        server.wait(timeout=10)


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
    """Send the front door `sent`, packed (or the bytes `body`, as they are), to
    `path`, signed as hearth signs it, at `at` (milliseconds since 1970; by default
    now, and later than any push before): its status and answer."""
    raw = body if body is not None else packed(json.dumps(sent).encode())
    if at is None:
        at = max(int(time.time() * 1000), _last_push[0] + 1)
        _last_push[0] = at
    signed = f"{at}\n{path}\n".encode() + raw
    signature = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": PACKED_TYPE,
        "X-Hearth-Time": str(at),
        "X-Hearth-Signature": signature,
    }
    status, _, answer = ask(port, path, "POST", headers, raw)
    return status, json.loads(answer)


# What comes before PHP run at a test's front door (see at_front_door): its code,
# its settings in $config, its database in $store, and what it is given, as JSON on
# its input, in $given.
FRONT_DOOR_CODE = r"""
$config = require getenv('HEARTH_FRONT_DOOR_CONFIG');
require $config['src'] . '/front_door.php';
$store = \FrontDoor\open_store($config);
$given = json_decode(stream_get_contents(STDIN), true);
"""


def at_front_door(folder, code, given=None):
    """Run the PHP `code` at the front door kept in `folder` (see FRONT_DOOR_CODE),
    given `given`: the process, done."""
    return subprocess.run(
        [PHP, *sqlite_options(PHP), "-r", FRONT_DOOR_CODE + code],
        input=json.dumps(given),
        env={**os.environ, "HEARTH_FRONT_DOOR_CONFIG": str(folder / "config.php")},
        capture_output=True,
        text=True,
        check=False,
    )


def door_constant(source, name):
    """The front door's constant `name`, as its PHP file `source` (in
    frontdoor/src) has it."""
    path = (FRONT_DOOR / "src" / source).as_posix()
    code = f"require '{path}'; echo json_encode(FrontDoor\\{name});"
    done = subprocess.run([PHP, "-r", code], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def enqueue(folder, *items):
    """Queue `items` (each its kind, person, language and fields) at the front door
    kept in `folder`, as its forms will: their ids, or, if PHP refused one, what it
    said."""
    code = r"foreach ($given as $item) { echo \FrontDoor\enqueue($store, ...$item), PHP_EOL; }"
    done = at_front_door(folder, code, items)
    if done.returncode != 0:
        return done.stdout + done.stderr
    return done.stdout.split()


def used_up(folder, address="127.0.0.1"):
    """Every try `address` may make at what is limited (see the front door's tried),
    made at the front door kept in `folder`, as if it had tried that often just
    now."""
    code = (
        r"$who = \FrontDoor\address_key($config, $given, \FrontDoor\now_ms());"
        r"for ($n = 0; $n < \FrontDoor\MOST_TRIES; $n++) "
        r"{ \FrontDoor\tried($store, $who); }"
    )
    done = at_front_door(folder, code, address)
    assert done.returncode == 0, done.stdout + done.stderr


def queued(folder):
    """Each item in the front door's queue, as it keeps it, oldest first."""
    conn = sqlite3.connect(folder / "store.sqlite3")
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute("SELECT * FROM queue ORDER BY seq")]
    finally:
        conn.close()


# A code, as typed in, of the kind a device is paired with.
DEVICE_CODE = "MZXW6YTBOI2DMNBVGQ3TQOJQG"
# The key of the owner's device the tests pair, the same each time they run, and
# its public half, as hearth keeps it (see paired_device).
DEVICE_KEY = ec.derive_private_key(int.from_bytes(b"the tests' device"), ec.SECP256R1())


def _base64url(data):
    """`data` in base64url, with no padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def public_half(key):
    """The public half of the device key `key`, as the app sends it: the point,
    uncompressed, in base64url, with no padding."""
    point = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return _base64url(point)


DEVICE_PUBLIC_KEY = public_half(DEVICE_KEY)


def paired_device(conn, at=NOW, name="laptop", key=DEVICE_PUBLIC_KEY):
    """Pair a device of the owner's named `name`, with the public key `key`, in
    `conn`'s database at `at`, as if its code had been typed in there: its id (1,
    the first paired, for the one the tests' items are signed by: see item)."""
    with storage.transaction(conn):
        done = conn.execute(
            "INSERT INTO owner_devices (name, key, made_at, paired_at) "
            "VALUES (?, ?, ?, ?)",
            (name, key, db_time(at), db_time(at)),
        )
    return done.lastrowid


def signed(fields, kind, device=1, at=NOW, key=DEVICE_KEY, nonce=None):
    """`fields`, signed for `kind` by the owner's device `device`, with `key` (the
    device's own, or a code, as typed in, as the form that pairs a device is
    signed), at `at`, as the app signs them (see hearth's frontdoor.devices), with
    the one-time number `nonce` (one of its own, if none)."""
    nonce = nonce or _base64url(os.urandom(16))
    ms = int(at.timestamp() * 1000)
    text = signed_text(kind, device, ms, nonce, fields)
    if isinstance(key, str):
        signature = sign(key, text)
    else:
        numbers = decode_dss_signature(key.sign(text, ec.ECDSA(hashes.SHA256())))
        signature = _base64url(b"".join(n.to_bytes(NUMBER_BYTES) for n in numbers))
    return {**fields, SIGNED: f"{device}.{ms}.{nonce}.{signature}"}


def pairing(code, at=NOW, key=DEVICE_KEY):
    """The form that pairs the device whose key is `key` with `code`, as hearth
    shows it, at `at`, as the app sends it: with the key's public half, signed with
    the code as typed in."""
    fields = {KEY: public_half(key)}
    return signed(fields, PAIR, device=0, at=at, key=code.replace("-", ""))


def item(
    fields,
    kind="/api/note",
    person="keeper",
    language="en",
    method="POST",
    signed_at=NOW,
):
    """An item as the front door gives it to hearth at its turn at the queue:
    `fields`, asked at `kind` with `method` (POST to do, GET to read), by `person`,
    in `language`, with an id of its own. The owner's forms (POST) are signed by the
    device the tests pair first (see paired_device) at `signed_at`, unless it is
    None, as are fields that are not a form's."""
    if (
        person == "keeper"
        and method == "POST"
        and signed_at is not None
        and isinstance(fields, dict)
        and all(isinstance(value, str) for value in fields.values())
    ):
        fields = signed(fields, kind, at=signed_at)
    return {
        "id": secrets.token_hex(16),
        "kind": kind,
        "method": method,
        "person": person,
        "language": language,
        "fields": fields,
        "at": int(time.time() * 1000),
    }


# --- Logging in ---------------------------------------------------------------------

# A friend, by their id, as hearth names them; and the cookie a device is logged in by.
FRIEND = "0b9f6a52-3c1e-4d7a-9f00-5e2b8c1d4a77"
COOKIE = "hearth_session"


def invite(folder, person=FRIEND, name="Mossy", devices=3):
    """A link made at the front door kept in `folder`: its token."""
    code = r"echo \FrontDoor\make_invite($store, ...$given);"
    done = at_front_door(folder, code, [person, name, devices])
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def owner_link(folder):
    """The owner's link, made anew: its token."""
    done = at_front_door(folder, r"echo \FrontDoor\make_owner_link($store);")
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def revoke(folder, person):
    code = r"\FrontDoor\revoke_person($store, $given);"
    assert at_front_door(folder, code, person).returncode == 0


def from_door(port):
    """The headers a form on the front door's own page is sent with."""
    return {
        "Origin": f"http://127.0.0.1:{port}",
        "Content-Type": "application/x-www-form-urlencoded",
    }


def log_in(port, token, headers=None):
    """Press the button on the page `token`'s link opens: its status, headers and
    body."""
    sent = headers if headers is not None else from_door(port)
    return ask(port, "/welcome", "POST", sent, f"invite={token}".encode())


def device_of(headers):
    """The device's token in the cookie the front door set."""
    found = re.fullmatch(rf"{COOKIE}=([0-9a-f]{{64}}); .*", headers["Set-Cookie"])
    assert found is not None, headers["Set-Cookie"]
    return found[1]


# What the front door says of who is logged in when no one is: no one, with the
# words to read how logging in works all the same.
NO_ONE = {"name": None, "how": "How logging in works"}


def me(port, device=None, headers=None):
    asked = {**(headers or {})}
    if device is not None:
        asked["Cookie"] = f"{COOKIE}={device}"
    status, _, body = ask(port, "/api/me", headers=asked)
    assert status == 200
    return json.loads(body)
