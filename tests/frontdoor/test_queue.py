"""The front door's queue: what comes in at the door, waiting for hearth to
fetch, do and answer."""

import json
import sqlite3
import time

import pytest
from front_door import (
    FRIEND,
    NEEDS_PHP,
    at_front_door,
    door_constant,
    enqueue,
    push,
    queued,
    running_front_door,
)

from hearth.frontdoor.devices import PAIR
from hearth.mail.people import SOMEONE
from hearth.site.routes import (
    ANONYMOUS_ACTIONS,
    APP_ACTIONS,
    DOOR_ACTIONS,
    FRIEND_ACTIONS,
)

pytestmark = NEEDS_PHP

QUEUE = "/from-hearth/queue"
TAKEN = {"status": 200, "body": {"said": "It is in the mailbox."}}


def test_what_may_be_queued_is_every_form_hearth_does_from_the_queue():
    """What the front door queues (QUEUE_KINDS) is each of the app's actions, those
    asked at the front door alone, and pairing the owner's device: none left out, so
    the front door never refuses a form hearth would do."""
    kinds = [*APP_ACTIONS, *DOOR_ACTIONS, PAIR]
    assert sorted(door_constant("store.php", "QUEUE_KINDS")) == sorted(kinds)


def test_a_friend_s_forms_the_front_door_counts_are_those_hearth_does_for_them():
    """What the front door takes from a friend (FRIEND_KINDS) is what hearth does
    for one (FRIEND_ACTIONS), and of those, a gift alone may be anonymous."""
    kinds = door_constant("store.php", "FRIEND_KINDS")
    assert set(kinds) == FRIEND_ACTIONS
    assert {door_constant("store.php", "GIFT")} == ANONYMOUS_ACTIONS
    assert door_constant("store.php", "SOMEONE") == SOMEONE


def test_hearth_s_first_turn_makes_the_queue(front_door, tmp_path):
    assert not (tmp_path / "store.sqlite3").exists()
    assert push(front_door, QUEUE, {"answers": {}}) == (
        200,
        {"waiting": [], "watching": [], "wanted": []},
    )
    assert queued(tmp_path) == []
    assert push(front_door, QUEUE, {"answers": {}}, secret="a guess")[0] == 403


def test_what_is_waiting_comes_oldest_first_and_twenty_at_most(front_door, tmp_path):
    first = enqueue(
        tmp_path,
        ["/api/note", FRIEND, "ja", {"note": "Hello!", "about": ""}],
        ["/api/hide", "keeper", "en", {}],
    )
    more = enqueue(
        tmp_path,
        *[["/api/craft", "keeper", "en", {"craft": str(n)}] for n in range(20)],
    )
    status, answer = push(front_door, QUEUE, {"answers": {}})
    assert status == 200
    waiting = answer["waiting"]
    assert [item["id"] for item in waiting] == [*first, *more[:18]]
    note, hide = waiting[:2]
    assert {key: note[key] for key in ("kind", "person", "language", "fields")} == {
        "kind": "/api/note",
        "person": FRIEND,
        "language": "ja",
        "fields": {"note": "Hello!", "about": ""},
    }
    assert abs(note["at"] - time.time() * 1000) < 60_000
    # No fields are still an object, as hearth reads them.
    assert hide["fields"] == {}


def test_a_friend_s_anonymous_gift_is_given_hearth_as_someone_s(front_door, tmp_path):
    anonymous = {"offering": "4", "anonymous": "1"}
    enqueue(
        tmp_path,
        ["/api/gift", FRIEND, "en", anonymous],
        ["/api/gift", FRIEND, "en", {"offering": "5"}],
        ["/api/gift", "keeper", "en", anonymous],
    )
    waiting = push(front_door, QUEUE, {"answers": {}})[1]["waiting"]
    assert [(item["person"], item["fields"]) for item in waiting] == [
        (SOMEONE, anonymous),
        (FRIEND, {"offering": "5"}),
        # The owner's own is signed by a device of theirs, and theirs to leave.
        ("keeper", anonymous),
    ]
    # Whose it is, the front door still keeps, to count it.
    assert [item["person"] for item in queued(tmp_path)] == [FRIEND, FRIEND, "keeper"]


def test_an_answer_is_taken_once_and_its_item_not_given_again(front_door, tmp_path):
    note, hide = enqueue(
        tmp_path,
        ["/api/note", "keeper", "en", {"note": "Hello!"}],
        ["/api/hide", "keeper", "en", {"letter": "3"}],
    )
    status, answer = push(front_door, QUEUE, {"answers": {note: TAKEN}})
    assert status == 200
    assert [item["id"] for item in answer["waiting"]] == [hide]
    # Answered again, or an item not there (let go, or never queued): left be.
    again = {
        note: {"status": 409, "body": {"refused": ["Not again."]}},
        "f" * 32: TAKEN,
    }
    assert push(front_door, QUEUE, {"answers": again})[0] == 200
    kept = {item["id"]: item for item in queued(tmp_path)}
    assert json.loads(kept[note]["answer"]) == TAKEN
    assert kept[note]["answered_at"] is not None
    assert kept[hide]["answer"] is None


def test_an_answer_is_let_go_an_hour_on(front_door, tmp_path):
    answered, waiting = enqueue(
        tmp_path,
        ["/api/note", "keeper", "en", {"note": "Hello!"}],
        ["/api/note", "keeper", "en", {"note": "And again."}],
    )
    push(front_door, QUEUE, {"answers": {answered: TAKEN}})
    conn = sqlite3.connect(tmp_path / "store.sqlite3")
    an_hour_ago = int(time.time() * 1000) - 60 * 60 * 1000
    with conn:
        conn.execute("UPDATE queue SET asked_at = 0")
        conn.execute(
            "UPDATE queue SET answered_at = ? WHERE id = ?", (an_hour_ago, answered)
        )
    conn.close()
    push(front_door, QUEUE, {"answers": {}})
    # Waiting, however long, is never let go.
    assert [item["id"] for item in queued(tmp_path)] == [waiting]


def test_a_device_may_have_only_so_many_items_waiting(front_door, tmp_path):
    most = door_constant("store.php", "MOST_UNANSWERED")
    phone, laptop = "a" * 64, "b" * 64
    note = ["/api/note", "keeper", "en", {"note": "Hello!"}, "POST"]
    waiting = enqueue(tmp_path, *[[*note, phone]] * most)
    assert len(waiting) == most
    said = enqueue(tmp_path, [*note, phone])
    assert isinstance(said, str)
    assert "too many waiting" in said
    # Another device is not held back by it, nor this one once hearth answers one.
    assert len(enqueue(tmp_path, [*note, laptop])) == 1
    push(front_door, QUEUE, {"answers": {waiting[0]: TAKEN}})
    assert len(enqueue(tmp_path, [*note, phone])) == 1


def test_once_answered_a_form_keeps_nothing_of_what_it_said(front_door, tmp_path):
    note, gift, read = enqueue(
        tmp_path,
        ["/api/note", FRIEND, "en", {"note": "My address is 12 Pond Lane."}],
        ["/api/gift", FRIEND, "en", {"offering": "4", "anonymous": "1"}],
        ["/api/friends", "keeper", "en", {"q": "moss"}, "GET", "d" * 64],
    )
    push(front_door, QUEUE, {"answers": {note: TAKEN, gift: TAKEN, read: TAKEN}})
    kept = {item["id"]: json.loads(item["fields"]) for item in queued(tmp_path)}
    # Each still kept a while (a friend's note and gift for the day they count),
    # but a gift keeps only which of the day's it was, and a read what it asked, by
    # which asking the same again is matched.
    assert kept == {note: {}, gift: {"offering": "4"}, read: {"q": "moss"}}
    stored = b"".join(path.read_bytes() for path in tmp_path.glob("store.sqlite3*"))
    assert b"12 Pond Lane" not in stored


@pytest.mark.parametrize(
    "sent",
    [
        {},
        {"answers": "taken"},
        {"answers": {"../store": TAKEN}},
        {"answers": {"a" * 32: "taken"}},
        {"answers": {"a" * 32: {"body": {"said": "no status"}}}},
        {"answers": {"a" * 32: {"status": 200, "said": "no body"}}},
        {"answers": {"a" * 32: {"status": "200", "body": {}}}},
        {"answers": {"a" * 32: {"status": 600, "body": {}}}},
        {"answers": {"a" * 32: {"status": 200, "body": {"said": "x" * 600_000}}}},
        {"answers": {}, "revoked": "everyone"},
        {"answers": {}, "revoked": ["someone"]},
        {"answers": {}, "revoked": {"friend": FRIEND}},
    ],
)
def test_answers_hearth_may_not_send_are_refused(front_door, tmp_path, sent):
    (item,) = enqueue(tmp_path, ["/api/note", "keeper", "en", {"note": "Hello!"}])
    sent = json.loads(json.dumps(sent).replace("a" * 32, item))
    assert push(front_door, QUEUE, sent)[0] == 400
    assert queued(tmp_path)[0]["answer"] is None


@pytest.mark.parametrize(
    ("item", "why"),
    [
        (["/api/friends", "keeper", "en", {}], "not a kind of item here"),
        (["/api/note", "someone", "en", {}], "no one here"),
        (["/api/note", FRIEND.upper(), "en", {}], "no one here"),
        (["/api/note", "keeper", "fr", {}], "not a language here"),
        (["/api/note", "keeper", "en", {str(n): "" for n in range(6)}], "too many"),
        (["/api/note", "keeper", "en", {"note": 1}], "fields are text"),
        (["/api/note", "keeper", "en", {"note": "x" * 17_000}], "too long"),
    ],
)
def test_only_what_hearth_can_be_given_is_queued(tmp_path, item, why):
    with running_front_door(tmp_path):
        said = enqueue(tmp_path, item)
    assert isinstance(said, str)
    assert why in said
    assert queued(tmp_path) == []


def test_what_is_let_go_is_written_over_in_the_database(front_door, tmp_path):
    done = at_front_door(
        tmp_path, r"echo $store->query('PRAGMA secure_delete')->fetchColumn();"
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout == "1"
