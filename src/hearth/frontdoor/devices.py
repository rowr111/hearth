"""The owner's devices at the front door, and the forms they sign there.

The front door runs on a web host hearth cannot vouch for, and anyone with the
owner's cookie from it could ask hearth to do anything the owner's pages do. So
each of the owner's forms that comes in at the front door is signed on the device
it was sent from, with a key the front door never sees, and one hearth cannot
check is refused, never done. Reads, and friends' notes, are not signed.

A device is paired once: `hearth front-door pair-device NAME`, run here, makes a
code (CODE_CHARACTERS of BASE32) that lasts CODE_LASTS. Typed into the "This
device" card on the owner's Friends page at the front door, it signs the form that
pairs the device (PAIR), so the code never leaves the device. That form carries,
in its KEY field, the public half of a key the browser makes for the device, the
private half kept where the app can sign with it but never read it. hearth keeps
the public key in the code's place, and the code signs nothing more: every form
after is signed with the device's own key (ECDSA on P-256, with SHA-256), which
hearth can check but not make, so not even a copy of hearth's data can sign as the
owner. hearth then knows the device by its id, and the owner by its name. A device
forgotten (`front-door forget-device NAME`) signs nothing hearth takes again.

A form is signed (see signed_text) with what it asks (its path and fields), the
device, when (in milliseconds, by the device's clock) and a one-time number, all
carried in its SIGNED field; it is taken only within SIGNED_WITHIN of hearth's
clock, and each number only once.

None of this guards against a front door that changes the app it serves while the
owner visits, so that it signs what the front door wants.
"""

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from hearth import storage
from hearth.errors import HearthError
from hearth.storage import db_time, parse_db_time, parse_db_time_or_none

# Where the form that pairs a device is sent, the field a form's signature is
# carried in, and the field the form that pairs a device carries its public key in.
PAIR = "/api/pair"
SIGNED = "signed"
KEY = "key"
# What a code is made of (RFC 4648's base32, which has no 0, 1, 8 or 9 to mistake
# for O, I or B), how long it is, in groups of how many for reading, and how long
# it lasts.
BASE32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
CODE_CHARACTERS = 25
CODE_GROUP = 5
CODE_LASTS = timedelta(minutes=10)
# How far a form's signing may be from hearth's clock, either way, for it to be
# taken; and how long a one-time number is kept, a little longer, as the time it
# is kept with is to the second.
SIGNED_WITHIN = timedelta(minutes=10)
NONCES_KEPT_FOR = SIGNED_WITHIN + timedelta(minutes=1)
# The most characters a device's name may have.
MOST_NAME_CHARACTERS = 40
# What a signature looks like: the device's id (none, 0, for the form that pairs
# it), when it was signed, in milliseconds, the one-time number and the signature
# itself, both in base64url, with no padding: by the code (32 bytes) for the form
# that pairs a device, and by the device's key (64) for any other.
SIGNATURE = re.compile(
    r"(?P<device>0|[1-9][0-9]{0,17})\.(?P<at>[0-9]{1,15})\."
    r"(?P<nonce>[A-Za-z0-9_-]{22})\."
    r"(?P<signature>[A-Za-z0-9_-]{43}|[A-Za-z0-9_-]{86})"
)
# What a device's public key looks like: a point on P-256, uncompressed (65 bytes),
# in base64url, with no padding, as browsers give it.
PUBLIC_KEY = re.compile(r"[A-Za-z0-9_-]{87}")
# How many bytes each of the two numbers of a signature by a device's key (r and
# s, one after the other, as browsers sign) is.
NUMBER_BYTES = 32
# What every signed text begins with, so a signature made for something else is
# never taken for one of these.
SIGNED_FOR = b"hearth owner form\n"


# Why a form is not taken from a device (see Devices.signer): it is not signed by a
# device paired; pairing, it is not signed with a code waiting; its device's clock
# is too far from hearth's; or it cannot be read, or was sent before.
type Unsigned = Literal["unpaired", "code", "clock", "unreadable"]


class DeviceError(HearthError):
    """A device cannot be paired as asked: why, in a sentence."""


class NotTaken(DeviceError):
    """A form not taken from a device (see Devices.signer): why, in a word, for the
    front door to say (see frontdoor.queue)."""

    def __init__(self, why: Unsigned) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Device:
    """One of the owner's devices (the owner_devices table): its id, its name, when
    its code was made, when it was paired (None while its code waits to be typed
    in), and when it last signed a form."""

    id: int
    name: str
    made_at: datetime
    paired_at: datetime | None
    used_at: datetime | None


class Devices:
    """The owner's devices at the front door, paired and waiting to be."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def new_code(self, name: str, now: datetime) -> str:
        """A code to pair a device named `name` (see the module), from `now`, for
        CODE_LASTS: shown in groups of CODE_GROUP, joined by hyphens. A code waiting
        for a device of the same name gives way to it. Raises DeviceError if the name
        is not one a device can have, or a paired device has it."""
        name = name.strip()
        if not name or len(name) > MOST_NAME_CHARACTERS or not name.isprintable():
            raise DeviceError(
                f"A device's name is 1 to {MOST_NAME_CHARACTERS} characters, all of "
                "them ones that can be shown."
            )
        code = "".join(secrets.choice(BASE32) for _ in range(CODE_CHARACTERS))
        with storage.transaction(self.conn):
            self._forget_unpaired(now)
            named = self._select("name = ?", name)
            if named and named[0]["paired_at"] is not None:
                raise DeviceError(
                    f'A device named "{name}" is paired already: forget it first, or '
                    "give this one another name."
                )
            self.conn.execute("DELETE FROM owner_devices WHERE name = ?", (name,))
            self.conn.execute(
                "INSERT INTO owner_devices (name, code, made_at) VALUES (?, ?, ?)",
                (name, code, db_time(now)),
            )
        return "-".join(
            code[at : at + CODE_GROUP] for at in range(0, len(code), CODE_GROUP)
        )

    def everyone(self, now: datetime) -> list[Device]:
        """Every device paired, and every one whose code still waits at `now`, by
        name."""
        rows = self._select(
            "paired_at IS NOT NULL OR made_at > ?", db_time(now - CODE_LASTS)
        )
        return [_device(row) for row in rows]

    def paired(self) -> list[Device]:
        """Every device paired, by name."""
        return [_device(row) for row in self._select("paired_at IS NOT NULL")]

    def forget(self, name: str) -> bool:
        """Forget the device named `name`, paired or waiting to be, so nothing it
        signs is taken again: whether there was one."""
        with storage.transaction(self.conn):
            forgotten = self.conn.execute(
                "DELETE FROM owner_devices WHERE name = ?", (name.strip(),)
            )
        return forgotten.rowcount > 0

    def signer(
        self, kind: str, fields: Mapping[str, str], now: datetime
    ) -> tuple[Device, dict[str, str]]:
        """The device that signed the owner's form `fields`, sent to `kind`, by its
        SIGNED field, now taken as theirs (see the module), at `now`; or, for PAIR,
        the device it pairs, paired now. With the form's own fields: the rest.
        Raises NotTaken, saying why, if it is not one to take."""
        signed = fields.get(SIGNED)
        rest = {name: value for name, value in fields.items() if name != SIGNED}
        found = SIGNATURE.fullmatch(signed) if signed is not None else None
        if found is None:
            raise NotTaken("unpaired")
        device, at = int(found["device"]), int(found["at"])
        nonce, signature = found["nonce"], found["signature"]
        try:
            text = signed_text(kind, device, at, nonce, rest)
        except UnicodeEncodeError:
            raise NotTaken("unreadable") from None
        pairs = kind == PAIR
        if pairs != (device == 0):
            raise NotTaken("unreadable" if pairs else "unpaired")
        key = rest.get(KEY)
        if pairs and (key is None or public_key(key) is None):
            raise NotTaken("unreadable")
        with storage.transaction(self.conn):
            self._forget_unpaired(now)
            signer = (
                self._waiting(text, signature, now)
                if pairs
                else self._paired(device, text, signature)
            )
            if signer is None:
                raise NotTaken("code" if pairs else "unpaired")
            signed_at = datetime.fromtimestamp(at / 1000, UTC)
            if abs(now - signed_at) > SIGNED_WITHIN:
                raise NotTaken("clock")
            self.conn.execute(
                "DELETE FROM device_nonces WHERE signed_at < ?",
                (db_time(now - NONCES_KEPT_FOR),),
            )
            try:
                self.conn.execute(
                    "INSERT INTO device_nonces (device, nonce, signed_at) "
                    "VALUES (?, ?, ?)",
                    (signer.id, nonce, db_time(signed_at)),
                )
            except sqlite3.IntegrityError:
                # Sent before: what the front door, or anyone, gives again.
                raise NotTaken("unreadable") from None
            if pairs:
                # The device's key in its code's place, which then signs nothing.
                self.conn.execute(
                    "UPDATE owner_devices SET code = NULL, key = ?, paired_at = ? "
                    "WHERE id = ?",
                    (key, db_time(now), signer.id),
                )
            self.conn.execute(
                "UPDATE owner_devices SET used_at = ? WHERE id = ?",
                (db_time(now), signer.id),
            )
        [row] = self._select("id = ?", signer.id)
        return _device(row), rest

    def _waiting(self, text: bytes, signature: str, now: datetime) -> Device | None:
        """The device whose code, still waiting at `now`, signed `text` as
        `signature`, if any."""
        rows = self._select(
            "paired_at IS NULL AND made_at > ?", db_time(now - CODE_LASTS)
        )
        for row in rows:
            if _code_signs(row["code"], text, signature):
                return _device(row)
        return None

    def _paired(self, device: int, text: bytes, signature: str) -> Device | None:
        """The paired device `device`, if it signed `text` as `signature`."""
        rows = self._select("id = ? AND paired_at IS NOT NULL", device)
        if not rows or not _key_signs(rows[0]["key"], text, signature):
            return None
        return _device(rows[0])

    def _select(self, where: str, *values: object) -> list[sqlite3.Row]:
        """The devices `where` picks, its places filled from `values`, by name, each
        with its code or key."""
        return self.conn.execute(
            "SELECT id, name, code, key, made_at, paired_at, used_at "
            f"FROM owner_devices WHERE {where} ORDER BY name",
            values,
        ).fetchall()

    def _forget_unpaired(self, now: datetime) -> None:
        """Forget every code that has run out by `now` without a device typing it
        in."""
        self.conn.execute(
            "DELETE FROM owner_devices WHERE paired_at IS NULL AND made_at <= ?",
            (db_time(now - CODE_LASTS),),
        )


def signed_text(
    kind: str, device: int, at: int, nonce: str, fields: Mapping[str, str]
) -> bytes:
    """What a device signs for a form sent to `kind`, by `device` (0 for the form
    that pairs it), at `at` (milliseconds since 1970, by its clock), with the
    one-time number `nonce`, of the form's `fields`, the signature left out: as the
    app makes it (its data/signing.ts). Its fields go by name, in the order of
    their UTF-8, each name and value written as its length in bytes, a colon, and
    itself, so no two forms are ever written alike. Raises UnicodeEncodeError for
    text that cannot be UTF-8."""
    text = SIGNED_FOR + f"{kind}\n{device}\n{at}\n{nonce}\n".encode()
    for name in sorted(fields, key=lambda name: name.encode()):
        for part in (name, fields[name]):
            encoded = part.encode()
            text += f"{len(encoded)}:".encode() + encoded
    return text


def sign(code: str, text: bytes) -> str:
    """The signature of `text` with the code `code`, as typed in, as the form that
    pairs a device is signed: HMAC-SHA256, in base64url, with no padding."""
    digest = hmac.new(code.encode(), text, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def public_key(key: str) -> ec.EllipticCurvePublicKey | None:
    """The device's public key `key` (see PUBLIC_KEY), or None if it is not one."""
    if PUBLIC_KEY.fullmatch(key) is None:
        return None
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), _unbase64url(key)
        )
    except ValueError:
        return None


def _code_signs(code: str, text: bytes, signature: str) -> bool:
    """Whether `signature` is `text`'s, signed with the code `code`."""
    return hmac.compare_digest(sign(code, text), signature)


def _key_signs(key: str, text: bytes, signature: str) -> bool:
    """Whether `signature` is `text`'s, signed by the device whose public key is
    `key`: ECDSA on P-256, with SHA-256, its two numbers one after the other (see
    NUMBER_BYTES)."""
    public = public_key(key)
    numbers = _unbase64url(signature)
    if public is None or len(numbers) != 2 * NUMBER_BYTES:
        return False
    r = int.from_bytes(numbers[:NUMBER_BYTES])
    s = int.from_bytes(numbers[NUMBER_BYTES:])
    try:
        public.verify(encode_dss_signature(r, s), text, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return False
    return True


def _unbase64url(text: str) -> bytes:
    """The bytes `text` is in base64url, with no padding."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _device(row: sqlite3.Row) -> Device:
    return Device(
        id=row["id"],
        name=row["name"],
        made_at=parse_db_time(row["made_at"]),
        paired_at=parse_db_time_or_none(row["paired_at"]),
        used_at=parse_db_time_or_none(row["used_at"]),
    )
