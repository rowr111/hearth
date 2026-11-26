from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.letters import (
    KEEPER,
    MAX_LETTER_CHARS,
    LetterError,
    Letters,
    clean_letter_text,
)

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
    with pytest.raises(LetterError, match="some words"):
        letters.leave(KEEPER, MORNING, text)


def test_a_note_that_is_too_long_is_refused(letters):
    with pytest.raises(LetterError, match=str(MAX_LETTER_CHARS)):
        letters.leave(KEEPER, MORNING, "x" * (MAX_LETTER_CHARS + 1))


def test_control_characters_are_removed_but_lines_are_kept():
    assert clean_letter_text("Hi\x00 there\r\nsecond line\x1b[31m") == (
        "Hi there\nsecond line[31m"
    )
