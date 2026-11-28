import pytest

from hearth.words import count_of, join, one_line, shorten, times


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


@pytest.mark.parametrize(
    ("text", "max_chars", "short"),
    [
        ("a short\n note", 100, "a short note"),  # on one line, not cut
        ("one two three four five", 100, "one two three..."),  # cut by words
        ("abcdefghij", 6, "abcdef..."),  # no spaces to count words by
        ("one two three", 7, "one two..."),  # few enough words, but too long
    ],
)
def test_a_text_is_shortened_by_words_and_by_characters(text, max_chars, short):
    assert shorten(text, max_words=3, max_chars=max_chars) == short


def test_a_text_is_put_on_one_line_with_single_spaces():
    assert one_line("  a short\n\tnote,  ") == "a short note,"
    assert one_line("") == ""


def test_a_count_is_said_with_its_word():
    assert count_of(1, "go", "goes") == "1 go"
    assert count_of(3, "go", "goes") == "3 goes"
    assert count_of(0, "call", "calls") == "0 calls"
