"""The Friends page's data, the owner's alone (see api.friends): the notes held for
the owner, everyone with an invite, with a search by name, the question whether to
revoke an invite, and the friends whose invites are revoked; and what its forms
do."""

import sqlite3
from dataclasses import replace
from datetime import timedelta
from http import HTTPStatus

import pytest
from api_town import NOW

from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.remembering.memory import Memory
from hearth.site.api.friends import decide, friends, revoke
from hearth.site.api.note import note
from hearth.site.api.shared import Refused, real_moment
from hearth.translations import Translations


def when(context, at):
    """A moment as the page shows it, in real time."""
    return {"time": real_moment(context.words, at)}


def names(section):
    return [item["name"] for item in section["items"]]


def held_note(conn, text="Call me on 555-0100!", checked=True):
    """A note from Mossy held for the owner (or not checked yet), and Mossy."""
    mossy = People(conn).add("Mossy", NOW)
    letters = Letters(conn)
    sent = letters.leave(mossy.id, NOW, text)
    if checked:
        letters.screened(sent, False, NOW, "shares a phone number")
    return sent, mossy


def fresh(conn):
    """The test's connection, seeing what an action wrote through its own."""
    conn.commit()
    return conn


def refused(act, context, fields):
    """Why `act` refused what `fields` asked, and with what status."""
    with pytest.raises(Refused) as caught:
        act(context, fields)
    return caught.value.status, caught.value.said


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
    assert (shown["held"], shown["revoked"], shown["confirm"]) == (None, None, None)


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
    shown = friends(owner)
    assert shown["held"] is None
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
    letters = Letters(conn)
    sent = letters.leave(mossy.id, NOW, "Call me on 555-0100!")
    letters.screened(sent, False, NOW, "shares a phone number")
    shown = friends(owner, search="moss y")
    [listed] = shown["friends"]["items"]
    assert listed["revoke"]["href"] == f"/friends?q=moss+y&revoke={mossy.id}"
    [held] = shown["held"]["items"]
    assert held["revoke"]["href"] == f"/friends?q=moss+y&revoke={mossy.id}"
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


def test_a_held_note_is_shown_to_the_owner_with_why_and_a_way_to_revoke(town):
    conn, owner, _ = town
    sent, mossy = held_note(conn)
    held = friends(owner)["held"]
    assert held["heading"] == "Held for you"
    assert held["about"].startswith(
        "These notes from friends have not gone to Juniper."
    )
    assert (held["letThrough"], held["throwAway"]) == (
        "Let it through",
        "Throw it away",
    )
    assert held["items"] == [
        {
            "letter": sent.id,
            "name": "Mossy",
            "status": [when(owner, NOW), "; held: shares a phone number"],
            "said": {"text": "Call me on 555-0100!"},
            "revoke": {
                "href": f"/friends?revoke={mossy.id}",
                "text": "Revoke Mossy's invite",
            },
        }
    ]
    # Once their invite is revoked, there is nothing more to revoke.
    People(conn).revoke(mossy.id, NOW)
    assert friends(owner)["held"]["items"][0]["revoke"] is None


def test_a_note_not_checked_yet_waits_for_the_owner_too(town):
    conn, owner, _ = town
    held_note(conn, "Hello!", checked=False)
    [item] = friends(owner)["held"]["items"]
    assert item["status"] == [when(owner, NOW), "; not checked yet"]


def test_the_page_comes_in_japanese_too(town):
    conn, owner, _ = town
    People(conn).add("Mossy", NOW)
    japanese = replace(owner, language="ja")
    listed = friends(japanese)["friends"]
    assert listed["heading"] == japanese.words.say("friends.title")
    assert listed["heading"] != owner.words.say("friends.title")
    assert names(listed) == ["Mossy"]


def test_a_held_note_shows_as_written_and_on_a_japanese_page_marked_english(town):
    conn, owner, _ = town
    held_note(conn)
    # Even when the same words were translated before, for a note let through: the
    # owner decides on what was written.
    denwa = "".join(map(chr, (0x96FB, 0x8A71)))
    Translations(conn).keep({"Call me on 555-0100!": {"ja": denwa}}, NOW)
    japanese = replace(owner, language="ja")
    [item] = friends(japanese)["held"]["items"]
    assert item["said"] == {"text": "Call me on 555-0100!", "lang": "en"}
    [item] = friends(owner)["held"]["items"]
    assert item["said"] == {"text": "Call me on 555-0100!"}


# --- What its forms do ----------------------------------------------------------------


def test_revoking_an_invite_is_for_good_and_says_so(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    assert revoke(owner, {"person": mossy.id}) == {"said": "Mossy's invite is revoked."}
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
    sent, mossy = held_note(conn)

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
        revoke(owner, {"person": mossy.id})
    assert People(fresh(conn)).get(mossy.id).revoked_at is None
    assert not hidden()
    monkeypatch.undo()
    assert revoke(owner, {"person": mossy.id}) == {"said": "Mossy's invite is revoked."}
    assert People(fresh(conn)).get(mossy.id).revoked_at == NOW
    assert hidden()


@pytest.mark.parametrize(
    ("decision", "screening", "said"),
    [
        (
            "let_through",
            "let through",
            "The note is let through: Juniper will find it in the mailbox.",
        ),
        ("throw_away", "thrown away", "The note is thrown away."),
    ],
)
def test_the_owner_lets_a_held_note_through_or_throws_it_away(
    town, decision, screening, said
):
    conn, owner, _ = town
    sent, _ = held_note(conn)
    fields = {"letter": str(sent.id), "decision": decision}
    assert decide(owner, fields) == {"said": said}
    assert Letters(fresh(conn)).get(sent.id).screening == screening
    assert friends(owner)["held"] is None
    # Once decided, it cannot be decided again.
    assert refused(decide, owner, fields) == (
        HTTPStatus.CONFLICT,
        ["That note is no longer waiting for you."],
    )


def test_a_decision_not_on_offer_is_refused(town):
    conn, owner, _ = town
    sent, _ = held_note(conn)
    for decision in ("forget", "", "LET_THROUGH"):
        status, _ = refused(
            decide, owner, {"letter": str(sent.id), "decision": decision}
        )
        assert status == HTTPStatus.BAD_REQUEST
    status, _ = refused(decide, owner, {"letter": "x", "decision": "throw_away"})
    assert status == HTTPStatus.CONFLICT
    assert Letters(fresh(conn)).get(sent.id).screening == "held"


def test_a_note_thrown_away_is_shown_nowhere(town):
    conn, owner, _ = town
    sent, _ = held_note(conn)
    decide(owner, {"letter": str(sent.id), "decision": "throw_away"})
    fresh(conn)
    assert "555-0100" not in str(friends(owner))
    assert "555-0100" not in str(note(owner))
