import pytest

from hearth.words import (
    count_of,
    join,
    minutes_text,
    one_line,
    sentences,
    shorten,
    times,
    whole_sentences,
)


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


def test_a_text_is_split_into_its_sentences_each_on_one_line():
    text = "The spring held.  Then it\n slipped! Why?\n\nNo idea"
    assert sentences(text) == [
        "The spring held.",
        "Then it slipped!",
        "Why?",
        "No idea",
    ]
    assert sentences("  ") == []


@pytest.mark.parametrize(
    ("max_chars", "kept"),
    [
        (100, "The spring held. Then it slipped! Why?"),  # all of it fits
        (33, "The spring held. Then it slipped!"),  # exactly
        (32, "The spring held."),  # never a sentence cut partway
        (15, ""),  # not even the first
    ],
)
def test_a_text_keeps_as_many_whole_sentences_as_fit(max_chars, kept):
    text = "The spring held.\nThen it slipped!   Why?"
    assert whole_sentences(text, max_chars) == kept


def test_a_text_is_put_on_one_line_with_single_spaces():
    assert one_line("  a short\n\tnote,  ") == "a short note,"
    assert one_line("") == ""


def test_a_count_is_said_with_its_word():
    assert count_of(1, "go", "goes") == "1 go"
    assert count_of(3, "go", "goes") == "3 goes"
    assert count_of(0, "call", "calls") == "0 calls"


@pytest.mark.parametrize(
    ("minutes", "words"),
    [
        (20, "20 minutes"),
        (19.2, "20 minutes"),  # rounded up
        (1, "1 minute"),
        (0.2, "1 minute"),  # at least one
        (0, "1 minute"),
        (3.0000000001, "3 minutes"),  # a hair over is not a minute more
    ],
)
def test_minutes_are_said_rounded_up_and_at_least_one(minutes, words):
    assert minutes_text(minutes) == words
