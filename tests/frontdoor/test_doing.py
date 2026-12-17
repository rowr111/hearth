"""Doing what came in at the front door (see frontdoor.queue): each item as the
owner's page does it, checked first, once, and answered."""

import json
import logging
import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest
from fakes import NOW, RESIDENT, TOWN
from front_door import FRIEND, item, paired_device, pairing, signed
from gifting import BELL, CAKE

from hearth import storage
from hearth.frontdoor.devices import PAIR, Devices
from hearth.frontdoor.queue import MOST_ANSWER_BYTES, Answers, do_item
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, SOMEONE, People
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.site import web
from hearth.site.api.friends import friends
from hearth.site.api.note import note
from hearth.site.context import Viewer, load_page_context
from hearth.site.web import MAX_BODY_BYTES
from hearth.town.clock import ManualClock
from hearth.town.finds import Finds
from hearth.town.gifts import Offerings

BAD_REQUEST = {
    "status": 400,
    "body": {"refused": ["That request could not be read."]},
}


@pytest.fixture
def town(tmp_path):
    """A database, with the owner's device the tests' items are signed by paired in
    it (see front_door.item), a connection to it, and the owner's page context for
    it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    paired_device(conn)
    yield conn, load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    conn.close()


def answered(conn, given):
    """The answer kept for the item `given`."""
    return Answers(conn).answer(given["id"])


def letters(conn):
    """Every letter, newest first, as (who it is from, what it says), a friend's
    note not checked yet too."""
    rows = conn.execute("SELECT person, text FROM letters ORDER BY at DESC, id DESC")
    return [(row["person"], row["text"]) for row in rows]


def craft_asked(conn):
    """An ask to learn whittling, waiting for the owner's answer."""
    craft = Crafts(conn, TOWN).ask(
        ProposedCraft(
            "whittling",
            "workshop",
            "I want to shape driftwood and sticks.",
            "a smooth piece of",
        ),
        ["I found a smooth piece of driftwood."],
        NOW,
    )
    assert craft is not None
    return {"craft": str(craft.id), "answer": "yes"}


def letter_left(conn):
    return {"letter": str(Letters(conn).leave(KEEPER, NOW, "Good morning.").id)}


def friend_added(conn):
    return {"person": People(conn).add("Mossy", NOW).id}


def gift_offered(conn, giver=KEEPER):
    """The day's gifts offered to `giver`, the owner unless said, and the bell among
    them chosen to leave."""
    offered = [(CAKE, False), (BELL, False)]
    _, bell = Offerings(conn).offer(giver, NOW.date(), offered, NOW)
    return {"offering": str(bell.id)}


@pytest.mark.parametrize(
    ("kind", "fields", "said"),
    [
        ("/api/note", lambda conn: {"note": "Hello!"}, "Your note is in the mailbox."),
        (
            "/api/craft",
            craft_asked,
            "Your answer is given. Juniper will hear it in a moment.",
        ),
        ("/api/hide", letter_left, "Hidden."),
        ("/api/revoke", friend_added, "Mossy's invite is revoked."),
        (
            "/api/gift",
            gift_offered,
            "You left a brass bell in the willow's hollow for Juniper to find.",
        ),
    ],
)
def test_each_of_the_owner_s_actions_is_done_as_the_page_does_it(
    town, kind, fields, said
):
    conn, owner = town
    given = item(fields(conn), kind=kind)
    do_item(owner, conn, given)
    assert answered(conn, given) == {"status": 200, "body": {"said": said}}
    assert Answers(conn).to_send() == {given["id"]: answered(conn, given)}


def test_the_owner_at_the_door_leaves_notes_only_as_themselves(town):
    conn, owner = town
    mossy = People(conn).add("Mossy", NOW)
    do_item(owner, conn, item({"note": "From the door.", "from": mossy.id}))
    assert letters(conn) == [(KEEPER, "From the door.")]
    # Their note page at the door offers no one else to write as.
    door = replace(owner, viewer=Viewer.at_front_door(KEEPER), token="")
    assert note(door)["write"]["from"] is None
    assert note(owner)["write"]["from"] is not None


def test_a_friend_may_leave_a_note_only_as_themselves(town):
    conn, owner = town
    mossy = People(conn).add("Mossy", NOW)
    bea = People(conn).add("Bea", NOW)
    given = item({"note": "Hi Juniper!", "from": bea.id}, person=mossy.id)
    do_item(owner, conn, given)
    [sent] = Letters(conn).waiting_to_screen()
    # Said to them, with their note.
    assert answered(conn, given) == {
        "status": 200,
        "body": {
            "said": "Your note will be in the mailbox once it has been checked.",
            "letter": sent.id,
            "checked": "Your note has been checked and is in the mailbox.",
        },
    }
    assert letters(conn) == [(mossy.id, "Hi Juniper!")]
    # And nothing else.
    for kind, fields in (
        ("/api/revoke", {"person": bea.id}),
        ("/api/hide", {"letter": str(sent.id)}),
    ):
        given = item(fields, kind=kind, person=mossy.id)
        do_item(owner, conn, given)
        assert answered(conn, given) == BAD_REQUEST
    assert People(conn).get(bea.id).revoked_at is None
    assert letters(conn) == [(mossy.id, "Hi Juniper!")]


def test_a_friend_writes_back_only_in_their_own_conversation(town):
    conn, owner = town
    people, store = People(conn), Letters(conn)
    mossy, bea = people.add("Mossy", NOW), people.add("Bea", NOW)
    theirs = store.leave(mossy.id, NOW, "Hi Juniper!")
    beas = store.leave(bea.id, NOW, "Hello!")
    for conversation in (theirs.conversation, beas.conversation):
        fields = {"note": "Me again.", "conversation": str(conversation)}
        do_item(owner, conn, item(fields, person=mossy.id))
    first = {theirs.id, beas.id}
    again = [
        (letter.person, letter.conversation)
        for letter in Letters(conn).waiting_to_screen()
        if letter.id not in first
    ]
    assert again == [(mossy.id, theirs.conversation)]


def test_a_friend_leaves_a_gift_as_themselves(town):
    conn, owner = town
    mossy = People(conn).add("Mossy", NOW)
    bea = People(conn).add("Bea", NOW)
    fields = {**gift_offered(conn, mossy.id), "from": bea.id}
    given = item(fields, kind="/api/gift", person=mossy.id)
    do_item(owner, conn, given)
    said = "You left a brass bell in the willow's hollow for Juniper to find."
    assert answered(conn, given) == {"status": 200, "body": {"said": said}}
    [waiting] = Finds(conn, ()).waiting()
    assert waiting.given_by == mossy.id


def test_someone_the_front_door_does_not_name_may_only_leave_a_gift_anonymously(
    town,
):
    conn, owner = town
    mossy = People(conn).add("Mossy", NOW)
    chosen = gift_offered(conn, mossy.id)
    given = item({**chosen, "anonymous": "1"}, kind="/api/gift", person=SOMEONE)
    do_item(owner, conn, given)
    assert answered(conn, given)["status"] == 200
    [waiting] = Finds(conn, ()).waiting()
    assert waiting.given_by is None
    # Not a gift by name, nor a note.
    for kind, fields in (("/api/gift", chosen), ("/api/note", {"note": "Hi!"})):
        given = item(fields, kind=kind, person=SOMEONE)
        do_item(owner, conn, given)
        assert answered(conn, given) == BAD_REQUEST
    assert letters(conn) == []
    assert len(Finds(conn, ()).waiting()) == 1


def test_a_friend_who_has_left_the_day_s_notes_is_told_in_hours(town):
    conn, owner = town
    mossy = People(conn).add("Mossy", NOW)
    for number in range(3):
        do_item(owner, conn, item({"note": f"Note {number}."}, person=mossy.id))
    given = item({"note": "One more!"}, person=mossy.id, language="ja")
    do_item(owner, conn, given)
    ja = owner.assets.wording["ja"]
    when = ja.say("time.in_hours", count=24)
    assert answered(conn, given) == {
        "status": 429,
        "body": {
            "refused": [ja.say("errors.letter.daily_limit_yours", count=3, when=when)]
        },
    }


@pytest.mark.parametrize(
    "given",
    [
        item({"note": "Hi"}, kind="/api/friends"),
        item({"note": "Hi"}, kind=["/api/note"]),
        item({"note": "Hi"}, language="fr"),
        item({"note": "Hi"}, language=None),
        item({"note": "Hi"}, person=None),
        item("Hi"),
        item({"note": 1}),
        item({str(n): "" for n in range(6)}),
        item({"note": "x" * MAX_BODY_BYTES}),
    ],
)
def test_what_hearth_cannot_do_is_refused_and_not_done(town, given):
    conn, owner = town
    do_item(owner, conn, given)
    assert answered(conn, given) == BAD_REQUEST
    assert letters(conn) == []


@pytest.mark.parametrize(
    "given", ["Hi", {"id": "../store"}, {"id": 5}, {**item({"note": "Hi"}), "id": None}]
)
def test_an_item_with_no_id_to_answer_by_is_left_be(town, given, caplog):
    conn, owner = town
    do_item(owner, conn, given)
    assert Answers(conn).to_send() == {}
    assert letters(conn) == []
    assert "no id to answer it by" in caplog.text


def test_an_item_is_done_once_and_its_answer_sent_until_the_front_door_has_it(town):
    conn, owner = town
    given = item({"note": "Hello!"})
    do_item(owner, conn, given)
    do_item(owner, conn, given)
    assert letters(conn) == [(KEEPER, "Hello!")]
    answers = Answers(conn)
    assert list(answers.to_send()) == [given["id"]]
    answers.delivered([given["id"]], NOW)
    assert answers.to_send() == {}
    # Given again, it does not have it after all: the answer goes again.
    do_item(owner, conn, given)
    assert list(answers.to_send()) == [given["id"]]
    assert letters(conn) == [(KEEPER, "Hello!")]


def test_an_answer_the_front_door_has_is_forgotten_a_day_on(town):
    conn, owner = town
    first, second = item({"note": "One."}), item({"note": "Two."})
    do_item(owner, conn, first)
    do_item(owner, conn, second)
    answers = Answers(conn)
    answers.delivered([first["id"]], NOW)
    answers.delivered([], NOW + timedelta(days=1) - timedelta(seconds=1))
    assert answers.answer(first["id"]) is not None
    answers.delivered([], NOW + timedelta(days=1))
    assert answers.answer(first["id"]) is None
    # One not yet delivered is never forgotten.
    assert list(answers.to_send()) == [second["id"]]


def test_the_answer_is_in_the_asker_s_language_and_says_why_it_was_refused(town):
    conn, owner = town
    japanese = replace(owner, language="ja").words
    given = item({"note": "Hello!"}, language="ja")
    do_item(owner, conn, given)
    assert answered(conn, given) == {
        "status": 200,
        "body": {"said": japanese.say("note.sent")},
    }
    given = item({"letter": "99"}, kind="/api/hide", language="ja")
    do_item(owner, conn, given)
    assert answered(conn, given) == {
        "status": 409,
        "body": {"refused": [japanese.say("errors.letter_gone")]},
    }


def test_an_item_hearth_fails_at_is_answered_not_given_again(town, monkeypatch):
    conn, owner = town

    def broken(context, conn, fields):
        Letters(conn).leave(KEEPER, NOW, "Half done.")
        raise ValueError("a fault of hearth's own")

    monkeypatch.setitem(web.APP_ACTIONS, "/api/note", (broken, "save the note"))
    given = item({"note": "Hello!"})
    do_item(owner, conn, given)
    assert answered(conn, given) == {
        "status": 500,
        "body": {"refused": ["Internal Server Error."]},
    }
    # What it wrote before it failed is undone.
    assert letters(conn) == []


def test_when_the_database_cannot_be_written_the_item_is_done_later(town, monkeypatch):
    conn, owner = town

    def locked(context, conn, fields):
        raise sqlite3.OperationalError("database is locked")

    note = web.APP_ACTIONS["/api/note"]
    monkeypatch.setitem(web.APP_ACTIONS, "/api/note", (locked, "save the note"))
    given = item({"note": "Hello!"})
    with pytest.raises(sqlite3.OperationalError):
        do_item(owner, conn, given)
    assert answered(conn, given) is None
    monkeypatch.setitem(web.APP_ACTIONS, "/api/note", note)
    do_item(owner, conn, given)
    assert answered(conn, given)["status"] == 200
    assert letters(conn) == [(KEEPER, "Hello!")]


def test_what_an_item_wrote_goes_in_only_with_the_record_of_its_answer(
    town, monkeypatch
):
    conn, owner = town

    def full(*_):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(Answers, "keep", full)
    given = item({"note": "Hello!"})
    with pytest.raises(sqlite3.OperationalError):
        do_item(owner, conn, given)
    # Done again when it is given again, not twice.
    assert letters(conn) == []
    monkeypatch.undo()
    do_item(owner, conn, given)
    assert letters(conn) == [(KEEPER, "Hello!")]


def test_each_item_done_is_logged(town, caplog):
    conn, owner = town
    caplog.set_level(logging.INFO, logger="hearth.frontdoor.queue")
    do_item(owner, conn, item({"note": "Hello!"}))
    assert "From the front door, '/api/note' for the owner: 200." in caplog.text
    # What the front door names an item is logged as written, so no line it sends
    # can pass for another.
    caplog.clear()
    do_item(owner, conn, item({}, kind="/api/x\n[made up] line"))
    assert "'/api/x\\n[made up] line'" in caplog.text
    assert "\n[made up]" not in caplog.text


def test_an_answer_too_big_to_send_back_is_kept_as_a_refusal(town, monkeypatch):
    conn, owner = town

    def huge(context, conn, fields):
        return {"said": "x" * (MOST_ANSWER_BYTES + 1)}

    monkeypatch.setitem(web.APP_ACTIONS, "/api/note", (huge, "say a lot"))
    given = item({"note": "Hello!"})
    do_item(owner, conn, given)
    assert answered(conn, given) == {
        "status": 500,
        "body": {
            "refused": ["That is too much to send through the front door just now."]
        },
    }


def test_the_owner_s_page_asked_with_a_search_or_a_question_is_made_here(town):
    conn, owner = town
    People(conn).add("Mossy", NOW)
    People(conn).add("Bea", NOW)
    letter = Letters(conn).leave(KEEPER, NOW, "Good morning.")
    # Made as the owner's page at the front door makes it.
    door = replace(owner, viewer=Viewer.at_front_door(KEEPER))
    for given, made in (
        (
            item({"q": "moss"}, kind="/api/friends", method="GET"),
            friends(door, search="moss"),
        ),
        (
            item({"hide": str(letter.id)}, kind="/api/note", method="GET"),
            note(door, hiding=str(letter.id)),
        ),
    ):
        do_item(owner, conn, given)
        # As it is kept, as JSON.
        assert answered(conn, given) == {
            "status": 200,
            "body": json.loads(json.dumps(made)),
        }
    # Reading it did nothing.
    assert letters(conn) == [(KEEPER, "Good morning.")]


@pytest.mark.parametrize(
    "given",
    [
        item({"q": "x"}, kind="/api/friends", method="GET", person=FRIEND),
        item({}, kind="/api/details", method="GET"),
        item({"q": "x"}, kind="/api/friends", method="POST"),
        item({"note": "Hi"}, method="PUT"),
    ],
)
def test_only_the_owner_s_pages_may_be_asked_for_and_only_by_the_owner(town, given):
    conn, owner = town
    do_item(owner, conn, given)
    assert answered(conn, given) == BAD_REQUEST


def test_the_owner_invites_and_asks_new_links_at_the_front_door_alone(town):
    conn, owner = town
    given = item({"username": "Moss"}, kind="/api/invite")
    do_item(owner, conn, given)
    (moss,) = People(conn).everyone()
    body = {"person": moss.id, "name": "Moss"}
    assert answered(conn, given)["body"] == {
        "said": "Moss's invite is made. Their link, shown only now:",
        **body,
    }
    given = item({"person": moss.id}, kind="/api/link")
    do_item(owner, conn, given)
    assert answered(conn, given)["status"] == 200
    assert {key: answered(conn, given)["body"][key] for key in body} == body
    # A friend may do neither.
    for kind, fields in (
        ("/api/invite", {"username": "Bea"}),
        ("/api/link", {"person": moss.id}),
    ):
        given = item(fields, kind=kind, person=moss.id)
        do_item(owner, conn, given)
        assert answered(conn, given) == BAD_REQUEST
    assert [person.username for person in People(conn).everyone()] == ["Moss"]


@pytest.mark.parametrize(
    "fields",
    [{"note": "Not theirs."}, signed({"note": "Not theirs."}, "/api/note", device=2)],
)
def test_the_owner_s_form_not_signed_by_a_device_of_theirs_is_refused(town, fields):
    conn, owner = town
    given = item(fields, signed_at=None)
    do_item(owner, conn, given)
    assert answered(conn, given) == {
        "status": 403,
        "body": {"refused": [owner.words.say("errors.device.unpaired")]},
    }
    assert letters(conn) == []


def test_a_device_is_paired_at_the_front_door_and_said_so(town):
    conn, owner = town
    code = Devices(conn).new_code("phone", NOW)
    given = item(pairing(code), kind=PAIR, signed_at=None)
    do_item(owner, conn, given)
    assert answered(conn, given) == {
        "status": 200,
        "body": {"said": "This device is paired as phone.", "device": "2"},
    }
    # Only by the owner, and only with a code waiting.
    given = item(pairing(code), kind=PAIR, signed_at=None)
    do_item(owner, conn, given)
    assert answered(conn, given)["status"] == 403
    given = item({}, kind=PAIR, person=FRIEND)
    do_item(owner, conn, given)
    assert answered(conn, given) == BAD_REQUEST
