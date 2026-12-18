"""The owner's devices at the front door. Its host is not trusted, so every owner form
is signed on a paired device with an ECDSA key the front door never sees, or refused
(reads and friends' notes are not signed). A host could still change the app itself.
"""

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from hearth import storage
from hearth.errors import HearthError
from hearth.storage import columns, db_time, from_row

# The pairing form's path, and the fields that carry a signature and a public key.
PAIR = "/api/pair"
SIGNED = "signed"
KEY = "key"
# A code: RFC 4648's base32 (no 0, 1, 8 or 9 to mistake for O, I or B), its length,
# the groups it is read in, and how long it lasts.
BASE32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
CODE_CHARACTERS = 25
CODE_GROUP = 5
CODE_LASTS = timedelta(minutes=10)
# How far a form's signing may be from hearth's clock, either way; one-time numbers
# are kept a little longer, as the time kept with them is to the second.
SIGNED_WITHIN = timedelta(minutes=10)
NONCES_KEPT_FOR = SIGNED_WITHIN + timedelta(minutes=1)
MOST_NAME_CHARACTERS = 40
# A signature: the device's id (0 when pairing), when, in ms, then the one-time
# number and signature in unpadded base64url, by the code (32 bytes) or key (64).
SIGNATURE = re.compile(
    r"(?P<device>0|[1-9][0-9]{0,17})\.(?P<at>[0-9]{1,15})\."
    r"(?P<nonce>[A-Za-z0-9_-]{22})\."
    r"(?P<signature>[A-Za-z0-9_-]{43}|[A-Za-z0-9_-]{86})"
)
# What a device's public key looks like: a point on P-256, uncompressed (65 bytes),
# in base64url, with no padding, as browsers give it.
PUBLIC_KEY = re.compile(r"[A-Za-z0-9_-]{87}")
# Bytes in each of a signature's two numbers, r and s, one after the other.
NUMBER_BYTES = 32
# What every signed text begins with, so a signature made for something else is
# never taken for one of these.
SIGNED_FOR = b"hearth owner form\n"


# Why a form is not taken: not signed by a paired device, or, pairing, by a waiting
# code; its device's clock too far off; or unreadable, or sent before.
type Unsigned = Literal["unpaired", "code", "clock", "unreadable"]


class DeviceError(HearthError):
    """A device cannot be paired as asked: why, in a sentence."""


class FormNotTaken(DeviceError):
    """A form not taken from a device: why, in a word, for the front door to say."""

    def __init__(self, why: Unsigned) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Device:
    """One of the owner's devices; `paired_at` None while its code waits, `used_at` when
    it last signed a form."""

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
        """A pairing code for `name`, replacing any still waiting for it. Raises
        DeviceError for a bad name, or one a paired device already has."""
        name = name.strip()
        if not name or len(name) > MOST_NAME_CHARACTERS or not name.isprintable():
            raise DeviceError(
                f"A device's name is 1 to {MOST_NAME_CHARACTERS} characters, all of "
                "them ones that can be shown."
            )
        code = "".join(secrets.choice(BASE32) for _ in range(CODE_CHARACTERS))
        with storage.transaction(self.conn):
            self._forget_unpaired(now)
            named = self._select("name = ?", (name,))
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
        """Paired devices and those whose code still waits at `now`, by name."""
        rows = self._select(
            "paired_at IS NOT NULL OR made_at > ?", (db_time(now - CODE_LASTS),)
        )
        return [from_row(Device, row) for row in rows]

    def paired(self) -> list[Device]:
        """Every device paired, by name."""
        return [from_row(Device, row) for row in self._select("paired_at IS NOT NULL")]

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
        """The device that signed the form `fields` to `kind` (for PAIR, the one now
        paired) and the form's other fields. Raises FormNotTaken, with why, if not."""
        signed = fields.get(SIGNED)
        rest = {name: value for name, value in fields.items() if name != SIGNED}
        found = SIGNATURE.fullmatch(signed) if signed is not None else None
        if found is None:
            raise FormNotTaken("unpaired")
        device, at = int(found["device"]), int(found["at"])
        nonce, signature = found["nonce"], found["signature"]
        try:
            text = signed_text(kind, device, at, nonce, rest)
        except UnicodeEncodeError:
            raise FormNotTaken("unreadable") from None
        pairs = kind == PAIR
        if pairs != (device == 0):
            raise FormNotTaken("unreadable" if pairs else "unpaired")
        key = rest.get(KEY)
        if pairs and (key is None or public_key(key) is None):
            raise FormNotTaken("unreadable")
        with storage.transaction(self.conn):
            self._forget_unpaired(now)
            signer = (
                self._waiting(text, signature, now)
                if pairs
                else self._paired(device, text, signature)
            )
            if signer is None:
                raise FormNotTaken("code" if pairs else "unpaired")
            signed_at = datetime.fromtimestamp(at / 1000, UTC)
            if abs(now - signed_at) > SIGNED_WITHIN:
                raise FormNotTaken("clock")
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
                raise FormNotTaken("unreadable") from None
            if pairs:
                # The device's key in its code's place, which then signs nothing.
                self.conn.execute(
                    "UPDATE owner_devices SET code = NULL, key = ?, paired_at = ? "
                    "WHERE id = ?",
                    (key, db_time(now), signer.id),
                )
            row = self.conn.execute(
                "UPDATE owner_devices SET used_at = ? WHERE id = ? "
                f"RETURNING {columns(Device)}",
                (db_time(now), signer.id),
            ).fetchone()
        return from_row(Device, row), rest

    def _waiting(self, text: bytes, signature: str, now: datetime) -> Device | None:
        """The waiting device whose code signed `text` as `signature`, if any."""
        rows = self._select(
            "paired_at IS NULL AND made_at > ?", (db_time(now - CODE_LASTS),)
        )
        for row in rows:
            if _code_signs(row["code"], text, signature):
                return from_row(Device, row)
        return None

    def _paired(self, device: int, text: bytes, signature: str) -> Device | None:
        """The paired device `device`, if it signed `text` as `signature`."""
        rows = self._select("id = ? AND paired_at IS NOT NULL", (device,))
        if not rows or not _key_signs(rows[0]["key"], text, signature):
            return None
        return from_row(Device, rows[0])

    def _select(self, where: str, values: Sequence[object] = ()) -> list[sqlite3.Row]:
        """The devices `where` picks, by name, each with its code or key."""
        return self.conn.execute(
            f"SELECT {columns(Device)}, code, key FROM owner_devices "
            f"WHERE {where} ORDER BY name",
            values,
        ).fetchall()

    def _forget_unpaired(self, now: datetime) -> None:
        """Forget every code run out by `now` without a device typing it in."""
        self.conn.execute(
            "DELETE FROM owner_devices WHERE paired_at IS NULL AND made_at <= ?",
            (db_time(now - CODE_LASTS),),
        )


def signed_text(
    kind: str, device: int, at: int, nonce: str, fields: Mapping[str, str]
) -> bytes:
    """The bytes a device signs for a form, as the app's asking/signing.ts makes them:
    fields by name in UTF-8 order, each name and value length-prefixed so no two forms
    read alike. `at` is ms since 1970; raises UnicodeEncodeError if not UTF-8."""
    text = SIGNED_FOR + f"{kind}\n{device}\n{at}\n{nonce}\n".encode()
    for name in sorted(fields, key=lambda name: name.encode()):
        for part in (name, fields[name]):
            encoded = part.encode()
            text += f"{len(encoded)}:".encode() + encoded
    return text


def pairing_signature(code: str, text: bytes) -> str:
    """`text` signed with the pairing `code`: HMAC-SHA256, in unpadded base64url."""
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
    return hmac.compare_digest(pairing_signature(code, text), signature)


def _key_signs(key: str, text: bytes, signature: str) -> bool:
    """Whether `key` signed `text` as `signature`: ECDSA on P-256 with SHA-256."""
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
