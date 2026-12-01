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
    has_link,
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
    [read] = letters.recent(KEEPER)
    assert read.read_at == MORNING + timedelta(hours=1)
    letters.mark_read([note], MORNING + timedelta(hours=5))  # read again
    [read] = letters.recent(KEEPER)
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


@pytest.mark.parametrize(
    "text",
    [
        "Look at https://example.com/moss!",
        "http://a",
        "ftp://files.example.org/moss.txt",
        "go to www.mossy",
        "WWW.Example.org",
        "example.com",
        "moss.example.com",
        "see bit.ly/abc",
        "my site: mossy.town",
        "write to me@mail.de",
        "Example.COM",
        "news.bbc.co.uk/x",
        # Full-width letters and dots, and the Japanese full stop.
        "\uff45\uff58\uff41\uff4d\uff50\uff4c\uff45\uff0e\uff43\uff4f\uff4d",
        "example\u3002jp",
    ],
)
def test_a_link_in_any_form_is_found(text):
    assert has_link(text)


@pytest.mark.parametrize(
    "text",
    [
        "Hello Juniper! What is your favorite thing?",
        "We went home today.We had tea.",
        "e.g. moss, i.e. the green kind",
        "a U.S. trip, then a Ph.D.",
        "pi is 3.14, version 2.0",
        "Mt.Fuji at dawn",
        "the end.",
        "\u82d4\u304c\u597d\u304d\u3002\u307e\u305f\u306d\u3002",
    ],
)
def test_ordinary_writing_is_not_taken_for_a_link(text):
    assert not has_link(text)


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
    assert letters.held() == [theirs]


def test_a_note_that_passes_its_check_goes_in_the_mailbox(letters):
    note = letters.leave("friend", MORNING, "Hello!")
    letters.screened(note, True, MORNING + timedelta(minutes=1))
    [passed] = letters.unread()
    assert (passed.id, passed.screening) == (note.id, "passed")
    assert letters.waiting_to_screen() == letters.held() == []


def test_a_held_note_waits_for_the_owner_with_why(letters):
    note = letters.leave("friend", MORNING, "Call me on 555-0100!")
    letters.screened(note, False, MORNING, "shares a phone number")
    assert letters.unread() == []
    [held] = letters.held()
    assert (held.screening, held.screened_why) == ("held", "shares a phone number")
    # A note no longer waiting is not checked again.
    letters.screened(note, True, MORNING)
    assert letters.held()[0].screening == "held"


def test_the_owner_lets_a_held_note_through_once(letters):
    note = letters.leave("friend", MORNING, "Hmm.")
    letters.screened(note, False, MORNING, "odd")
    through = letters.let_through(note.id, MORNING + timedelta(hours=1))
    assert through is not None
    assert through.screening == "let through"
    assert [letter.id for letter in letters.unread()] == [note.id]
    assert letters.let_through(note.id, MORNING) is None
    assert letters.throw_away(note.id, MORNING) is None


def test_a_note_thrown_away_is_never_read_or_shown(letters):
    note = letters.leave("friend", MORNING, "Rude.")
    assert letters.throw_away(note.id, MORNING) is not None
    assert letters.unread() == letters.held() == []
    assert letters.latest() == []
    assert letters.tallies() == {}
    # It still counts toward the day's notes.
    assert letters.notes_since("friend", MORNING) == [MORNING]


def test_only_what_everyone_may_see_is_public(letters):
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    waiting = letters.leave("friend", MORNING + timedelta(hours=1), "Waiting.")
    held = letters.leave("friend", MORNING + timedelta(hours=2), "Held.")
    letters.screened(held, False, MORNING, "rude")
    letters.mark_read([mine], MORNING + timedelta(hours=3))
    reply = letters.reply([mine], MORNING + timedelta(hours=4), "A reply.")
    assert [letter.id for letter in letters.latest(public=True)] == [mine.id, reply.id]
    assert [letter.id for letter in letters.latest()] == [
        mine.id,
        waiting.id,
        held.id,
        reply.id,
    ]


def test_a_friend_s_own_notes_not_yet_public_are_shown_to_them(letters):
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    waiting = letters.leave("friend", MORNING + timedelta(hours=1), "Waiting.")
    held = letters.leave("friend", MORNING + timedelta(hours=2), "Held.")
    letters.screened(held, False, MORNING, "rude")
    thrown = letters.leave("friend", MORNING + timedelta(hours=3), "Thrown.")
    letters.screened(thrown, False, MORNING, "rude")
    letters.throw_away(thrown.id, MORNING)
    others = letters.leave("other", MORNING + timedelta(hours=4), "Another's.")
    assert [letter.id for letter in letters.latest(public=True, own="friend")] == [
        mine.id,
        waiting.id,
        held.id,
    ]
    assert [letter.id for letter in letters.latest(public=True, own="other")] == [
        mine.id,
        others.id,
    ]


def test_a_held_note_about_a_pin_does_not_answer_it(letters):
    board = Board(letters.conn)
    pin = board.pin(MORNING, "wish", "I wish for a lantern.")
    note = letters.leave("friend", MORNING, "Here is a lantern.", pin.id)
    letters.screened(note, False, MORNING, "odd")
    assert letters.answered_pins() == set()
    letters.let_through(note.id, MORNING)
    assert letters.answered_pins() == {pin.id}


def read_and_answered(letters, *texts, person="friend"):
    """Notes from `person`, read and answered in one reply; the notes and the
    reply."""
    notes = [letters.leave(person, MORNING, text) for text in texts]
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
    assert letters.latest() == letters.latest(public=True) == []
    assert letters.people() == []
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
    mine = letters.leave(KEEPER, MORNING, "Mine.")
    theirs = letters.leave("friend", MORNING + timedelta(hours=1), "Theirs.")
    letters.leave("friend", MORNING + timedelta(hours=2), "Not read yet.")
    letters.mark_read([mine, theirs], MORNING + timedelta(hours=3))
    letters.reply([theirs], MORNING + timedelta(hours=4), "A reply is not a note.")
    assert [note.text for note in letters.read_notes()] == ["Mine.", "Theirs."]


def test_the_latest_letters_are_everyone_s_oldest_first(letters):
    for hours in range(4):
        person = KEEPER if hours % 2 else "friend"
        letters.leave(person, MORNING + timedelta(hours=hours), f"Note {hours}.")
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


def test_everyone_with_letters_is_known_once(letters):
    assert letters.people() == []
    letters.leave(KEEPER, MORNING, "Hello.")
    letters.leave("friend", MORNING, "Hi!")
    letters.leave(KEEPER, MORNING + timedelta(hours=1), "Hello again.")
    assert letters.people() == ["friend", KEEPER]


def test_unread_letters_come_oldest_first(letters):
    letters.leave(KEEPER, MORNING + timedelta(minutes=5), "second")
    letters.leave(KEEPER, MORNING, "first")
    assert [letter.text for letter in letters.unread()] == ["first", "second"]


def test_recent_letters_are_the_latest_few_oldest_first(letters):
    for number in range(5):
        letters.leave(KEEPER, MORNING + timedelta(minutes=number), f"note {number}")
    assert [letter.text for letter in letters.recent(KEEPER, limit=2)] == [
        "note 3",
        "note 4",
    ]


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


def test_a_read_letter_waits_for_an_answer_until_the_reply(letters):
    first = letters.leave(KEEPER, MORNING, "How was the rain?")
    second = letters.leave(KEEPER, MORNING + timedelta(minutes=1), "And the thyme?")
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
    assert [letter.text for letter in letters.recent(KEEPER)] == [
        "How was the rain?",
        "And the thyme?",
        "Wet! Green!",
    ]


def test_a_reply_needs_one_person_s_letters(letters):
    with pytest.raises(LetterError, match="a letter to answer"):
        letters.reply([], MORNING, "Hello?")
    mine = letters.leave(KEEPER, MORNING, "hi")
    theirs = letters.leave("friend", MORNING, "hello")
    with pytest.raises(LetterError, match="one person"):
        letters.reply([mine, theirs], MORNING, "Hello both!")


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
    second = letters.leave(KEEPER, MORNING + timedelta(hours=1), "Sleep well.")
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
