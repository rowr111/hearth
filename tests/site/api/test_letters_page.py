"""The Letters page's data, for anyone watching (see api.letters): every letter
everyone may see, newest first, each with who wrote it, or whom the resident wrote
back to, when, in real time, and what it answered on the noticeboard. And for a
friend at the front door: the form to write, their own notes not yet shown to
everyone, and when they can write again."""

from dataclasses import replace
from datetime import timedelta

from api_town import NOW, at_the_door, in_japanese, strings, translate

from hearth.mail.board import Board
from hearth.mail.letters import MAX_LETTER_CHARS, Letters
from hearth.mail.people import KEEPER, People
from hearth.site.api.letters import letters
from hearth.site.api.shared import real_moment


def statuses(shown):
    """Each letter's text and what is said of it, newest first."""
    return [(item["said"]["text"], item["status"]) for item in shown["items"]]


def test_the_letters_show_only_what_everyone_may_see(town):
    conn, _, visitor = town
    store = Letters(conn)
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    mine = store.leave(KEEPER, NOW - timedelta(hours=4), "Hello from the Keeper.")
    theirs = store.leave(mossy.id, NOW - timedelta(hours=3), "Hello from Mossy.")
    store.screened(theirs, True, NOW)
    discarded = store.leave(mossy.id, NOW - timedelta(hours=2), "Call me on 555-0100.")
    store.screened(discarded, False, NOW)
    store.leave(mossy.id, NOW - timedelta(hours=1), "Not checked yet.")
    store.mark_read([mine, theirs], NOW)
    store.reply([theirs], NOW, "Hello, Mossy.")
    shown = letters(visitor)
    assert shown["heading"] == "Letters to and from Juniper"
    assert shown["about"] == (
        "Everyone who visits can read these. Writing to Juniper needs an invite."
    )
    assert statuses(shown) == [
        ("Hello, Mossy.", "Juniper wrote back to Mossy"),
        ("Hello from Mossy.", "from Mossy"),
        ("Hello from the Keeper.", "from the Keeper"),
    ]
    reply, _, _ = shown["items"]
    assert reply["reply"] is True
    # Nothing on it is for sending anything.
    assert "token" not in shown


def test_each_letter_says_when_in_real_time_and_what_it_answered(town):
    conn, _, visitor = town
    pin = Board(conn).pin(NOW, "wish", "I wish for a pond.")
    Letters(conn).leave(KEEPER, NOW - timedelta(hours=1), "Let us dig one.", pin.id)
    [item] = letters(visitor)["items"]
    assert item["at"] == real_moment(visitor.words, NOW - timedelta(hours=1))
    assert item["answering"] == "Answering: I wish for a pond."


def test_with_no_letters_yet_it_says_so(town):
    _, _, visitor = town
    shown = letters(visitor)
    assert (shown["items"], shown["nothing"]) == ([], "No notes yet.")


def test_the_letters_in_japanese_are_translated_or_marked_english(town):
    conn, _, visitor = town
    store = Letters(conn)
    first = store.leave(KEEPER, NOW, "How is the moss?")
    store.mark_read([first], NOW)
    store.reply([first], NOW, "Dear Keeper, the moss is soft.")
    translate(conn, "Dear Keeper, the moss is soft.", ja="koke wa yawarakai")
    reply, sent = letters(in_japanese(visitor))["items"]
    assert reply["said"] == {"text": "koke wa yawarakai"}
    assert sent["said"] == {"text": "How is the moss?", "lang": "en"}


# --- For a friend at the front door --------------------------------------------------


def test_a_friend_s_letters_have_their_form_and_their_own_notes_waiting(town):
    conn, _, visitor = town
    store = Letters(conn)
    people = People(conn)
    mossy = people.add("Mossy", NOW - timedelta(days=1))
    bea = people.add("Bea", NOW - timedelta(days=1))
    # Over a day ago, so it no longer counts, and they may write once more.
    passed = store.leave(mossy.id, NOW - timedelta(hours=25), "Hello from Mossy.")
    store.screened(passed, True, NOW)
    discarded = store.leave(mossy.id, NOW - timedelta(hours=3), "Call me on 555-0100.")
    store.screened(discarded, False, NOW)
    store.leave(mossy.id, NOW - timedelta(hours=2), "Not checked yet.")
    store.leave(bea.id, NOW - timedelta(hours=1), "Bea's, not checked yet.")
    beas = store.leave(bea.id, NOW - timedelta(hours=1), "Bea's, discarded.")
    store.screened(beas, False, NOW)
    shown = letters(at_the_door(visitor, mossy))
    assert shown["about"] == (
        "Everyone who visits can read these, once they have been checked."
    )
    # Their own notes not shown to everyone are, to them, waiting to be checked, or
    # not passed on, its text gone; no one else's are listed.
    assert statuses(shown) == [
        ("Not checked yet.", "from Mossy, waiting to be checked"),
        ("Not passed on: it was rejected by the filter.", "from Mossy"),
        ("Hello from Mossy.", "from Mossy"),
    ]
    # Which are waiting, or discarded, for their page to say how one sent went.
    assert [item["waiting"] for item in shown["items"]] == [True, False, False]
    assert [item["discarded"] for item in shown["items"]] == [False, True, False]
    assert "555-0100" not in strings(shown)
    assert (shown["token"], shown["trouble"]) == ("", "Try again in a moment.")
    assert shown["write"] == {
        "heading": "A note for Juniper",
        "status": (
            "Juniper will find your note in the mailbox by the round door once it has "
            "been checked. Everyone who visits can read it, and Juniper's reply. "
            "Notes can't include links."
        ),
        "from": None,
        "about": None,
        "label": "Your note",
        "send": "Leave it in the mailbox",
        "max": MAX_LETTER_CHARS,
        "again": None,
    }
    # Everyone else sees none of their notes not yet shown.
    assert statuses(letters(visitor)) == [("Hello from Mossy.", "from Mossy")]


def test_a_friend_s_letters_say_how_well_the_resident_knows_them(town):
    conn, _, visitor = town
    store = Letters(conn)
    mossy = People(conn).add("Mossy", NOW - timedelta(days=10))
    theirs = at_the_door(visitor, mossy)
    # Not before the resident has read a note of theirs.
    note = store.leave(mossy.id, NOW - timedelta(days=6), "Hello from Mossy.")
    store.screened(note, True, NOW - timedelta(days=6))
    assert letters(theirs)["friendship"] is None
    store.mark_read([note], NOW - timedelta(days=6))
    assert letters(theirs)["friendship"] == "Juniper is getting to know you."
    # Five days in touch, each counted once.
    for days in (5, 4, 3, 2):
        sent = store.leave(mossy.id, NOW - timedelta(days=days), "Hello again.")
        store.screened(sent, True, NOW)
        store.mark_read([sent], NOW)
    assert letters(theirs)["friendship"] == "Juniper knows you."
    ja = visitor.wording["ja"]
    japanese = in_japanese(theirs)
    assert letters(japanese)["friendship"] == ja.say(
        "friendship.yours.knows", name=japanese.names.name
    )
    # Everyone else's page says nothing of it.
    assert "friendship" not in letters(visitor)


def test_a_friend_may_answer_what_is_on_the_noticeboard(town):
    conn, _, visitor = town
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    pin = Board(conn).pin(NOW, "wish", "I wish for a pond.")
    about = letters(at_the_door(visitor, mossy))["write"]["about"]
    assert [choice["value"] for choice in about["choices"]] == ["", str(pin.id)]


def test_a_friend_who_has_left_the_day_s_notes_is_told_when_they_can_write_again(
    town,
):
    conn, _, visitor = town
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    for hours in (3, 2, 1):
        Letters(conn).leave(mossy.id, NOW - timedelta(hours=hours), "Hello again.")
    # A day after the first of the three, in 21 hours.
    write = letters(at_the_door(visitor, mossy))["write"]
    assert write["again"] == (
        "You have written as many notes as a friend can for now. You can write "
        "again in about 21 hours."
    )
    ja = visitor.wording["ja"]
    japanese = letters(in_japanese(at_the_door(visitor, mossy)))["write"]["again"]
    assert japanese == ja.say("letters.again", when=ja.say("time.in_hours", count=21))


def test_only_a_friend_whose_invite_stands_has_a_form(town):
    conn, _, visitor = town
    people = People(conn)
    mossy = people.add("Mossy", NOW - timedelta(days=1))
    Letters(conn).leave(mossy.id, NOW - timedelta(hours=1), "Not checked yet.")
    people.revoke(mossy.id, NOW)
    stranger = replace(visitor, friend="0b9f6a52-3c1e-4d7a-9f00-5e2b8c1d4a77")
    for shown in (letters(at_the_door(visitor, mossy)), letters(stranger)):
        assert "write" not in shown
        assert "token" not in shown
        assert shown["items"] == []
