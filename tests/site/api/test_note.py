"""The note page's data, the owner's alone (see api.note): the ask to learn a craft,
the form to leave a note, the letters between Juniper and everyone, and the
question whether to take one down; and what its forms do."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import pytest
from api_town import (
    NOW,
    RESIDENT,
    TOWN,
    at_the_door,
    fresh,
    in_japanese,
    refused,
    translate,
)

from hearth import storage
from hearth.config import FriendLimits
from hearth.mail.board import Board
from hearth.mail.letters import MAX_LETTER_CHARS, Letters
from hearth.mail.people import KEEPER, People
from hearth.remembering.memory import Memory
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.site.api.note import answer_craft, hide, leave_note, note
from hearth.site.api.shared.mail import write_back
from hearth.site.api.shared.page import real_moment
from hearth.site.context import Viewer, load_page_context
from hearth.site.when import real_when
from hearth.town.clock import ManualClock, TownClock

# What Juniper calls you, in katakana, as the identity file can say in Japanese.
KEEPER_IN_JAPANESE = "".join(map(chr, (0x30AD, 0x30FC, 0x30D1, 0x30FC)))


def written_by(listed):
    """Each conversation's letters, latest conversation first, as each letter's
    text and who is said to have written it, oldest first."""
    return [
        [(item["said"]["text"], item["who"]) for item in conversation["items"]]
        for conversation in listed["items"]
    ]


def ask(conn):
    """An ask to learn whittling, waiting for an answer."""
    craft = Crafts(conn, TOWN).ask(
        ProposedCraft(
            "whittling",
            "workshop",
            "I want to shape <driftwood> & sticks.",
            "a smooth piece of",
        ),
        ["I found a smooth piece of driftwood."],
        NOW,
    )
    assert craft is not None
    return craft


def answered_note(conn, text="Herons are tall."):
    """A note from Mossy that Juniper has read, remembered and answered; the note,
    the reply and Mossy."""
    mossy = People(conn).add("Mossy", NOW)
    letters = Letters(conn)
    sent = letters.leave(mossy.id, NOW, text)
    letters.screened(sent, True, NOW)
    letters.mark_read([sent], NOW)
    Memory(conn).note(
        NOW, "noticed", f'read a note: "{text}"', "home", 0.6, letter=sent.id
    )
    reply = letters.reply([sent], NOW, "Herons are lovely.")
    return sent, reply, mossy


# --- What the page shows ------------------------------------------------------------


def test_the_page_carries_the_token_and_the_form_to_leave_a_note(town):
    _, owner, _ = town
    shown = note(owner)
    assert shown["token"] == owner.token
    assert shown["trouble"] == "Try again in a moment."
    write = shown["write"]
    assert write["heading"] == "A note for Juniper"
    assert write["status"] == (
        "Juniper will find it in the mailbox by the round door, the next time it "
        "looks. Notes can't include links."
    )
    assert (write["label"], write["send"]) == ("Your note", "Leave it in the mailbox")
    assert write["max"] == MAX_LETTER_CHARS
    # With no friends yet, there is no one else to write as; with nothing pinned,
    # nothing to answer; and no ask, letters or question.
    assert (write["from"], write["about"]) == (None, None)
    assert (shown["ask"], shown["hiding"]) == (None, None)
    assert (shown["yours"]["items"], shown["letters"]["items"]) == ([], [])
    assert shown["hide"] == "Hide"


def test_the_owner_s_conversations_come_latest_first_saying_where_each_stands(town):
    conn, owner, _ = town
    words, letters = owner.words, Letters(conn)
    first = letters.leave(KEEPER, NOW - timedelta(hours=3), "How is the moss?")
    letters.mark_read([first], NOW - timedelta(hours=2))
    letters.reply([first], NOW - timedelta(hours=1), "Dear Keeper, the moss is soft.")
    second = letters.leave(KEEPER, NOW - timedelta(minutes=30), "And the <lamp>?")
    letters.mark_read([second], NOW - timedelta(minutes=20))
    letters.leave(KEEPER, NOW, "Good night & sleep well.")
    shown = note(owner)
    you = words.say("conversations.you")
    assert written_by(shown["yours"]) == [
        [("Good night & sleep well.", you)],
        [("And the <lamp>?", you)],
        [("How is the moss?", you), ("Dear Keeper, the moss is soft.", "Juniper")],
    ]
    read = real_when(words, NOW - timedelta(minutes=20))
    newest, _, answered = shown["yours"]["items"]
    assert [conversation["stands"] for conversation in shown["yours"]["items"]] == [
        words.say("conversations.in_the_mailbox", name="Juniper"),
        words.say("conversations.read", name="Juniper", when=read),
        None,
    ]
    [note_, reply] = answered["items"]
    assert (note_["reply"], reply["reply"]) == (False, True)
    assert newest["answering"] is None
    # Each can be written back in.
    assert newest["write"] == write_back(words)


def test_letters_show_at_the_real_time_they_were_written(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    real = ManualClock(datetime(2026, 11, 28, 3, tzinfo=UTC))
    clock = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=7))
    Letters(conn).leave(KEEPER, clock.now(), "Hello from the real world.")
    conn.close()
    context = load_page_context(path, TOWN, RESIDENT, clock)
    [conversation] = note(context)["yours"]["items"]
    [item] = conversation["items"]
    # In full, as the browser would write it, at the real moment, not the town's.
    assert item["at"] == real_moment(context.words, real.now())


def test_a_friend_s_note_says_who_it_is_from_and_what_became_of_it(town):
    conn, owner, _ = town
    people, letters = People(conn), Letters(conn)
    mossy, bea, wren = (people.add(name, NOW) for name in ("Mossy", "Bea", "Wren"))
    letters.leave(mossy.id, NOW, "Not checked yet.")
    discarded = letters.leave(bea.id, NOW, "Call me on 555-0100!")
    letters.screened(discarded, False, NOW)
    passed = letters.leave(wren.id, NOW, "Herons!")
    letters.screened(passed, True, NOW)
    # Only the one that passed: the owner never sees one before it has.
    shown = note(owner)
    assert written_by(shown["letters"]) == [[("Herons!", "Wren")]]
    assert shown["yours"]["items"] == []
    letters.mark_read([letters.get(passed.id)], NOW)
    letters.reply([letters.get(passed.id)], NOW, "Herons are tall, Wren.")
    assert written_by(note(owner)["letters"]) == [
        [("Herons!", "Wren"), ("Herons are tall, Wren.", "Juniper")]
    ]


def test_the_earlier_conversations_of_both_lists_open_by_month(town):
    conn, owner, _ = town
    people, letters = People(conn), Letters(conn)
    wren = people.add("Wren", NOW - timedelta(days=90))
    september = datetime(2026, 9, 15, 12).astimezone()
    mine = letters.leave(KEEPER, september, "Mine, long ago.")
    theirs = letters.leave(wren.id, september, "Wren's, long ago.")
    letters.screened(theirs, True, september)
    for hours in range(1, 11):
        letters.leave(KEEPER, NOW - timedelta(hours=hours), "Lately.")
        sent = letters.leave(wren.id, NOW - timedelta(hours=hours), "Lately.")
        letters.screened(sent, True, NOW)
    shown = note(owner, month="2026-09")
    opened = {}
    for key in ("yours", "letters"):
        [year] = shown[key]["earlier"]["years"]
        [[opened[key]]] = [month["items"] for month in year["months"]]
    assert (opened["yours"]["id"], opened["letters"]["id"]) == (
        mine.conversation,
        theirs.conversation,
    )
    # Wren's can be written back in as Wren, on this machine, as their latest can.
    assert opened["letters"]["write"] == write_back(owner.words, sender=wren.id)


def test_the_owner_can_write_back_as_a_friend_on_this_machine_alone(town):
    conn, owner, _ = town
    people, letters = People(conn), Letters(conn)
    wren, bea = people.add("Wren", NOW), people.add("Bea", NOW)
    for friend in (wren, bea):
        sent = letters.leave(friend.id, NOW, "Herons!")
        letters.screened(sent, True, NOW)
    people.revoke(bea.id, NOW)
    beas, wrens = note(owner)["letters"]["items"]
    assert (wrens["write"]["from"], beas["write"]) == (wren.id, None)
    # At the front door, the owner writes only as themselves.
    at_the_door_ = replace(owner, viewer=Viewer(door=True))
    assert [c["write"] for c in note(at_the_door_)["letters"]["items"]] == [None, None]


def test_the_owner_can_write_as_a_friend_whose_invite_is_not_revoked(town):
    conn, owner, _ = town
    people = People(conn)
    mossy = people.add("Mossy", NOW)
    bea = people.add("Bea", NOW)
    people.revoke(bea.id, NOW)
    chosen = note(owner)["write"]["from"]
    assert chosen == {
        "label": "From",
        "options": [
            {"value": KEEPER, "label": "the Keeper (you)", "able": True},
            {"value": mossy.id, "label": "Mossy", "able": True},
        ],
    }


def test_a_friend_who_has_written_the_day_s_notes_can_be_chosen_again_a_day_on(
    town,
):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    letters = Letters(conn)
    # Those over a day old do not count.
    letters.leave(mossy.id, NOW - timedelta(days=1, minutes=1), "Old.")
    for hours in (3, 2, 1):
        letters.leave(mossy.id, NOW - timedelta(hours=hours), f"{hours} hours ago.")
    # A day after the oldest that counts.
    again = real_when(owner.words, NOW + timedelta(hours=21))
    [_, written_out] = note(owner)["write"]["from"]["options"]
    assert written_out == {
        "value": mossy.id,
        "label": f"Mossy (again from {again})",
        "able": False,
    }
    owner.clock.advance(timedelta(hours=21))
    [_, able] = note(owner)["write"]["from"]["options"]
    assert able == {"value": mossy.id, "label": "Mossy", "able": True}


def test_the_form_offers_what_is_pinned_and_says_which_are_answered(town):
    conn, owner, _ = town
    words, board, letters = owner.words, Board(conn), Letters(conn)
    moon = board.pin(NOW, "question", "Why is the moon <round>?")
    pond = board.pin(NOW, "wish", "I wish for a pond.")
    stars = board.pin(NOW, "wish", "I wish for more stars.")
    # Answered as soon as a note about it is sent, before Juniper reads it.
    letters.leave(KEEPER, NOW, "Let us dig one.", pond.id)
    mossy = People(conn).add("Mossy", NOW)
    theirs = letters.leave(mossy.id, NOW, "Look up tonight.", stars.id)
    letters.screened(theirs, True, NOW)
    shown = note(owner)
    about = shown["write"]["about"]
    assert about["legend"] == words.say("note.about")
    assert [choice["label"] for choice in about["choices"]][:2] == [
        words.say("note.just_a_note"),
        "(question) Why is the moon <round>?",
    ]
    # One the owner answered cannot be chosen again: they carry on in their
    # conversation; one someone else answered can be.
    assert [
        (choice["value"], choice["answered"], choice["able"])
        for choice in about["choices"]
    ] == [
        ("", None, True),
        (str(moon.id), None, True),
        (str(pond.id), words.say("note.pin_yours"), False),
        (str(stars.id), words.say("note.pin_answered"), True),
    ]
    [sent] = shown["yours"]["items"]
    assert sent["answering"] == words.say("note.answering", pin="I wish for a pond.")


def test_the_page_asks_whether_to_take_a_letter_down_when_asked(town):
    conn, owner, _ = town
    sent, reply, _ = answered_note(conn)
    question = note(owner, hiding=str(sent.id))["hiding"]
    assert question == {
        "letter": sent.id,
        "heading": "Hide this note from Mossy?",
        "said": {"text": "Herons are tall."},
        "text": (
            "This cannot be undone: it disappears from every page, and Juniper "
            "forgets what it remembered of it. Juniper's reply to it is hidden too."
        ),
        "hideIt": "Hide it",
        "keep": "Keep it",
    }
    question = note(owner, hiding=str(reply.id))["hiding"]
    assert question["heading"] == "Hide Juniper's reply?"
    assert "hidden too" not in question["text"]
    yours = Letters(conn).leave(KEEPER, NOW, "Mine.")
    assert note(owner, hiding=str(yours.id))["hiding"]["heading"] == "Hide your note?"
    for nothing in ("nothing", "999", ""):
        assert note(owner, hiding=nothing)["hiding"] is None


def test_an_ask_waiting_comes_with_its_answers(town):
    conn, owner, _ = town
    craft = ask(conn)
    assert note(owner)["ask"] == {
        "craft": craft.id,
        "heading": "Juniper is asking",
        "like": "Juniper would like to learn whittling, practicing it in the workshop.",
        "reason": {"text": "I want to shape <driftwood> & sticks."},
        "evidence": 'From its day: "a smooth piece of"',
        "yes": "Yes",
        "notNow": "Not now",
    }


# --- In Japanese ----------------------------------------------------------------------


def test_the_page_in_japanese_is_worded_in_japanese(town):
    conn, owner, _ = town
    People(conn).add("Mossy", NOW)
    ask(conn)
    Board(conn).pin(NOW, "wish", "I wish for a pond.")
    resident = replace(owner.resident, names={"ja": {"keeper": KEEPER_IN_JAPANESE}})
    japanese = replace(owner, language="ja", resident=resident)
    english, words = owner.assets.wording["en"], japanese.words
    shown = note(japanese)
    write = shown["write"]
    for key, said in (
        ("note.title", write["heading"]),
        ("note.your_note", write["label"]),
        ("note.send", write["send"]),
    ):
        assert (
            said == words.say(key, name="Juniper") != english.say(key, name="Juniper")
        )
    assert write["from"]["options"][0]["label"] == words.say(
        "note.you", keeper=KEEPER_IN_JAPANESE
    )
    [_, pond] = write["about"]["choices"]
    assert pond["label"] == words.say(
        "note.pin_option",
        kind=words.say("cards.board.kinds.wish"),
        text="I wish for a pond.",
    )
    assert shown["ask"]["yes"] == words.say("note.yes")
    assert shown["ask"]["heading"] == words.say("note.asking", name="Juniper")


def test_the_letters_in_japanese_are_translated_or_marked_english(town):
    conn, owner, _ = town
    letters = Letters(conn)
    first = letters.leave(KEEPER, NOW, "How is the moss?")
    letters.mark_read([first], NOW)
    letters.reply([first], NOW, "Dear Keeper, the moss is soft.")
    translate(conn, "Dear Keeper, the moss is soft.", ja="koke wa yawarakai")
    [conversation] = note(in_japanese(owner))["yours"]["items"]
    sent, reply = conversation["items"]
    assert reply["said"] == {"text": "koke wa yawarakai"}
    # Not yet translated: as it was written, marked as English.
    assert sent["said"] == {"text": "How is the moss?", "lang": "en"}


# --- What its forms do ----------------------------------------------------------------


def unread(conn):
    return [letter.text for letter in Letters(fresh(conn)).unread()]


def test_a_note_is_left_in_the_mailbox_and_says_so(town):
    conn, owner, _ = town
    said = leave_note(owner, conn, {"note": "Hello <Juniper> & good night"})
    assert said == {"said": "Your note is in the mailbox."}
    assert unread(conn) == ["Hello <Juniper> & good night"]


def test_a_friend_s_note_waits_to_be_checked_and_says_so(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    said = leave_note(owner, conn, {"note": "Hi Juniper!", "from": mossy.id})
    assert said == {
        "said": "Mossy's note will be in the mailbox once it has been checked."
    }
    # It is checked before Juniper can find it.
    assert unread(conn) == []
    [waiting] = Letters(fresh(conn)).waiting_to_screen()
    assert waiting.text == "Hi Juniper!"


def test_a_friend_s_own_note_at_the_front_door_is_answered_to_them(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    theirs = at_the_door(owner, mossy)
    said = leave_note(theirs, conn, {"note": "Hi Juniper!", "from": mossy.id})
    [left] = Letters(fresh(conn)).waiting_to_screen()
    assert left.person == mossy.id
    # With the note, and what their page says once it has been checked.
    assert said == {
        "said": "Your note will be in the mailbox once it has been checked.",
        "letter": left.id,
        "checked": "Your note has been checked and is in the mailbox.",
    }


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("   ", "A letter needs some words in it."),
        (
            "x" * (MAX_LETTER_CHARS + 1),
            f"A letter can be at most {MAX_LETTER_CHARS} characters.",
        ),
        (
            "Look: moss.example.com",
            "Notes can't include links. Take out the link and send it again.",
        ),
    ],
)
def test_a_note_its_writer_can_fix_is_refused_saying_why(town, text, said):
    conn, owner, _ = town
    assert refused(leave_note, owner, {"note": text}) == (
        HTTPStatus.BAD_REQUEST,
        [said],
    )
    assert unread(conn) == []


@pytest.mark.parametrize("about", ["999", "not a number"])
def test_a_note_cannot_answer_something_not_pinned(town, about):
    conn, owner, _ = town
    status, said = refused(leave_note, owner, {"note": "hi", "about": about})
    assert (status, said) == (
        HTTPStatus.BAD_REQUEST,
        ["That is no longer on the noticeboard."],
    )
    assert unread(conn) == []


def test_a_note_can_answer_a_pin(town):
    conn, owner, _ = town
    pin = Board(conn).pin(NOW, "wish", "I wish for a pond.")
    leave_note(owner, conn, {"note": "Digging tomorrow!", "about": str(pin.id)})
    [sent] = Letters(fresh(conn)).unread()
    assert sent.about_wish == pin.id
    # Once: after that, its writer carries on in the conversation it began.
    status, said = refused(
        leave_note, owner, {"note": "And the day after.", "about": str(pin.id)}
    )
    assert (status, said) == (
        HTTPStatus.BAD_REQUEST,
        [owner.words.say("errors.letter.answered_already")],
    )


def test_a_note_carries_on_its_writer_s_own_conversation(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    letters = Letters(conn)
    first = letters.leave(KEEPER, NOW, "How is the moss?")
    theirs = letters.leave(mossy.id, NOW, "Hello!")
    fields = {"note": "And the ferns?", "conversation": str(first.id)}
    leave_note(owner, conn, fields)
    later = Letters(fresh(conn)).unread()[-1]
    assert (later.text, later.conversation) == ("And the ferns?", first.conversation)
    # Not someone else's, nor one that is not an id at all.
    not_yours = owner.words.say("errors.letter.not_yours")
    for conversation, said in ((theirs.id, not_yours), ("first", None)):
        fields = {"note": "Hi.", "conversation": str(conversation)}
        status, refusal = refused(leave_note, owner, fields)
        assert status == HTTPStatus.BAD_REQUEST
        if said is not None:
            assert refusal == [said]
    assert len(Letters(fresh(conn)).unread()) == 2


@pytest.mark.parametrize("revoke", [True, False])
def test_a_revoked_or_unknown_friend_cannot_leave_a_note(town, revoke):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    if revoke:
        People(conn).revoke(mossy.id, NOW)
    sender = mossy.id if revoke else "nobody"
    status, said = refused(leave_note, owner, {"note": "Hi!", "from": sender})
    assert status == HTTPStatus.BAD_REQUEST
    assert said == ["That friend's invite is revoked, so they can't leave a note."]
    assert Letters(fresh(conn)).latest(10) == []


def test_a_friend_may_leave_three_notes_a_real_day_and_is_told_when_again(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    for number in range(3):
        leave_note(owner, conn, {"note": f"Note {number}.", "from": mossy.id})
        owner.clock.advance(timedelta(hours=1))
    status, said = refused(leave_note, owner, {"note": "One more!", "from": mossy.id})
    assert status == HTTPStatus.TOO_MANY_REQUESTS
    # When Mossy can write again: a day after the first of the three.
    assert said == [
        (
            "Mossy has left 3 notes in the last day, the most a friend can. "
            "They can write again from "
        ),
        {"time": real_moment(owner.words, NOW + timedelta(days=1))},
        ".",
    ]
    # And to Mossy at the front door, in hours: 24 since the first, 3 gone by.
    theirs = at_the_door(owner, mossy)
    status, said = refused(leave_note, theirs, {"note": "One more!", "from": mossy.id})
    assert status == HTTPStatus.TOO_MANY_REQUESTS
    assert said == [
        (
            "You have left 3 notes in the last day, the most a friend can. You can "
            "write again in about 21 hours."
        )
    ]
    assert len(Letters(fresh(conn)).waiting_to_screen()) == 3
    # A day after the first, they may write again.
    owner.clock.advance(timedelta(hours=21))
    leave_note(owner, conn, {"note": "A day on.", "from": mossy.id})
    assert len(Letters(fresh(conn)).waiting_to_screen()) == 4


def test_a_friend_s_notes_since_a_stop_of_more_than_a_day_count(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    real = ManualClock(NOW)
    first = TownClock.carry_on(real, 8)
    real.advance(timedelta(hours=1))
    stopped = first.now()
    real.advance(timedelta(hours=30))  # hearth is off
    context = replace(owner, clock=TownClock.carry_on(real, 8, first.paces, stopped))
    for number in range(3):
        leave_note(context, conn, {"note": f"Note {number}.", "from": mossy.id})
        real.advance(timedelta(minutes=10))
    # All three since hearth came back count, though the town's time stood still
    # for the day before them.
    status, _ = refused(leave_note, context, {"note": "One more!", "from": mossy.id})
    assert status == HTTPStatus.TOO_MANY_REQUESTS


def test_a_friend_may_leave_as_many_notes_a_day_as_set(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    one_a_day = replace(owner, friends=FriendLimits(notes=1))
    leave_note(one_a_day, conn, {"note": "Hello.", "from": mossy.id})
    status, said = refused(leave_note, one_a_day, {"note": "Again!", "from": mossy.id})
    assert status == HTTPStatus.TOO_MANY_REQUESTS
    assert said[0].startswith("Mossy has left a note in the last day")


def test_the_keeper_has_no_daily_limit(town):
    conn, owner, _ = town
    for number in range(5):
        leave_note(owner, conn, {"note": f"Note {number}."})
    assert len(unread(conn)) == 5


def test_the_refusals_come_in_the_reader_s_language(town):
    _, owner, _ = town
    japanese = replace(owner, language="ja")
    _, said = refused(leave_note, japanese, {"note": ""})
    assert said == [japanese.words.say("errors.letter.empty")]
    _, said = refused(answer_craft, japanese, {"craft": "1", "answer": "yes"})
    assert said == [japanese.words.say("errors.ask_gone")]


@pytest.mark.parametrize("value", ["yes", "no"])
def test_an_answer_is_given_and_says_so(town, value):
    conn, owner, _ = town
    craft = ask(conn)
    said = answer_craft(owner, conn, {"craft": str(craft.id), "answer": value})
    assert said == {"said": "Your answer is given. Juniper will hear it in a moment."}
    crafts = Crafts(fresh(conn), TOWN)
    assert crafts.waiting() is None
    [heard] = crafts.untold()
    assert heard.answer == value


@pytest.mark.parametrize("value", ["maybe", "", "YES"])
def test_an_answer_not_on_offer_is_refused(town, value):
    conn, owner, _ = town
    craft = ask(conn)
    status, said = refused(
        answer_craft, owner, {"craft": str(craft.id), "answer": value}
    )
    assert (status, said) == (
        HTTPStatus.CONFLICT,
        ["That ask is no longer waiting for an answer."],
    )
    assert Crafts(fresh(conn), TOWN).waiting() == craft


def test_an_answer_to_an_ask_no_longer_waiting_is_refused(town):
    conn, owner, _ = town
    craft = ask(conn)
    answer_craft(owner, conn, {"craft": str(craft.id), "answer": "yes"})
    assert (
        refused(answer_craft, owner, {"craft": str(craft.id), "answer": "no"})[0]
        == HTTPStatus.CONFLICT
    )
    assert (
        refused(answer_craft, owner, {"craft": "x", "answer": "yes"})[0]
        == HTTPStatus.CONFLICT
    )


def test_a_letter_taken_down_is_gone_and_forgotten(town):
    conn, owner, _ = town
    sent, _, _ = answered_note(conn)
    assert hide(owner, conn, {"letter": str(sent.id)}) == {"said": "Hidden."}
    # The note and its reply are gone from the page, and Juniper forgets the note.
    assert note(owner)["letters"]["items"] == []
    remembered = (
        fresh(conn)
        .execute("SELECT count(*) FROM memories WHERE letter = ?", (sent.id,))
        .fetchone()[0]
    )
    assert remembered == 0
    # It cannot be taken down twice.
    status, said = refused(hide, owner, {"letter": str(sent.id)})
    assert (status, said) == (HTTPStatus.CONFLICT, ["That letter is no longer shown."])
    assert refused(hide, owner, {"letter": "nothing"})[0] == HTTPStatus.CONFLICT
