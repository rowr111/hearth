"""The Letters page's data, for anyone watching (see api.letters): every letter
everyone may see, newest first, each with who wrote it, or whom the resident wrote
back to, when, in real time, and what it answered on the noticeboard."""

from datetime import timedelta

from api_town import NOW, in_japanese, translate

from hearth.mail.board import Board
from hearth.mail.letters import Letters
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
    held = store.leave(mossy.id, NOW - timedelta(hours=2), "Call me on 555-0100.")
    store.screened(held, False, NOW, "shares a phone number")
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
