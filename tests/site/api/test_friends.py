"""The Friends page's data, the owner's alone (see api.friends): everyone with an
invite, with a search by name, the question whether to revoke an invite, and the
friends whose invites are revoked, but never a friend's note before it has passed
its check; and what its forms do."""

import sqlite3
from dataclasses import replace
from datetime import timedelta
from http import HTTPStatus

import pytest
from api_town import JUNIPER_IN_JAPANESE, NOW, fresh, refused
from front_door import pairing

from hearth.frontdoor.devices import PAIR, Devices
from hearth.mail.letters import Letters
from hearth.mail.people import MAX_USERNAME_CHARS, MIN_USERNAME_CHARS, People
from hearth.remembering.memory import Memory
from hearth.site.api.friends import friends, invite, new_link, revoke
from hearth.site.api.note import note
from hearth.site.api.shared.page import real_moment
from hearth.site.context import Viewer


def when(context, at):
    """A moment as the page shows it, in real time."""
    return {"time": real_moment(context.words, at)}


def names(section):
    return [item["name"] for item in section["items"]]


def unchecked_note(conn, text="Call me on 555-0100!"):
    """A note from Mossy not checked yet, and Mossy."""
    mossy = People(conn).add("Mossy", NOW)
    return Letters(conn).leave(mossy.id, NOW, text), mossy


# --- What the page shows ------------------------------------------------------------


def test_with_no_friends_yet_the_page_says_so(town):
    _, owner, _ = town
    shown = friends(owner)
    assert shown["token"] == owner.token
    assert shown["trouble"] == "Try again in a moment."
    listed = shown["friends"]
    assert (listed["heading"], listed["items"]) == ("Friends", [])
    assert listed["nothing"] == "No friends yet."
    assert listed["about"] == "Everyone with an invite to write to Juniper."
    assert listed["search"] == {"label": "Search by name", "button": "Search"}
    assert listed["showing"] is None
    assert (shown["revoked"], shown["confirm"]) == (None, None)
    assert "held" not in shown


def test_each_friend_is_listed_with_when_they_came_and_their_notes(town):
    conn, owner, _ = town
    people = People(conn)
    came = NOW - timedelta(days=3)
    mossy = people.add("Mossy", came)
    bea = people.add("Bea", came)
    letters = Letters(conn)
    for days, text in ((2, "Hello!"), (1, "Again!")):
        sent = letters.leave(mossy.id, NOW - timedelta(days=days), text)
        letters.screened(sent, True, NOW)
    # One the check discarded is not counted among their notes.
    letters.screened(letters.leave(mossy.id, NOW, "Buy pills!"), False, NOW)
    shown = friends(owner)
    listed = shown["friends"]
    assert names(listed) == ["Bea", "Mossy"]
    bea_shown, mossy_shown = listed["items"]
    assert bea_shown["about"] == ["joined ", when(owner, came), "; no notes yet"]
    assert mossy_shown["about"] == [
        "joined ",
        when(owner, came),
        "; 2 notes, the latest ",
        when(owner, NOW - timedelta(days=1)),
    ]
    assert mossy_shown["revoke"] == {
        "href": f"/friends?revoke={mossy.id}",
        "text": "Revoke invite",
    }
    assert bea_shown["revoke"]["href"] == f"/friends?revoke={bea.id}"
    # Their notes are not read yet, so the resident does not know either of them.
    assert [item["friendship"] for item in listed["items"]] == [None, None]


def test_each_friend_says_how_well_the_resident_knows_them(town):
    conn, owner, _ = town
    people = People(conn)
    mossy = people.add("Mossy", NOW - timedelta(days=20))
    bea = people.add("Bea", NOW - timedelta(days=20))
    letters = Letters(conn)
    for days in range(15):
        sent = letters.leave(mossy.id, NOW - timedelta(days=days), "Hello!")
        letters.screened(sent, True, NOW)
        letters.mark_read([sent], NOW)
    sent = letters.leave(bea.id, NOW, "Hi!")
    letters.screened(sent, True, NOW)
    letters.mark_read([sent], NOW)
    listed = friends(owner)["friends"]["items"]
    assert [(item["name"], item["friendship"]) for item in listed] == [
        ("Bea", "Juniper is getting to know Bea."),
        ("Mossy", "Mossy is Juniper's friend."),
    ]
    # A revoked friend is listed apart, with none.
    people.revoke(bea.id, NOW)
    [revoked] = friends(owner)["revoked"]["items"]
    assert "friendship" not in revoked


def test_a_search_shows_only_the_names_with_its_words_in_them(town):
    conn, owner, _ = town
    people = People(conn)
    people.add("Moss Y", NOW)
    people.add("Bea", NOW)
    listed = friends(owner, search="mossy")["friends"]
    assert names(listed) == ["Moss Y"]
    assert listed["showing"] == [
        'Names with "mossy" in them. ',
        {"link": {"href": "/friends", "text": "Show everyone"}},
    ]
    listed = friends(owner, search="nobody")["friends"]
    assert (listed["items"], listed["nothing"]) == ([], "No one's name has that in it.")
    # Words with no letters or digits search for nothing.
    listed = friends(owner, search=" %_ ")["friends"]
    assert names(listed) == ["Bea", "Moss Y"]
    assert listed["showing"] is None


def test_the_way_to_revoke_an_invite_keeps_the_search(town):
    conn, owner, _ = town
    mossy = People(conn).add("Moss Y", NOW)
    shown = friends(owner, search="moss y")
    [listed] = shown["friends"]["items"]
    assert listed["revoke"]["href"] == f"/friends?q=moss+y&revoke={mossy.id}"
    # Without a search, or with one that searches for nothing, there is none to keep.
    for search in ("", " %_ "):
        [listed] = friends(owner, search=search)["friends"]["items"]
        assert listed["revoke"]["href"] == f"/friends?revoke={mossy.id}"


def test_revoking_asks_once_more(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    assert friends(owner, revoking=mossy.id)["confirm"] == {
        "person": mossy.id,
        "heading": "Revoke Mossy's invite?",
        "text": (
            "This cannot be undone: Mossy will not be able to write to Juniper again. "
            "Everything they wrote, and Juniper's replies to them, is taken down, and "
            "Juniper forgets what it remembered of them. Their name stays theirs."
        ),
        "confirm": "Revoke the invite",
        "keep": "Keep it",
    }
    # Nothing is asked about no one.
    assert friends(owner, revoking="nobody")["confirm"] is None


def test_a_revoked_friend_is_listed_apart_and_cannot_be_revoked_again(town):
    conn, owner, _ = town
    people = People(conn)
    came, revoked_at = NOW - timedelta(days=3), NOW - timedelta(days=1)
    mossy = people.add("Mossy", came)
    people.add("Bea", NOW)
    people.revoke(mossy.id, revoked_at)
    shown = friends(owner, revoking=mossy.id)
    assert shown["confirm"] is None
    assert names(shown["friends"]) == ["Bea"]
    assert shown["revoked"] == {
        "heading": "Invites revoked",
        "items": [
            {
                "id": mossy.id,
                "name": "Mossy",
                "about": [
                    "joined ",
                    when(owner, came),
                    "; no notes yet; invite revoked ",
                    when(owner, revoked_at),
                ],
            }
        ],
    }


def test_the_owner_never_sees_a_friend_s_note_before_it_has_passed(town):
    conn, owner, _ = town
    unchecked_note(conn, "Not checked yet: 555-0100")
    bea = People(conn).add("Bea", NOW)
    letters = Letters(conn)
    letters.screened(letters.leave(bea.id, NOW, "Discarded: 555-0199"), False, NOW)
    fresh(conn)
    for shown in (friends(owner), note(owner)):
        assert "555-01" not in str(shown)


def test_the_page_comes_in_japanese_too(town):
    conn, owner, _ = town
    People(conn).add("Mossy", NOW)
    japanese = replace(owner, language="ja")
    listed = friends(japanese)["friends"]
    assert listed["heading"] == japanese.words.say("friends.title")
    assert listed["heading"] != owner.words.say("friends.title")
    assert names(listed) == ["Mossy"]


# --- What its forms do ----------------------------------------------------------------


def test_revoking_an_invite_is_for_good_and_says_so(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    assert revoke(owner, conn, {"person": mossy.id}) == {
        "said": "Mossy's invite is revoked."
    }
    assert People(fresh(conn)).get(mossy.id).revoked_at == NOW
    for nobody in ("nobody", ""):
        status, said = refused(revoke, owner, {"person": nobody})
        assert (status, said) == (
            HTTPStatus.NOT_FOUND,
            ["There is no one with that invite."],
        )


def test_a_revoke_that_fails_partway_changes_nothing_and_can_be_tried_again(
    town, monkeypatch
):
    conn, owner, _ = town
    sent, mossy = unchecked_note(conn)

    def hidden():
        row = (
            fresh(conn)
            .execute("SELECT hidden_at FROM letters WHERE id = ?", (sent.id,))
            .fetchone()
        )
        return row[0] is not None

    def fail(*_):
        raise sqlite3.OperationalError("database is locked")

    # The invite is revoked and the note hidden before this fails.
    monkeypatch.setattr(Memory, "forget_person", fail)
    with pytest.raises(sqlite3.OperationalError):
        revoke(owner, conn, {"person": mossy.id})
    assert People(fresh(conn)).get(mossy.id).revoked_at is None
    assert not hidden()
    monkeypatch.undo()
    assert revoke(owner, conn, {"person": mossy.id}) == {
        "said": "Mossy's invite is revoked."
    }
    assert People(fresh(conn)).get(mossy.id).revoked_at == NOW
    assert hidden()


# --- Invites, made at the front door ---------------------------------------------------


def test_an_invite_keeps_someone_new_and_says_who_for_the_front_door_s_link(town):
    conn, owner, _ = town
    said = invite(owner, conn, {"username": "  Moss  "})
    (moss,) = People(fresh(conn)).everyone()
    assert said == {
        "said": "Moss's invite is made. Their link, shown only now:",
        "person": moss.id,
        "name": "Moss",
    }
    assert moss.came_at == NOW


@pytest.mark.parametrize(
    ("username", "status", "why"),
    [
        ("M", HTTPStatus.BAD_REQUEST, "A username needs at least 2 characters."),
        ("M" * 21, HTTPStatus.BAD_REQUEST, "A username can be at most 20 characters."),
        ("Moss!", HTTPStatus.BAD_REQUEST, "A username is letters and digits"),
        ("admin", HTTPStatus.BAD_REQUEST, "That cannot be a username."),
        # The resident's name, and the owner's, in any language.
        ("juniper", HTTPStatus.BAD_REQUEST, "That cannot be a username."),
        (JUNIPER_IN_JAPANESE, HTTPStatus.BAD_REQUEST, "That cannot be a username."),
        ("MOSSY", HTTPStatus.CONFLICT, "That is someone else's username."),
    ],
)
def test_an_invite_refuses_a_username_that_cannot_be_and_keeps_no_one(
    town, username, status, why
):
    conn, owner, _ = town
    People(conn).add("Mossy", NOW)
    named = replace(
        owner,
        resident=replace(owner.resident, names={"ja": {"name": JUNIPER_IN_JAPANESE}}),
    )
    refusing, said = refused(invite, named, {"username": username})
    assert refusing == status
    assert said[0].startswith(why)
    assert [person.username for person in People(fresh(conn)).everyone()] == ["Mossy"]


def test_a_new_link_is_asked_for_a_friend_whose_invite_stands(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    assert new_link(owner, conn, {"person": mossy.id}) == {
        "said": (
            "A new link for Mossy, shown only now. The one before no longer works; "
            "devices it logged in stay so:"
        ),
        "person": mossy.id,
        "name": "Mossy",
    }
    # Logging out the devices the links before logged in, as the owner may ask: the
    # answer says so, for the front door to do it.
    assert new_link(owner, conn, {"person": mossy.id, "devices": "log_out"}) == {
        "said": (
            "A new link for Mossy, shown only now. The one before no longer works, "
            "and every device it logged in is logged out:"
        ),
        "person": mossy.id,
        "name": "Mossy",
        "devices": "logged_out",
    }
    People(conn).revoke(mossy.id, NOW)
    for person in (mossy.id, "nobody"):
        assert refused(new_link, owner, {"person": person})[0] == HTTPStatus.NOT_FOUND


def test_invites_are_offered_at_the_front_door_alone(town):
    _, owner, _ = town
    assert friends(owner)["invite"] is None
    offered = friends(replace(owner, viewer=Viewer(door=True)))["invite"]
    assert offered["button"] == "Make an invite"
    assert offered["newLink"] == "New link"
    # The username box takes what hearth takes.
    assert (offered["least"], offered["max"]) == (
        MIN_USERNAME_CHARS,
        MAX_USERNAME_CHARS,
    )


# --- Pairing the owner's devices, at the front door -------------------------------


def test_the_page_pairs_devices_and_signs_its_forms_at_the_front_door_alone(town):
    conn, owner, _ = town
    at_home = friends(owner)
    assert (at_home["signs"], at_home["device"]) == (False, None)
    devices = Devices(conn)
    devices.new_code("laptop", NOW)
    door = friends(replace(owner, viewer=Viewer(door=True)))
    assert door["signs"] is True
    assert door["device"]["button"] == "Pair this device"
    # A device is said to be paired once it is, by its id, which only it knows.
    assert door["device"]["paired"] == {}
    code = devices.new_code("phone", NOW)
    phone, _ = devices.signer(PAIR, pairing(code, at=NOW), NOW)
    paired = friends(replace(owner, viewer=Viewer(door=True)))["device"]["paired"]
    assert paired == {str(phone.id): "This device is paired as phone."}
    assert note(owner)["signs"] is False
    assert note(replace(owner, viewer=Viewer(door=True)))["signs"] is True
