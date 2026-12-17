"""The owner's devices at the front door (see frontdoor.devices): a code made at
home pairs one, once, while it lasts; and the owner's forms are taken only signed by
a device paired, within ten minutes of hearth's clock, each once."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fakes import NOW
from front_door import (
    DEVICE_CODE,
    DEVICE_PUBLIC_KEY,
    paired_device,
    pairing,
    public_half,
    signed,
)

from hearth import storage
from hearth.frontdoor.devices import (
    CODE_LASTS,
    KEY,
    PAIR,
    SIGNED,
    SIGNED_WITHIN,
    DeviceError,
    Devices,
    FormNotTaken,
    pairing_signature,
    signed_text,
)

NOTE = {"note": "Hello."}
# The example the app's own test (asking/signing.test.ts) signs too: a form's fields,
# when, by the device's clock, and a one-time number.
HELLO = "".join(chr(code) for code in (0x3053, 0x3093, 0x306B, 0x3061, 0x306F))
EXAMPLE = {"note": f"Hello, Juniper! {HELLO}", "from": "keeper", "about": ""}
EXAMPLE_AT = 1764590400000
EXAMPLE_NONCE = "AAECAwQFBgcICQoLDA0ODw"
# A key of another device's.
ANOTHER_KEY = ec.derive_private_key(int.from_bytes(b"another device"), ec.SECP256R1())


@pytest.fixture
def devices(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Devices(conn)
    conn.close()


def refused(devices, kind, fields, at=NOW):
    """Why `fields`, sent to `kind`, are not taken at `at`, in a word."""
    with pytest.raises(FormNotTaken) as refusal:
        devices.signer(kind, fields, at)
    return refusal.value.why


# Why a form is refused: not signed by a paired device; pairing, with a code not
# waiting; signed too far from hearth's clock; and sent before, or not readable.
UNPAIRED = "unpaired"
NOT_A_CODE = "code"
CLOCK = "clock"
SENT_BEFORE = UNREADABLE = "unreadable"


def test_signing_is_as_the_app_signs():
    # The same example as the app's own test (asking/signing.test.ts): what a device
    # signs, its fields by name, each written by its length in UTF-8.
    text = signed_text("/api/note", 3, EXAMPLE_AT, EXAMPLE_NONCE, EXAMPLE)
    assert text == (
        b"hearth owner form\n/api/note\n3\n1764590400000\nAAECAwQFBgcICQoLDA0ODw\n"
        b"5:about0:4:from6:keeper4:note31:Hello, Juniper! " + HELLO.encode()
    )
    signature = pairing_signature("MZXW6YTBOI2DMNBVGQ3TQOJQG", text)
    assert signature == "kx0Y3aJuETVq_ApuBewDNmBVGeS8GYoqMiHojdvE8_I"


def test_a_device_s_key_signs_as_browsers_sign(devices):
    # The same example as the app's own test, which checks this signature by the
    # tests' device's key as browsers check one.
    paired_device(devices.conn)
    signature = (
        "d2jnQaWdzoUSpzA44T09kOOw10yRjRlQU-0QbqvLpfmNLQkERo6_P2w-0NnmxY3YGT4DUTwolz9A"
        "FRYXxc0pRw"
    )
    form = {**EXAMPLE, SIGNED: f"1.{EXAMPLE_AT}.{EXAMPLE_NONCE}.{signature}"}
    at = datetime.fromtimestamp(EXAMPLE_AT / 1000, UTC)
    assert devices.signer("/api/note", form, at)[1] == EXAMPLE


def test_a_code_pairs_a_device_by_the_name_given_it(devices):
    code = devices.new_code(" phone ", NOW)
    assert re.fullmatch(r"([A-Z2-7]{5}-){4}[A-Z2-7]{5}", code)
    (waiting,) = devices.everyone(NOW)
    assert (waiting.name, waiting.paired_at) == ("phone", None)
    assert devices.paired() == []
    later = NOW + timedelta(minutes=9)
    # Signed with the code as typed in alone.
    as_shown = signed({KEY: DEVICE_PUBLIC_KEY}, PAIR, device=0, at=later, key=code)
    assert refused(devices, PAIR, as_shown, later) == NOT_A_CODE
    device, fields = devices.signer(PAIR, pairing(code, at=later), later)
    assert (device.name, device.paired_at, device.used_at) == ("phone", later, later)
    assert fields == {KEY: DEVICE_PUBLIC_KEY}
    assert devices.paired() == [device]
    # And its own key signs the owner's forms from then on, and the code nothing.
    note = signed(NOTE, "/api/note", device=device.id, at=later)
    assert devices.signer("/api/note", note, later)[1] == NOTE
    typed = code.replace("-", "")
    note = signed(NOTE, "/api/note", device=device.id, at=later, key=typed)
    assert refused(devices, "/api/note", note, later) == UNPAIRED
    kept = devices.conn.execute("SELECT code, key FROM owner_devices").fetchall()
    assert [tuple(row) for row in kept] == [(None, DEVICE_PUBLIC_KEY)]


def test_a_code_lasts_ten_minutes_and_pairs_one_device(devices):
    code = devices.new_code("phone", NOW)
    late = NOW + CODE_LASTS + timedelta(seconds=1)
    assert refused(devices, PAIR, pairing(code, at=late), late) == NOT_A_CODE
    assert devices.everyone(late) == []
    code = devices.new_code("phone", NOW)
    devices.signer(PAIR, pairing(code), NOW)
    again = pairing(code, key=ANOTHER_KEY)
    assert refused(devices, PAIR, again, NOW) == NOT_A_CODE


def test_a_new_code_for_a_name_waiting_takes_the_place_of_the_one_before(devices):
    before = devices.new_code("phone", NOW)
    after = devices.new_code("Phone", NOW)
    assert refused(devices, PAIR, pairing(before), NOW) == NOT_A_CODE
    assert devices.signer(PAIR, pairing(after), NOW)[0].name == "Phone"


def test_a_key_put_in_the_place_of_the_device_s_is_refused(devices):
    # As a front door would, to sign as the owner with a key of its own.
    code = devices.new_code("phone", NOW)
    swapped = {**pairing(code), KEY: public_half(ANOTHER_KEY)}
    assert refused(devices, PAIR, swapped) == NOT_A_CODE
    # And the code still waits for the device's own.
    assert devices.signer(PAIR, pairing(code), NOW)[0].name == "phone"


@pytest.mark.parametrize(
    "key",
    [
        None,
        "",
        DEVICE_PUBLIC_KEY[:-1],
        f"{DEVICE_PUBLIC_KEY}A",
        f"{DEVICE_PUBLIC_KEY[:-1]}=",
        # Not a point on the curve, or not marked as a whole (uncompressed) one.
        f"{DEVICE_PUBLIC_KEY[:-2]}AA",
        f"A{DEVICE_PUBLIC_KEY[1:]}",
        "A" * 87,
    ],
)
def test_the_form_that_pairs_carries_a_public_key(devices, key):
    code = devices.new_code("phone", NOW).replace("-", "")
    fields = {} if key is None else {KEY: key}
    form = signed(fields, PAIR, device=0, key=code)
    assert refused(devices, PAIR, form) == UNREADABLE
    assert devices.paired() == []


@pytest.mark.parametrize("name", ["", "   ", "x" * 41, "tab\there"])
def test_a_device_s_name_is_one_that_can_be_shown(devices, name):
    with pytest.raises(DeviceError, match="1 to 40 characters"):
        devices.new_code(name, NOW)


def test_a_paired_device_s_name_is_its_own(devices):
    paired_device(devices.conn, name="laptop")
    with pytest.raises(DeviceError, match='"Laptop" is paired already'):
        devices.new_code("Laptop", NOW)


def test_a_device_forgotten_signs_nothing_taken(devices):
    paired_device(devices.conn)
    assert devices.forget(" Laptop ")
    assert not devices.forget("laptop")
    assert devices.paired() == []
    assert refused(devices, "/api/note", signed(NOTE, "/api/note"), NOW) == UNPAIRED


@pytest.mark.parametrize(
    "fields",
    [
        NOTE,
        {**NOTE, SIGNED: ""},
        {**NOTE, SIGNED: "1.2.3.4"},
        # Changed after it was signed, or signed for somewhere else.
        {**signed(NOTE, "/api/note"), "note": "Goodbye."},
        {**signed({"note": "Hello"}, "/api/note"), "note": "Hello."},
        signed(NOTE, "/api/hide"),
        # By a device not paired, or none, or with another key, or a code.
        signed(NOTE, "/api/note", device=2),
        signed(NOTE, "/api/note", device=0),
        signed(NOTE, "/api/note", key=ANOTHER_KEY),
        signed(NOTE, "/api/note", key=DEVICE_CODE),
    ],
)
def test_a_form_not_signed_by_a_paired_device_is_refused(devices, fields):
    paired_device(devices.conn)
    assert refused(devices, "/api/note", fields) == UNPAIRED


def test_the_form_that_pairs_names_no_device(devices):
    paired_device(devices.conn)
    pairing = signed({}, PAIR, device=1)
    assert refused(devices, PAIR, pairing) == SENT_BEFORE


@pytest.mark.parametrize("way", [1, -1])
def test_a_form_is_taken_within_ten_minutes_of_hearth_s_clock(devices, way):
    paired_device(devices.conn)
    within = signed(NOTE, "/api/note", at=NOW + way * SIGNED_WITHIN)
    devices.signer("/api/note", within, NOW)
    beyond = NOW + way * (SIGNED_WITHIN + timedelta(seconds=1))
    assert refused(devices, "/api/note", signed(NOTE, "/api/note", at=beyond)) == CLOCK


def test_each_form_is_taken_once(devices):
    paired_device(devices.conn)
    note = signed(NOTE, "/api/note")
    devices.signer("/api/note", note, NOW)
    assert refused(devices, "/api/note", note) == SENT_BEFORE
    # Its one-time number is forgotten once the form could no longer be taken.
    much_later = NOW + SIGNED_WITHIN * 3
    devices.signer("/api/note", signed(NOTE, "/api/note", at=much_later), much_later)
    kept = devices.conn.execute("SELECT COUNT(*) FROM device_nonces").fetchone()[0]
    assert kept == 1


def test_a_signed_form_says_when_its_device_was_last_used(devices):
    paired_device(devices.conn)
    later = NOW + timedelta(minutes=5)
    device, _ = devices.signer("/api/note", signed(NOTE, "/api/note", at=later), later)
    assert (device.paired_at, device.used_at) == (NOW, later)
    assert DEVICE_PUBLIC_KEY not in repr(device)
