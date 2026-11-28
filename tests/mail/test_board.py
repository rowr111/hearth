from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.mail.board import BOARD_SIZE, MAX_PIN_CHARS, Board, BoardError

MORNING = datetime(2026, 11, 27, 9, tzinfo=UTC)


@pytest.fixture
def board(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Board(conn)
    conn.close()


def later(minutes):
    return MORNING + timedelta(minutes=minutes)


def test_pins_stay_up_oldest_first(board):
    board.pin(later(5), "wish", "I wish the garden had a pond.")
    board.pin(MORNING, "question", "  Where do moths go by day?  ")
    pinned = board.pinned()
    assert [(pin.kind, pin.text) for pin in pinned] == [
        ("question", "Where do moths go by day?"),
        ("wish", "I wish the garden had a pond."),
    ]
    assert board.get(pinned[0].id) == pinned[0]


def test_the_board_holds_only_a_few(board):
    for number in range(BOARD_SIZE):
        board.pin(later(number), "wish", f"wish {number}")
    assert not board.has_room()
    with pytest.raises(BoardError, match="full"):
        board.pin(later(99), "wish", "one more")


def test_taking_down_starts_with_what_was_answered(board):
    oldest = board.pin(MORNING, "wish", "oldest")
    answered = board.pin(later(1), "question", "answered one")
    board.answered(answered.id, later(2))

    first = board.take_down(later(3))
    assert first.text == "answered one"
    assert first.taken_down_at == later(3)
    second = board.take_down(later(4))
    assert second.id == oldest.id
    assert board.pinned() == []
    assert board.take_down(later(5)) is None


def test_taken_down_pins_are_kept(board):
    pin = board.pin(MORNING, "wish", "kept")
    board.take_down(later(1))
    assert board.get(pin.id).taken_down_at == later(1)


def test_what_was_pinned_in_a_span_includes_what_was_taken_down(board):
    board.pin(MORNING - timedelta(minutes=1), "wish", "before")
    board.pin(MORNING, "wish", "taken down")
    board.take_down(later(1))
    board.pin(later(2), "question", "still up?")
    board.pin(later(10), "wish", "after")
    assert [pin.text for pin in board.pinned_between(MORNING, later(10))] == [
        "taken down",
        "still up?",
    ]


@pytest.mark.parametrize(
    ("kind", "text", "problem"),
    [
        ("demand", "give me cake", "can be pinned"),
        ("wish", "   ", "some words"),
        ("wish", "x" * (MAX_PIN_CHARS + 1), str(MAX_PIN_CHARS)),
    ],
)
def test_unpinnable_things_are_refused(board, kind, text, problem):
    with pytest.raises(BoardError, match=problem):
        board.pin(MORNING, kind, text)
    assert board.pinned() == []
