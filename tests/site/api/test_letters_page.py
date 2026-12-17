"""The Letters page's data, for anyone watching (see api.letters): every
conversation between the resident and someone, latest first, each of the letters
everyone may see, with who wrote each, when, in real time, and what it began by
answering on the noticeboard. And for a friend at the front door: their own
conversations first, with their own notes not yet shown to everyone and the form to
write back, then everyone else's; the form to write, and when they can write
again."""

from dataclasses import replace
from datetime import datetime, timedelta

from api_town import NOW, at_the_door, in_japanese, strings, translate

from hearth.mail.board import Board
from hearth.mail.letters import MAX_LETTER_CHARS, Letters
from hearth.mail.people import KEEPER, People
from hearth.site.api.letters import letters
from hearth.site.api.shared.mail import write_back
from hearth.site.api.shared.page import real_moment
from hearth.site.context import Viewer


def written_by(listed):
    """Each conversation's letters, latest conversation first, as each letter's
    text and who is said to have written it, oldest first."""
    return [
        [(item["said"]["text"], item["who"]) for item in conversation["items"]]
        for conversation in listed["items"]
    ]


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
    # Each by name, at its front, and nothing said of any.
    assert written_by(shown) == [
        [("Hello from Mossy.", "Mossy"), ("Hello, Mossy.", "Juniper")],
        [("Hello from the Keeper.", "the Keeper")],
    ]
    items = [item for conversation in shown["items"] for item in conversation["items"]]
    assert {item["status"] for item in items} == {None}
    [_, reply] = shown["items"][0]["items"]
    assert reply["reply"] is True
    # Nothing on it is for sending anything, and nothing is anyone's own.
    assert "token" not in shown
    assert shown["yours"] is None
    assert [conversation["write"] for conversation in shown["items"]] == [None, None]


def test_each_letter_says_when_in_real_time_and_what_it_began_by_answering(town):
    conn, _, visitor = town
    pin = Board(conn).pin(NOW, "wish", "I wish for a pond.")
    Letters(conn).leave(KEEPER, NOW - timedelta(hours=1), "Let us dig one.", pin.id)
    [conversation] = letters(visitor)["items"]
    [item] = conversation["items"]
    assert item["at"] == real_moment(visitor.words, NOW - timedelta(hours=1))
    assert "I wish for a pond." in conversation["answering"]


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
    [conversation] = letters(in_japanese(visitor))["items"]
    sent, reply = conversation["items"]
    assert reply["said"] == {"text": "koke wa yawarakai"}
    assert sent["said"] == {"text": "How is the moss?", "lang": "en"}


# --- For a friend at the front door --------------------------------------------------


def test_a_friend_s_letters_have_their_form_and_their_own_notes_waiting(town):
    conn, _, visitor = town
    words, store = visitor.words, Letters(conn)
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
    you = words.say("conversations.you")
    yours = shown["yours"]
    assert written_by(yours) == [
        [("Not checked yet.", you)],
        [(words.say("note.discarded"), you)],
        [("Hello from Mossy.", you)],
    ]
    # Which are waiting, or discarded, for their page to say how one sent went.
    items = [item for conversation in yours["items"] for item in conversation["items"]]
    assert [item["waiting"] for item in items] == [True, False, False]
    assert [item["discarded"] for item in items] == [False, True, False]
    assert [item["status"] for item in items] == [words.say("note.waiting"), None, None]
    assert "555-0100" not in strings(shown)
    # Each of theirs can be written back in; no one else's are below.
    assert [conversation["write"] for conversation in yours["items"]] == [
        write_back(words)
    ] * 3
    assert shown["items"] == []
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
    assert written_by(letters(visitor)) == [[("Hello from Mossy.", "Mossy")]]


def test_a_friend_s_own_conversations_come_first_and_everyone_else_s_after(town):
    conn, _, visitor = town
    store = Letters(conn)
    people = People(conn)
    mossy = people.add("Mossy", NOW - timedelta(days=1))
    bea = people.add("Bea", NOW - timedelta(days=1))
    mossys = store.leave(mossy.id, NOW - timedelta(hours=3), "Hello from Mossy.")
    store.screened(mossys, True, NOW)
    beas = store.leave(bea.id, NOW - timedelta(hours=2), "Hello from Bea.")
    store.screened(beas, True, NOW)
    keepers = store.leave(KEEPER, NOW - timedelta(hours=1), "Hello from the Keeper.")
    shown = letters(at_the_door(visitor, mossy))
    [own] = shown["yours"]["items"]
    assert own["id"] == mossys.conversation
    assert [conversation["id"] for conversation in shown["items"]] == [
        keepers.conversation,
        beas.conversation,
    ]
    # Only their own can be written back in.
    assert own["write"] is not None
    assert [conversation["write"] for conversation in shown["items"]] == [None, None]


def test_a_long_conversation_folds_its_earlier_letters_and_says_where_it_stands(town):
    conn, _, visitor = town
    words, store = visitor.words, Letters(conn)
    first = store.leave(KEEPER, NOW - timedelta(hours=6), "One.")
    for hours, text in ((5, "Two."), (4, "Three."), (3, "Four."), (2, "Five.")):
        store.leave(KEEPER, NOW - timedelta(hours=hours), text, None, first.id)
    [conversation] = letters(visitor)["items"]
    assert [item["said"]["text"] for item in conversation["items"]] == [
        "Two.",
        "Three.",
        "Four.",
        "Five.",
    ]
    earlier = conversation["earlier"]
    assert earlier["summary"] == words.say("conversations.earlier", count=1)
    assert [item["said"]["text"] for item in earlier["items"]] == ["One."]
    # Not read yet, then read, then let rest; and nothing once Juniper writes back.
    mailbox = words.say("conversations.in_the_mailbox", name="Juniper")
    assert conversation["stands"] == mailbox
    unread = Letters(conn).unread()
    store.mark_read(unread, NOW)
    read = words.say(
        "conversations.read", name="Juniper", when=real_moment(words, NOW)["shown"]
    )
    assert letters(visitor)["items"][0]["stands"] == read
    store.rest(unread, NOW)
    resting = words.say("conversations.resting", name="Juniper")
    assert letters(visitor)["items"][0]["stands"] == resting
    store.leave(KEEPER, NOW, "Six.", None, first.id)
    [unread] = Letters(conn).unread()
    store.mark_read([unread], NOW)
    store.reply([unread], NOW, "Seven, from Juniper.")
    [conversation] = letters(visitor)["items"]
    assert conversation["stands"] is None
    assert conversation["earlier"]["summary"] == words.say(
        "conversations.earlier", count=3
    )


def test_the_conversations_before_the_latest_go_by_year_and_month(town):
    conn, _, visitor = town
    words, store = visitor.words, Letters(conn)
    for hours in range(1, 11):
        store.leave(KEEPER, NOW - timedelta(hours=hours), "Lately.")
    for month, day in ((10, 20), (10, 10), (9, 15)):
        store.leave(KEEPER, datetime(2026, month, day, 12).astimezone(), "This year.")
    december = store.leave(KEEPER, datetime(2025, 12, 15, 12).astimezone(), "Before.")
    shown = letters(visitor)
    assert len(shown["items"]) == 10

    def count(conversations):
        return words.say("conversations.count", count=conversations)

    # Newest first, by the month of each one's latest letter, with how many in each
    # year and month; the newest year open, and no month.
    earlier = shown["earlier"]
    assert [(y["year"], y["count"], y["open"]) for y in earlier["years"]] == [
        ("2026", count(3), True),
        ("2025", count(1), False),
    ]
    assert [
        [(m["month"], m["name"], m["count"], m["items"]) for m in year["months"]]
        for year in earlier["years"]
    ] == [
        [
            ("2026-10", "October", count(2), None),
            ("2026-09", "September", count(1), None),
        ],
        [("2025-12", "December", count(1), None)],
    ]
    # The month the address names opens, its year too.
    opened = letters(visitor, month="2025-12")["earlier"]
    assert [year["open"] for year in opened["years"]] == [True, True]
    [last_year] = opened["years"][1]["months"]
    assert [c["id"] for c in last_year["items"]] == [december.conversation]
    # Nothing opens for a month with none before the latest, or no month at all.
    for month in ("2026-11", "2026-13", "december"):
        assert letters(visitor, month=month)["earlier"] == earlier


def test_a_friend_s_own_earlier_conversations_can_be_written_back_in(town):
    conn, _, visitor = town
    store = Letters(conn)
    mossy = People(conn).add("Mossy", NOW - timedelta(days=90))
    oldest = store.leave(mossy.id, datetime(2026, 9, 15, 12).astimezone(), "Long ago.")
    for hours in range(1, 11):
        store.leave(mossy.id, NOW - timedelta(hours=hours), "Lately.")
    shown = letters(at_the_door(visitor, mossy), month="2026-09")
    # Their own, not checked yet, as their latest are, with the same form.
    [year] = shown["yours"]["earlier"]["years"]
    [[conversation]] = [month["items"] for month in year["months"]]
    assert conversation["id"] == oldest.conversation
    assert conversation["write"] == shown["yours"]["items"][0]["write"]
    # No one else has any.
    assert shown["earlier"] is None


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
    ja = visitor.assets.wording["ja"]
    japanese = in_japanese(theirs)
    assert letters(japanese)["friendship"] == ja.say(
        "friendship.yours.knows", name=japanese.names.name
    )
    # Everyone else's page says nothing of it.
    assert "friendship" not in letters(visitor)


def test_a_friend_may_answer_what_is_on_the_noticeboard_once(town):
    conn, _, visitor = town
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    pin = Board(conn).pin(NOW, "wish", "I wish for a pond.")
    about = letters(at_the_door(visitor, mossy))["write"]["about"]
    assert [choice["value"] for choice in about["choices"]] == ["", str(pin.id)]
    assert [choice["able"] for choice in about["choices"]] == [True, True]
    # Once they have, they carry on in the conversation it began instead.
    Letters(conn).leave(mossy.id, NOW, "Let us dig one.", pin.id)
    about = letters(at_the_door(visitor, mossy))["write"]["about"]
    assert [choice["able"] for choice in about["choices"]] == [True, False]


def test_a_friend_who_has_left_the_day_s_notes_is_told_when_they_can_write_again(
    town,
):
    conn, _, visitor = town
    mossy = People(conn).add("Mossy", NOW - timedelta(days=1))
    for hours in (3, 2, 1):
        Letters(conn).leave(mossy.id, NOW - timedelta(hours=hours), "Hello again.")
    # A day after the first of the three, in 21 hours.
    shown = letters(at_the_door(visitor, mossy))
    assert shown["write"]["again"] == (
        "You have written as many notes as a friend can for now. You can write "
        "again in about 21 hours."
    )
    # And in place of writing back in their conversations.
    in_hours = visitor.words.say("time.in_hours", count=21)
    again = visitor.words.say("conversations.again", when=in_hours)
    assert {
        conversation["write"]["again"] for conversation in shown["yours"]["items"]
    } == {again}
    ja = visitor.assets.wording["ja"]
    japanese = letters(in_japanese(at_the_door(visitor, mossy)))["write"]["again"]
    assert japanese == ja.say("letters.again", when=ja.say("time.in_hours", count=21))


def test_only_a_friend_whose_invite_stands_has_a_form(town):
    conn, _, visitor = town
    people = People(conn)
    mossy = people.add("Mossy", NOW - timedelta(days=1))
    Letters(conn).leave(mossy.id, NOW - timedelta(hours=1), "Not checked yet.")
    people.revoke(mossy.id, NOW)
    unknown = Viewer.at_front_door("0b9f6a52-3c1e-4d7a-9f00-5e2b8c1d4a77")
    stranger = replace(visitor, viewer=unknown)
    for shown in (letters(at_the_door(visitor, mossy)), letters(stranger)):
        assert "write" not in shown
        assert "token" not in shown
        assert (shown["yours"], shown["items"]) == (None, [])
