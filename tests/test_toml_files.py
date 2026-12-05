"""Reading hearth's TOML files, and the checks their entries share."""

import re

import pytest

from hearth.toml_files import (
    choice,
    entry_list,
    flag,
    is_fraction,
    is_number,
    is_whole,
    load_toml,
    optional_choice,
    optional_text,
    read_toml,
    repeated,
    same_keys,
    text,
)


class ContentError(Exception):
    pass


def test_a_content_file_is_read_and_a_broken_one_refused(tmp_path):
    good = tmp_path / "good.toml"
    good.write_text('[places.home]\nname = "home"\n', encoding="utf-8")
    assert load_toml(good, ContentError) == {"places": {"home": {"name": "home"}}}
    broken = tmp_path / "broken.toml"
    broken.write_text("[places\n", encoding="utf-8")
    with pytest.raises(ContentError, match="broken.toml is not valid TOML"):
        load_toml(broken, ContentError)


def test_a_missing_content_file_is_refused_in_its_own_words_if_it_has_some(tmp_path):
    missing = tmp_path / "missing.toml"
    with pytest.raises(FileNotFoundError):
        load_toml(missing, ContentError)
    with pytest.raises(ContentError, match="No list here"):
        load_toml(missing, ContentError, missing="No list here.")


def test_a_file_the_pages_need_is_refused_whatever_is_wrong_with_it(tmp_path):
    good = tmp_path / "good.toml"
    good.write_text('name = "home"\n', encoding="utf-8")
    assert read_toml(good, ContentError, "the map") == {"name": "home"}
    broken = tmp_path / "broken.toml"
    broken.write_text("[places\n", encoding="utf-8")
    for path in (broken, tmp_path / "missing.toml", tmp_path):
        with pytest.raises(ContentError, match=r"Could not read the map in "):
            read_toml(path, ContentError, "the map")


def test_text_must_be_some_text():
    assert text({"name": "  the den "}, "name", "a place", ContentError) == "the den"
    for raw in ({}, {"name": "  "}, {"name": 3}):
        with pytest.raises(ContentError, match="In a place, 'name' must be some text"):
            text(raw, "name", "a place", ContentError)


def test_optional_text_is_some_text_or_none_if_it_is_not_there():
    found = optional_text({"town": " Bramble "}, "town", "a home", ContentError)
    assert found == "Bramble"
    assert optional_text({}, "town", "a home", ContentError) is None
    for value in ("  ", 3, None):
        with pytest.raises(ContentError, match="In a home, 'town' must be some text"):
            optional_text({"town": value}, "town", "a home", ContentError)


def test_a_choice_must_be_one_of_the_choices():
    choices = {"tea": 1, "milk": 2}
    assert choice({"cup": "milk"}, "cup", "a cup", ContentError, choices) == "milk"
    refused = re.escape("In a cup, 'cup' must be one of ['milk', 'tea'].")
    for raw in ({}, {"cup": "soup"}, {"cup": ["tea"]}):
        with pytest.raises(ContentError, match=refused):
            choice(raw, "cup", "a cup", ContentError, choices)


def test_an_optional_choice_is_one_of_the_choices_or_none_if_it_is_not_there():
    choices = ("tea", "milk")
    found = optional_choice({"cup": "tea"}, "cup", "a cup", ContentError, choices)
    assert found == "tea"
    assert optional_choice({}, "cup", "a cup", ContentError, choices) is None
    with pytest.raises(
        ContentError, match=re.escape("In a cup, 'cup' must be one of ['milk', 'tea'].")
    ):
        optional_choice({"cup": "soup"}, "cup", "a cup", ContentError, choices)


def test_a_flag_is_true_or_false_or_its_default():
    assert flag({"sleep": True}, "sleep", "a nap", ContentError) is True
    assert flag({}, "sleep", "a nap", ContentError) is False
    assert flag({}, "sleep", "a nap", ContentError, default=True) is True
    for value in ("yes", 1, None):
        with pytest.raises(ContentError, match="In a nap, 'sleep' must be true or"):
            flag({"sleep": value}, "sleep", "a nap", ContentError)


def test_entries_are_a_list_or_none():
    assert entry_list({"finds": [{"a": 1}]}, "finds", ContentError) == [{"a": 1}]
    assert entry_list({}, "finds", ContentError) == []
    with pytest.raises(ContentError, match=r"^'finds' must be a list of \[\[finds\]\]"):
        entry_list({"finds": "pebble"}, "finds", ContentError)
    with pytest.raises(ContentError, match=r"^In the den, 'lines' must be a list"):
        entry_list({"lines": 3}, "lines", ContentError, "the den")


def test_the_same_keys_or_what_is_missing_and_unknown():
    same_keys({"den": 1, "pond": 2}, ["pond", "den"], ContentError, "Rooms")
    with pytest.raises(
        ContentError, match=re.escape("Rooms: missing ['pond'], unknown ['attic'].")
    ):
        same_keys(["den", "attic"], ["den", "pond"], ContentError, "Rooms")


def test_what_is_repeated_is_named_once_each():
    assert repeated(["moss", "fern", "moss", "acorn", "fern", "moss"]) == [
        "fern",
        "moss",
    ]
    assert repeated(["moss", "fern"]) == []


@pytest.mark.parametrize(
    ("value", "number"),
    [
        (3, True),
        (0.5, True),
        (True, False),  # TOML's true is not 1
        (float("nan"), False),
        (float("inf"), False),
        ("3", False),
        (None, False),
    ],
)
def test_a_number_is_a_real_number(value, number):
    assert is_number(value) is number


@pytest.mark.parametrize(
    ("value", "fraction"),
    [(0, True), (0.5, True), (1, True), (1.5, False), (-0.1, False), (True, False)],
)
def test_a_fraction_is_a_number_from_0_to_1(value, fraction):
    assert is_fraction(value) is fraction


@pytest.mark.parametrize(
    ("value", "whole"),
    [(3, True), (0, True), (True, False), (False, False), (0.5, False), ("3", False)],
)
def test_a_whole_number_is_never_true_or_false(value, whole):
    assert is_whole(value) is whole
