import pytest

from hearth.words import join, times


@pytest.mark.parametrize(
    ("items", "words"),
    [
        ([], ""),
        (["a nap"], "a nap"),
        (["a nap", "a walk"], "a nap and a walk"),
        (["a nap", "a walk", "a book"], "a nap, a walk and a book"),
    ],
)
def test_a_list_is_joined_in_words(items, words):
    assert join(items) == words


def test_a_list_of_choices_ends_with_or():
    assert join(("left", "right", "home"), last=" or ") == "left, right or home"


def test_how_often_is_said_in_words():
    assert times(1) == "once"
    assert times(0) == "0 times"
    assert times(3) == "3 times"
