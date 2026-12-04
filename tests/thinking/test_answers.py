"""The JSON answers the models are asked for (see thinking.answers): the shapes
their schemas are built from, and reading an answer back."""

import logging

import pytest

from hearth.thinking.answers import json_object, list_of, object_schema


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
