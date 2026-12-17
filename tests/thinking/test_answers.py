"""The JSON answers the models are asked for (see thinking.answers): the shapes
their schemas are built from, and reading an answer back."""

import logging

import pytest

from hearth.thinking.answers import (
    by_number,
    is_new,
    json_object,
    list_number,
    list_of,
    object_schema,
    objects,
    texts,
)


def test_an_object_has_every_property_and_nothing_else():
    assert object_schema({"name": {"type": "string"}, "n": {"type": "integer"}}) == {
        "type": "object",
        "properties": {"name": {"type": "string"}, "n": {"type": "integer"}},
        "required": ["name", "n"],
        "additionalProperties": False,
    }


def test_a_list_is_of_such_objects():
    assert list_of({"line": {"type": "integer"}}) == {
        "type": "array",
        "items": object_schema({"line": {"type": "integer"}}),
    }


def test_an_object_answer_is_read():
    assert json_object('{"book": "2"}', "choice") == {"book": "2"}


@pytest.mark.parametrize(
    ("text", "why"),
    [("not json", "Expecting value"), ('["a list"]', "it is not an object.")],
)
def test_an_answer_that_is_not_an_object_is_none_and_logged(caplog, text, why):
    with caplog.at_level(logging.WARNING):
        assert json_object(text, "choice") is None
    [message] = caplog.messages
    assert message.startswith("The choice could not be read: ")
    assert why in message


def test_a_number_names_an_item_counting_from_one_and_zero_asks_for_a_new_one():
    items = ["a", "b", "c"]
    assert by_number(2, items) == "b"
    assert [by_number(n, items) for n in (0, 4, -1, True, "2", 2.0)] == [None] * 6
    assert (list_number(3, 3), list_number(4, 3), list_number(False, 3)) == (
        3,
        None,
        None,
    )
    assert is_new(0)
    assert not any(is_new(n) for n in (False, 1, "0", None))


def test_texts_are_stripped_and_only_objects_are_read_from_a_list():
    assert texts({"a": " x ", "b": "y"}, "a", "b") == ("x", "y")
    assert texts({"a": " x ", "b": 5}, "a", "b") is None
    assert texts({"a": "x"}, "a", "b") is None
    assert objects([{"a": 1}, "b", [2], {}]) == [{"a": 1}, {}]
    assert objects("not a list") == []
