"""Reading hearth's TOML files, and the checks their entries share."""

import re

import pytest

from hearth.toml_files import (
    Entry,
    entries,
    is_fraction,
    is_number,
    is_one_of,
    is_whole,
    load_toml,
    read_toml,
    repeated,
    same_keys,
)


class ContentError(Exception):
    pass


def test_a_content_file_is_read_and_a_broken_one_refused(tmp_path):
    good = tmp_path / "good.toml"
    good.write_text('[places.home]\nname = "home"\n', encoding="utf-8")
    assert load_toml(good, ContentError) == {"places": {"home": {"name": "home"}}}
    broken = tmp_path / "broken.toml"
    broken.write_text("[places\n", encoding="utf-8")
    with pytest.raises(ContentError, match=r"broken.toml is not valid TOML"):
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


def entry(where: str, **raw: object) -> Entry:
    return Entry(raw, where, ContentError)


def test_text_must_be_some_text():
    assert entry("a place", name="  the den ").text("name") == "the den"
    for raw in ({}, {"name": "  "}, {"name": 3}):
        with pytest.raises(ContentError, match="In a place, 'name' must be some text"):
            entry("a place", **raw).text("name")


def test_optional_text_is_some_text_or_none_if_it_is_not_there():
    assert entry("a home", town=" Bramble ").optional_text("town") == "Bramble"
    assert entry("a home").optional_text("town") is None
    for value in ("  ", 3, None):
        with pytest.raises(ContentError, match="In a home, 'town' must be some text"):
            entry("a home", town=value).optional_text("town")


def test_a_choice_must_be_one_of_the_choices():
    choices = {"tea": 1, "milk": 2}
    assert entry("a cup", cup="milk").choice("cup", choices) == "milk"
    refused = re.escape("In a cup, 'cup' must be one of ['milk', 'tea'].")
    for raw in ({}, {"cup": "soup"}, {"cup": ["tea"]}):
        with pytest.raises(ContentError, match=refused):
            entry("a cup", **raw).choice("cup", choices)


def test_an_optional_choice_is_one_of_the_choices_or_none_if_it_is_not_there():
    choices = ("tea", "milk")
    assert entry("a cup", cup="tea").optional_choice("cup", choices) == "tea"
    assert entry("a cup").optional_choice("cup", choices) is None
    with pytest.raises(
        ContentError, match=re.escape("In a cup, 'cup' must be one of ['milk', 'tea'].")
    ):
        entry("a cup", cup="soup").optional_choice("cup", choices)


def test_choices_are_some_of_the_choices_or_none_if_not_there():
    choices = ("tea", "milk")
    assert entry("a tray", cups=["tea", "tea"]).choices("cups", choices, "drinks") == {
        "tea"
    }
    assert entry("a tray").choices("cups", choices, "drinks") == frozenset()
    for value in ("tea", ["soup"], [["tea"]], [3]):
        with pytest.raises(ContentError, match="'cups' must list drinks from"):
            entry("a tray", cups=value).choices("cups", choices, "drinks")


def test_a_flag_is_true_or_false_or_its_default():
    assert entry("a nap", sleep=True).flag("sleep") is True
    assert entry("a nap").flag("sleep") is False
    assert entry("a nap").flag("sleep", default=True) is True
    for value in ("yes", 1, None):
        with pytest.raises(ContentError, match="In a nap, 'sleep' must be true or"):
            entry("a nap", sleep=value).flag("sleep")


def test_words_are_a_list_of_some_text_each_or_none():
    den = entry("the den", things=[" a lamp ", "a rug"])
    assert den.words("things", "words") == ("a lamp", "a rug")
    assert entry("the den").words("things", "words") == ()
    for value in ("a lamp", ["  "], [3]):
        with pytest.raises(ContentError, match="'things' must be a list of words"):
            entry("the den", things=value).words("things", "words")


def test_entries_are_tables_named_by_their_number():
    found = entries({"finds": [{"a": 1}, {"b": 2}]}, "finds", ContentError, "find")
    assert [(e.raw, e.where) for e in found] == [
        ({"a": 1}, "find 1"),
        ({"b": 2}, "find 2"),
    ]
    assert list(entries({}, "finds", ContentError, "find")) == []
    with pytest.raises(ContentError, match=r"^'finds' must be a list of \[\[finds\]\]"):
        list(entries({"finds": "pebble"}, "finds", ContentError, "find"))
    with pytest.raises(ContentError, match=r"^In find 2: .* must be a table"):
        list(entries({"finds": [{}, "pebble"]}, "finds", ContentError, "find"))


def test_entries_in_an_entry_are_named_after_it():
    den = entry("the den", lines=[{"text": "hi"}])
    assert [e.where for e in den.entries("lines", "line")] == ["the den, line 1"]
    with pytest.raises(ContentError, match=r"^In the den, 'lines' must be a list"):
        list(entry("the den", lines=3).entries("lines", "line"))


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


@pytest.mark.parametrize(
    ("value", "among"),
    [("en", True), ("de", False), (["en"], False), ({"en": 1}, False), (1, False)],
)
@pytest.mark.parametrize("choices", [("en", "ja"), {"en", "ja"}, {"en": 1, "ja": 2}])
def test_one_of_the_choices_is_a_text_among_them(value, among, choices):
    assert is_one_of(value, choices) is among
