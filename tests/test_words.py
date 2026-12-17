import pytest

from hearth.words import (
    MAX_EXCERPT_CHARS,
    count_of,
    cut,
    excerpt,
    fold,
    has_link,
    join,
    line_within,
    listed,
    minutes_text,
    numbered,
    one_line,
    sentences,
    shorten,
    times,
    whole_sentences,
)

NEKO = "\N{CJK UNIFIED IDEOGRAPH-732B}"  # cat
GA = "\N{HIRAGANA LETTER GA}"
IRU = "\N{HIRAGANA LETTER I}\N{HIRAGANA LETTER RU}"
MARU = "\N{IDEOGRAPHIC FULL STOP}"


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


def test_a_heading_goes_over_dashed_or_numbered_items_and_nothing_over_none():
    assert listed("Lately:", ["a nap", "a walk"]) == ["Lately:", "- a nap", "- a walk"]
    assert numbered("Shelf:", iter(["a", "b"])) == ["Shelf:", "1. a", "2. b"]
    assert listed("Lately:", []) == numbered("Shelf:", iter([])) == []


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


def test_a_line_within_a_length_is_neither_empty_nor_too_long():
    assert line_within("  a short\n note ", 12) == "a short note"
    assert line_within(" \n ", 12) is None
    assert line_within("a short note", 11) is None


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


def test_a_long_text_is_cut_on_a_whole_word():
    assert cut("Moss likes shade.", 100, " ...") == "Moss likes shade."
    assert cut("Moss likes shade and damp.", 15, " ...") == "Moss likes ..."
    assert cut("Mosslikesshade", 6, " ...") == "Mossli ..."
    # A word that ends right at the limit fits.
    assert cut("Moss likes shade and damp.", 16) == "Moss likes shade"
    # A line break is somewhere to cut too.
    assert cut("Moss\nlikes shade.", 8) == "Moss"


def test_a_text_cut_short_ends_on_no_hanging_stop():
    assert cut("Moss likes shade, and damp.", 17) == "Moss likes shade"
    assert cut("Moss likes shade - and damp.", 18, "...") == "Moss likes shade..."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("I mended the lamp. Then I slept.", "I mended the lamp."),
        ("Is it spring?\nMaybe.", "Is it spring?"),
        ("No period at all", "No period at all"),
        (" ".join(["word"] * 40) + ".", " ".join(["word"] * 30) + "..."),
    ],
)
def test_an_excerpt_is_the_first_sentence(text, expected):
    assert excerpt(text) == expected


def test_a_japanese_excerpt_ends_at_its_own_full_stop():
    first = f"{NEKO}{GA}{IRU}{MARU}"
    assert excerpt(f"{first}{NEKO}{GA}{IRU}{MARU}") == first
    question = f"{NEKO}{GA}{IRU}\N{FULLWIDTH QUESTION MARK}"
    assert excerpt(f"{question}{NEKO}") == question


def test_writing_without_spaces_is_cut_by_characters():
    long = NEKO * (MAX_EXCERPT_CHARS + 50)
    assert excerpt(long) == NEKO * MAX_EXCERPT_CHARS + "..."


def test_names_are_compared_lowercase_by_their_letters_and_digits_only():
    assert fold("The_Keeper") == fold("the keeper") == fold("TheKeeper") == "thekeeper"
    # A full-width letter is the letter.
    assert fold("\uff2b\uff45\uff45\uff50\uff45\uff52") == "keeper"
    assert fold("Stra\u00dfe") == "strasse"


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
