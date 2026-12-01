"""The owner's devices at the front door (see frontdoor.devices): a code made at
home pairs one, once, while it lasts; and the owner's forms are taken only signed by
a device paired, within ten minutes of hearth's clock, each once."""

import re
from datetime import timedelta
from http import HTTPStatus

import pytest
from fakes import NOW
from front_door import DEVICE_CODE, paired_device, signed

from hearth import storage
from hearth.frontdoor.devices import (
    CODE_LASTS,
    PAIR,
    SIGNED,
    SIGNED_WITHIN,
    DeviceError,
    Devices,
    sign,
    signed_text,
)
from hearth.site.api.shared import Refused
from hearth.site.words import load_words

WORDS = load_words()["en"]
NOTE = {"note": "Hello."}


@pytest.fixture
def devices(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Devices(conn)
    conn.close()


def refused(devices, kind, fields, at=NOW):
    """Why `fields`, sent to `kind`, are not taken at `at`: what is said, with the
    status."""
    with pytest.raises(Refused) as refusal:
        devices.signer(WORDS, kind, fields, at)
    return refusal.value.status, refusal.value.said[0]


# Why a form is refused: not signed by a paired device; pairing, with a code not
# waiting; signed too far from hearth's clock; and sent before, or not readable.
UNPAIRED = (HTTPStatus.FORBIDDEN, WORDS.say("errors.device.unpaired"))
NOT_A_CODE = (HTTPStatus.FORBIDDEN, WORDS.say("errors.device.code"))
CLOCK = (HTTPStatus.FORBIDDEN, WORDS.say("errors.device.clock"))
SENT_BEFORE = (HTTPStatus.BAD_REQUEST, "That request could not be read.")


def test_signing_is_as_the_app_signs():
    # The same example as the app's own test (data/signing.test.ts): what a device
    # signs, its fields by name, each written by its length in UTF-8.
    hello = "".join(chr(code) for code in (0x3053, 0x3093, 0x306B, 0x3061, 0x306F))
    fields = {"note": f"Hello, Juniper! {hello}", "from": "keeper", "about": ""}
    text = signed_text("/api/note", 3, 1764590400000, "AAECAwQFBgcICQoLDA0ODw", fields)
    assert text == (
        b"hearth owner form\n/api/note\n3\n1764590400000\nAAECAwQFBgcICQoLDA0ODw\n"
        b"5:about0:4:from6:keeper4:note31:Hello, Juniper! " + hello.encode()
    )
    signature = sign("MZXW6YTBOI2DMNBVGQ3TQOJQG", text)
    assert signature == "kx0Y3aJuETVq_ApuBewDNmBVGeS8GYoqMiHojdvE8_I"


def test_a_code_pairs_a_device_by_the_name_given_it(devices):
    code = devices.new_code(" phone ", NOW)
    assert re.fullmatch(r"([A-Z2-7]{5}-){4}[A-Z2-7]{5}", code)
    (waiting,) = devices.everyone(NOW)
    assert (waiting.name, waiting.paired_at) == ("phone", None)
    assert devices.paired() == []
    later = NOW + timedelta(minutes=9)
    pairing = signed({}, PAIR, device=0, at=later, code=code.replace("-", ""))
    device, fields = devices.signer(WORDS, PAIR, pairing, later)
    assert (device.name, device.paired_at, device.used_at) == ("phone", later, later)
    assert fields == {}
    assert devices.paired() == [device]
    # And it signs the owner's forms from then on.
    note = signed(NOTE, "/api/note", device=device.id, at=later, code=code[:5])
    assert refused(devices, "/api/note", note, later) == UNPAIRED
    note = signed(NOTE, "/api/note", device=device.id, at=later, code=code)
    assert refused(devices, "/api/note", note, later) == UNPAIRED
    note = signed(
        NOTE, "/api/note", device=device.id, at=later, code=code.replace("-", "")
    )
    assert devices.signer(WORDS, "/api/note", note, later)[1] == NOTE


def test_a_code_lasts_ten_minutes_and_pairs_one_device(devices):
    code = devices.new_code("phone", NOW).replace("-", "")
    late = NOW + CODE_LASTS + timedelta(seconds=1)
    pairing = signed({}, PAIR, device=0, at=late, code=code)
    assert refused(devices, PAIR, pairing, late) == NOT_A_CODE
    assert devices.everyone(late) == []
    code = devices.new_code("phone", NOW).replace("-", "")
    devices.signer(WORDS, PAIR, signed({}, PAIR, device=0, code=code), NOW)
    again = signed({}, PAIR, device=0, code=code)
    assert refused(devices, PAIR, again, NOW) == NOT_A_CODE


def test_a_new_code_for_a_name_waiting_takes_the_place_of_the_one_before(devices):
    before = devices.new_code("phone", NOW).replace("-", "")
    after = devices.new_code("Phone", NOW).replace("-", "")
    pairing = signed({}, PAIR, device=0, code=before)
    assert refused(devices, PAIR, pairing, NOW) == NOT_A_CODE
    pairing = signed({}, PAIR, device=0, code=after)
    assert devices.signer(WORDS, PAIR, pairing, NOW)[0].name == "Phone"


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
        # By a device not paired, or none, or with another key.
        signed(NOTE, "/api/note", device=2),
        signed(NOTE, "/api/note", device=0),
        signed(NOTE, "/api/note", code="A" * 25),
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
    devices.signer(WORDS, "/api/note", within, NOW)
    beyond = NOW + way * (SIGNED_WITHIN + timedelta(seconds=1))
    assert refused(devices, "/api/note", signed(NOTE, "/api/note", at=beyond)) == CLOCK


def test_each_form_is_taken_once(devices):
    paired_device(devices.conn)
    note = signed(NOTE, "/api/note")
    devices.signer(WORDS, "/api/note", note, NOW)
    assert refused(devices, "/api/note", note) == SENT_BEFORE
    # Its one-time number is forgotten once the form could no longer be taken.
    much_later = NOW + SIGNED_WITHIN * 3
    devices.signer(
        WORDS, "/api/note", signed(NOTE, "/api/note", at=much_later), much_later
    )
    kept = devices.conn.execute("SELECT COUNT(*) FROM device_nonces").fetchone()[0]
    assert kept == 1


def test_a_signed_form_says_when_its_device_was_last_used(devices):
    paired_device(devices.conn)
    later = NOW + timedelta(minutes=5)
    device, _ = devices.signer(
        WORDS, "/api/note", signed(NOTE, "/api/note", at=later), later
    )
    assert (device.paired_at, device.used_at) == (NOW, later)
    assert DEVICE_CODE not in repr(device)
