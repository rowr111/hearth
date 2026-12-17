import random
from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.mail.board import Board
from hearth.mail.letters import (
    MAX_LETTER_CHARS,
    LetterError,
    Letters,
    Tally,
    clean_letter_text,
)
from hearth.mail.people import KEEPER

MORNING = datetime(2026, 11, 27, 9, tzinfo=UTC)


@pytest.fixture
def letters(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Letters(conn)
    conn.close()


def test_a_note_waits_in_the_mailbox_until_it_is_read(letters):
    note = letters.leave(KEEPER, MORNING, "  Hello, Juniper!  ")
    assert note.text == "Hello, Juniper!"
    assert note.direction == "to resident"
    assert letters.unread() == [note]

    letters.mark_read([note], MORNING + timedelta(hours=1))
    assert letters.unread() == []
    assert letters.get(note.id).read_at == MORNING + timedelta(hours=1)
    letters.mark_read([note], MORNING + timedelta(hours=5))  # read again
    read = letters.get(note.id)
    assert read.read_at == MORNING + timedelta(hours=1)  # when it was first read


def test_each_persons_notes_are_tallied_all_or_only_the_read_ones(letters):
    first = letters.leave(KEEPER, MORNING, "One.")
    letters.leave(KEEPER, MORNING + timedelta(days=2), "Two.")
    letters.leave("friend", MORNING + timedelta(hours=1), "Hi.")
    letters.reply([first], MORNING + timedelta(hours=2), "Its reply.")
    letters.mark_read([first], MORNING + timedelta(hours=1))

    assert letters.tallies() == {
        KEEPER: Tally(2, MORNING, MORNING + timedelta(days=2)),
        "friend": Tally(1, MORNING + timedelta(hours=1), MORNING + timedelta(hours=1)),
    }
    assert letters.tallies(read=True) == {KEEPER: Tally(1, MORNING, MORNING)}


@pytest.mark.parametrize("person", [KEEPER, "friend"])
def test_a_note_with_a_link_is_refused_from_anyone(letters, person):
    with pytest.raises(LetterError) as error:
        letters.leave(person, MORNING, "This made me think of you: example.com/moss")
    assert error.value.reason == "link"
    assert letters.unread() == []


def test_the_owner_s_note_passes_at_once_and_a_friend_s_waits_to_be_checked(letters):
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    theirs = letters.leave("friend", MORNING, "Theirs.")
    assert (mine.screening, theirs.screening) == ("passed", "waiting")
    assert letters.unread() == [mine]
    assert letters.waiting_to_screen() == [theirs]


def test_a_note_that_passes_its_check_goes_in_the_mailbox(letters):
    note = letters.leave("friend", MORNING, "Hello!")
    letters.screened(note, True, MORNING + timedelta(minutes=1))
    [passed] = letters.unread()
    assert (passed.id, passed.screening) == (note.id, "passed")
    assert letters.waiting_to_screen() == []


def test_a_discarded_note_is_wiped_never_read_or_shown_but_still_counts(letters):
    note = letters.leave("friend", MORNING, "Call me on 555-0100!")
    letters.screened(note, False, MORNING + timedelta(minutes=1))
    discarded = letters.get(note.id)
    assert discarded is not None
    assert (discarded.screening, discarded.text) == ("discarded", "")
    assert letters.unread() == letters.waiting_to_screen() == []
    assert letters.latest() == []
    assert letters.tallies() == {}
    # It still counts toward the day's notes.
    assert letters.notes_since("friend", MORNING) == [MORNING]
    # A note no longer waiting is not checked again.
    letters.screened(note, True, MORNING)
    assert letters.get(note.id).screening == "discarded"


def test_everyone_sees_only_the_notes_that_passed_and_the_replies(letters):
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    letters.leave("friend", MORNING + timedelta(hours=1), "Waiting.")
    discarded = letters.leave("friend", MORNING + timedelta(hours=2), "Rude.")
    letters.screened(discarded, False, MORNING)
    passed = letters.leave("friend", MORNING + timedelta(hours=3), "Kind.")
    letters.screened(passed, True, MORNING)
    letters.mark_read([mine], MORNING + timedelta(hours=4))
    reply = letters.reply([mine], MORNING + timedelta(hours=5), "A reply.")
    assert [letter.id for letter in letters.latest()] == [mine.id, passed.id, reply.id]


def test_a_friend_s_own_notes_not_passed_are_shown_to_them_alone(letters):
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    waiting = letters.leave("friend", MORNING + timedelta(hours=1), "Waiting.")
    discarded = letters.leave("friend", MORNING + timedelta(hours=2), "Rude.")
    letters.screened(discarded, False, MORNING)
    others = letters.leave("other", MORNING + timedelta(hours=3), "Another's.")
    assert [letter.id for letter in letters.latest(own="friend")] == [
        mine.id,
        waiting.id,
        discarded.id,
    ]
    assert [letter.id for letter in letters.latest(own="other")] == [
        mine.id,
        others.id,
    ]


def test_only_a_note_that_passed_answers_a_pin(letters):
    board = Board(letters.conn)
    pin = board.pin(MORNING, "wish", "I wish for a lantern.")
    discarded = letters.leave("friend", MORNING, "Here is a lantern.", pin.id)
    letters.screened(discarded, False, MORNING)
    waiting = letters.leave("friend", MORNING, "Here is another.", pin.id)
    assert letters.answered_pins() == set()
    letters.screened(waiting, True, MORNING)
    assert letters.answered_pins() == {pin.id}


def read_and_answered(letters, *texts, person="friend"):
    """Notes from `person` in one conversation, read and answered in one reply; the
    notes and the reply."""
    first = letters.leave(person, MORNING, texts[0])
    notes = [first] + [
        letters.leave(person, MORNING, text, conversation=first.conversation)
        for text in texts[1:]
    ]
    for note in notes:
        letters.screened(note, True, MORNING)
    letters.mark_read(notes, MORNING + timedelta(hours=1))
    reply = letters.reply(notes, MORNING + timedelta(hours=2), "A reply to them all.")
    return notes, reply


def test_each_note_answered_knows_the_reply_that_answered_it(letters):
    notes, reply = read_and_answered(letters, "One.", "Two.")
    assert [letters.get(note.id).answered_by for note in notes] == [reply.id, reply.id]
    assert reply.answered_by is None


def test_hiding_a_note_takes_its_reply_down_too_for_good(letters):
    (first, second), reply = read_and_answered(letters, "One.", "Two.")
    assert letters.hide(first.id, MORNING + timedelta(days=1)) == [first.id, reply.id]
    assert letters.get(first.id) is None
    assert letters.get(reply.id) is None
    # The other note it answered stays.
    assert [letter.id for letter in letters.latest()] == [second.id]
    assert letters.hide(first.id, MORNING) == []


def test_hiding_a_reply_takes_only_the_reply_down(letters):
    (note,), reply = read_and_answered(letters, "One.")
    assert letters.hide(reply.id, MORNING) == [reply.id]
    assert [letter.id for letter in letters.latest()] == [note.id]


def test_a_hidden_letter_is_never_read_or_shown_but_still_counts_today(letters):
    note = letters.leave("friend", MORNING, "Hello!")
    letters.screened(note, True, MORNING)
    letters.hide(note.id, MORNING)
    assert letters.unread() == []
    assert letters.latest() == letters.latest(own="friend") == []
    assert letters.tallies() == {}
    assert letters.notes_since("friend", MORNING) == [MORNING]


def test_everything_to_and_from_a_person_can_be_taken_down(letters):
    (note,), reply = read_and_answered(letters, "From a friend.")
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    assert sorted(letters.hide_from("friend", MORNING)) == [note.id, reply.id]
    assert [letter.id for letter in letters.latest()] == [mine.id]
    assert letters.hide_from("friend", MORNING) == []


def test_notes_are_counted_from_a_moment_on_oldest_first(letters):
    letters.leave("friend", MORNING + timedelta(hours=1), "After.")
    letters.leave("friend", MORNING - timedelta(hours=1), "Before.")
    letters.leave("friend", MORNING, "At.")
    letters.leave(KEEPER, MORNING + timedelta(hours=1), "Someone else's.")
    assert letters.notes_since("friend", MORNING) == [
        MORNING,
        MORNING + timedelta(hours=1),
    ]
    assert letters.notes_since("nobody", MORNING) == []


def test_every_read_note_from_anyone_can_be_reread(letters):
    assert letters.one_read_note(random.Random(1)) is None
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    theirs = letters.leave("friend", MORNING + timedelta(hours=1), "Theirs.")
    letters.leave("friend", MORNING + timedelta(hours=2), "Not read yet.")
    letters.mark_read([mine, theirs], MORNING + timedelta(hours=3))
    letters.reply([theirs], MORNING + timedelta(hours=4), "A reply is not a note.")
    reread = {
        note.text
        for seed in range(20)
        if (note := letters.one_read_note(random.Random(seed)))
    }
    assert reread == {"Mine.", "Theirs."}


def test_the_latest_letters_are_everyone_s_oldest_first(letters):
    for hours in range(4):
        person = KEEPER if hours % 2 else "friend"
        note = letters.leave(person, MORNING + timedelta(hours=hours), f"Note {hours}.")
        letters.screened(note, True, MORNING)
    assert [letter.text for letter in letters.latest(3)] == [
        "Note 1.",
        "Note 2.",
        "Note 3.",
    ]


def test_its_own_letters_in_a_span_are_found_oldest_first(letters):
    note = letters.leave(KEEPER, MORNING, "Hello.")
    letters.reply([note], MORNING - timedelta(minutes=1), "Too early.")
    second = letters.reply([note], MORNING + timedelta(hours=2), "Second.")
    first = letters.reply([note], MORNING + timedelta(hours=1), "First.")
    letters.reply([note], MORNING + timedelta(hours=3), "Too late.")
    found = letters.written_between(MORNING, MORNING + timedelta(hours=3))
    assert found == [first, second]


def test_unread_letters_come_oldest_first(letters):
    letters.leave(KEEPER, MORNING + timedelta(minutes=5), "second")
    letters.leave(KEEPER, MORNING, "first")
    assert [letter.text for letter in letters.unread()] == ["first", "second"]


def test_each_person_s_latest_letters_it_knows_come_oldest_first(letters):
    (note,), reply = read_and_answered(letters, "Read and answered.")
    # Newer notes it does not know of yet do not crowd out the ones it does.
    for hours in range(3, 6):
        letters.leave("friend", MORNING + timedelta(hours=hours), "Not checked yet.")
    mine = [
        letters.leave(KEEPER, MORNING + timedelta(hours=hours), f"Mine {hours}.")
        for hours in range(4)
    ]
    letters.mark_read(mine, MORNING + timedelta(hours=5))
    letters.hide(mine[-1].id, MORNING + timedelta(hours=6))
    known = {
        person: [letter.id for letter in found]
        for person, found in letters.latest_known(2).items()
    }
    assert known == {"friend": [note.id, reply.id], KEEPER: [mine[1].id, mine[2].id]}


@pytest.mark.parametrize("text", ["", "   \n\t  ", "\x00\x07"])
def test_an_empty_note_is_refused(letters, text):
    with pytest.raises(LetterError, match="some words") as refused:
        letters.leave(KEEPER, MORNING, text)
    # Its reason, for the note page to say in its own language.
    assert refused.value.reason == "empty"


def test_a_note_that_is_too_long_is_refused(letters):
    with pytest.raises(LetterError, match=str(MAX_LETTER_CHARS)) as refused:
        letters.leave(KEEPER, MORNING, "x" * (MAX_LETTER_CHARS + 1))
    assert refused.value.reason == "too_long"


def test_control_characters_are_removed_but_lines_are_kept():
    assert clean_letter_text("Hi\x00 there\r\nsecond line\x1b[31m") == (
        "Hi there\nsecond line[31m"
    )


def test_every_kind_of_space_is_kept_as_it_was_typed():
    wide, no_break = "\N{IDEOGRAPHIC SPACE}", "\N{NO-BREAK SPACE}"
    text = f"good{wide}night{no_break}Juniper\x07"
    assert clean_letter_text(text) == f"good{wide}night{no_break}Juniper"


def quick_checks(letters):
    """What the quick checks say, each checked against the list it stands for."""
    said = (
        letters.any_unread(),
        letters.how_many_unread(),
        letters.any_unanswered(),
        letters.any_read_notes(),
    )
    assert said == (
        bool(letters.unread()),
        len(letters.unread()),
        bool(letters.unanswered()),
        letters.one_read_note(random.Random(1)) is not None,
    )
    return said


def test_the_quick_checks_follow_the_notes_and_leave_hidden_ones_out(letters):
    assert quick_checks(letters) == (False, 0, False, False)
    friends = letters.leave("friend", MORNING, "Not checked yet.")
    assert quick_checks(letters) == (False, 0, False, False)
    letters.screened(friends, True, MORNING)
    owners = letters.leave(KEEPER, MORNING, "Hello!")
    assert quick_checks(letters) == (True, 2, False, False)
    letters.mark_read([friends, owners], MORNING + timedelta(hours=1))
    assert quick_checks(letters) == (False, 0, True, True)
    letters.reply([owners], MORNING + timedelta(hours=2), "Hi!")
    letters.hide(friends.id, MORNING + timedelta(hours=3))
    assert quick_checks(letters) == (False, 0, False, True)
    letters.hide(owners.id, MORNING + timedelta(hours=3))
    assert quick_checks(letters) == (False, 0, False, False)


def test_a_read_letter_waits_for_an_answer_until_the_reply(letters):
    first = letters.leave(KEEPER, MORNING, "How was the rain?")
    second = letters.leave(
        KEEPER,
        MORNING + timedelta(minutes=1),
        "And the thyme?",
        conversation=first.conversation,
    )
    assert letters.unanswered() == []  # not read yet

    letters.mark_read([first, second], MORNING + timedelta(hours=1))
    assert [letter.text for letter in letters.unanswered()] == [
        "How was the rain?",
        "And the thyme?",
    ]

    reply = letters.reply(
        letters.unanswered(), MORNING + timedelta(hours=2), "Wet! Green!"
    )
    assert reply.direction == "from resident"
    assert reply.person == KEEPER
    assert reply.in_reply_to == second.id
    assert letters.unanswered() == []
    assert [letter.text for letter in letters.conversation(first.conversation)] == [
        "How was the rain?",
        "And the thyme?",
        "Wet! Green!",
    ]


def test_a_reply_needs_the_letters_of_one_conversation(letters):
    with pytest.raises(LetterError, match="a letter to answer"):
        letters.reply([], MORNING, "Hello?")
    mine = letters.leave(KEEPER, MORNING, "hi")
    theirs = letters.leave("friend", MORNING, "hello")
    also_mine = letters.leave(KEEPER, MORNING, "and another thing")
    for answering in ([mine, theirs], [mine, also_mine]):
        with pytest.raises(LetterError, match="one conversation"):
            letters.reply(answering, MORNING, "Hello both!")


def test_a_note_can_answer_something_on_the_noticeboard(letters):
    pin_id = letters.conn.execute(
        "INSERT INTO wishes (at, kind, text) VALUES ('2026-11-27T09:00:00+00:00', 'wish', 'a pond')"
    ).lastrowid
    note = letters.leave(KEEPER, MORNING, "I will dig one!", about_wish=pin_id)
    assert note.about_wish == pin_id
    assert letters.leave(KEEPER, MORNING, "just hello").about_wish is None


def test_a_pin_counts_as_answered_once_a_note_about_it_is_sent(letters):
    pin_id = letters.conn.execute(
        "INSERT INTO wishes (at, kind, text) VALUES ('2026-11-27T09:00:00+00:00', 'wish', 'a pond')"
    ).lastrowid
    assert letters.answered_pins() == set()
    letters.leave(KEEPER, MORNING, "just hello")
    assert letters.answered_pins() == set()
    # Before the resident has read it, and once however many notes answer it.
    letters.leave(KEEPER, MORNING, "I will dig one!", about_wish=pin_id)
    letters.leave(KEEPER, MORNING, "With a frog in it.", about_wish=pin_id)
    assert letters.unread()
    assert letters.answered_pins() == {pin_id}


def test_only_notes_it_has_read_from_that_person_can_be_reread(letters):
    first = letters.leave(KEEPER, MORNING, "The moths are back.")
    second = letters.leave(
        KEEPER,
        MORNING + timedelta(hours=1),
        "Sleep well.",
        conversation=first.conversation,
    )
    letters.leave("friend", MORNING, "Hello from a friend.")
    unread = letters.leave(KEEPER, MORNING + timedelta(hours=2), "Not yet read.")
    letters.mark_read([first, second], MORNING + timedelta(hours=3))
    letters.reply([first, second], MORNING + timedelta(hours=4), "Thank you!")
    assert [note.text for note in letters.read_from(KEEPER)] == [
        "The moths are back.",
        "Sleep well.",
    ]
    assert unread not in letters.read_from(KEEPER)
    assert letters.read_from("friend") == []


def test_one_person_s_read_note_times_are_found_by_their_index(letters):
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    theirs = letters.leave("friend", MORNING + timedelta(hours=1), "Theirs.")
    letters.mark_read([mine, theirs], MORNING + timedelta(hours=2))
    ran = []
    letters.conn.set_trace_callback(ran.append)
    assert letters.read_note_times(KEEPER) == {KEEPER: [MORNING]}
    letters.conn.set_trace_callback(None)

    [query] = ran
    plan = letters.conn.execute(f"EXPLAIN QUERY PLAN {query}").fetchall()
    assert any("letters_by_person" in row["detail"] for row in plan)


def ids(conversations):
    """The ids of the letters in each conversation."""
    return [[letter.id for letter in conversation] for conversation in conversations]


def test_a_note_begins_a_conversation_or_adds_to_one_of_its_writer_s_own(letters):
    first = letters.leave("friend", MORNING, "Hello!")
    assert (first.conversation, first.in_reply_to) == (first.id, None)
    letters.screened(first, True, MORNING)
    letters.mark_read([first], MORNING)
    reply = letters.reply([first], MORNING + timedelta(hours=1), "Hello back!")
    assert reply.conversation == first.id
    more = letters.leave(
        "friend", MORNING + timedelta(hours=2), "How are you?", conversation=first.id
    )
    assert (more.conversation, more.in_reply_to) == (first.id, reply.id)

    # Nobody else may write in it, nor anyone once it is taken down, and a note in
    # one cannot answer a pin.
    with pytest.raises(LetterError) as error:
        letters.leave(KEEPER, MORNING, "Me too!", conversation=first.id)
    assert error.value.reason == "not_yours"
    with pytest.raises(LetterError):
        letters.leave("friend", MORNING, "And?", about_wish=1, conversation=first.id)
    letters.hide_from("friend", MORNING)
    with pytest.raises(LetterError) as error:
        letters.leave("friend", MORNING, "Hello?", conversation=first.id)
    assert error.value.reason == "not_yours"


def test_the_resident_can_let_a_conversation_rest(letters):
    note = letters.leave(KEEPER, MORNING, "Thank you!")
    letters.mark_read([note], MORNING)
    letters.rest([note], MORNING + timedelta(hours=1))
    assert letters.unanswered() == []
    rested = letters.get(note.id)
    assert (rested.answered_at, rested.answered_by) == (
        MORNING + timedelta(hours=1),
        None,
    )


def test_conversations_come_newest_first_each_in_order(letters):
    old = letters.leave(KEEPER, MORNING, "An old one.")
    theirs = letters.leave("friend", MORNING + timedelta(hours=1), "Hi from me.")
    letters.screened(theirs, True, MORNING)
    waiting = letters.leave("other", MORNING + timedelta(hours=2), "Not checked yet.")
    later = letters.leave(
        KEEPER, MORNING + timedelta(hours=3), "Back to it.", conversation=old.id
    )

    assert ids(letters.conversations(10)) == [[old.id, later.id], [theirs.id]]
    assert ids(letters.conversations(1)) == [[old.id, later.id]]
    assert ids(letters.conversations(10, person="friend")) == [[theirs.id]]
    assert ids(letters.conversations(10, besides=KEEPER, own="other")) == [
        [waiting.id],
        [theirs.id],
    ]
    # The resident reads only what passed.
    assert ids([letters.conversation(old.id)]) == [[old.id, later.id]]
    assert letters.conversation(waiting.id) == []


def test_the_conversations_before_the_latest_are_found_and_then_their_letters(
    letters,
):
    first, second, third = (
        letters.leave(KEEPER, MORNING + timedelta(hours=hours), text)
        for hours, text in ((0, "One."), (1, "Two."), (2, "Three."))
    )
    more = letters.leave(
        KEEPER, MORNING + timedelta(hours=3), "Two again.", conversation=second.id
    )
    waiting = letters.leave("friend", MORNING + timedelta(hours=4), "Not checked.")

    # Past the latest, newest first by their latest letters, each with when that was.
    assert letters.earlier_conversations(1) == [
        (third.id, third.at),
        (first.id, first.at),
    ]
    assert letters.earlier_conversations(3) == []
    # As the latest are found: only someone's, and their own not checked yet too.
    assert letters.earlier_conversations(0, person="friend", own="friend") == [
        (waiting.id, waiting.at)
    ]
    assert letters.earlier_conversations(0, person="friend") == []
    # Their letters, in the order asked for.
    assert ids(letters.these_conversations([first.id, second.id])) == [
        [first.id],
        [second.id, more.id],
    ]
    assert ids(letters.these_conversations([waiting.id], own="friend")) == [
        [waiting.id]
    ]
    assert ids(letters.these_conversations([waiting.id])) == [[]]


def test_each_person_who_answers_a_pin_has_a_conversation_of_their_own(letters):
    pin = Board(letters.conn).pin(MORNING, "question", "Which tree do you like?")
    mine = letters.leave(KEEPER, MORNING, "The willow.", about_wish=pin.id)
    theirs = letters.leave("friend", MORNING, "An oak.", about_wish=pin.id)
    discarded = letters.leave("other", MORNING, "Something else.", about_wish=pin.id)
    letters.screened(discarded, False, MORNING)
    assert mine.conversation != theirs.conversation
    assert letters.pin_conversations(KEEPER) == {pin.id: mine.conversation}
    # One waiting to be checked counts; a discarded one does not.
    assert letters.pin_conversations("friend") == {pin.id: theirs.conversation}
    assert letters.pin_conversations("other") == {}

    # Only the answers the resident has read count, once for each person.
    assert letters.pin_answers() == {}
    letters.screened(theirs, True, MORNING)
    letters.mark_read([mine, theirs], MORNING)
    assert letters.pin_answers() == {pin.id: 2}
