"""The JSON answers the models are asked for: their schemas' shapes, each object with
all of its properties and nothing else, and reading an answer back.
"""

import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from hearth.toml_files import is_whole
from hearth.words import one_line

log = logging.getLogger(__name__)

# A text, a whole number, and true or false, as a schema asks for them.
STRING = {"type": "string"}
INTEGER = {"type": "integer"}
BOOLEAN = {"type": "boolean"}
# What an answer says for none of what it was offered.
NONE = "none"


def one_of(values: Iterable[str]) -> dict[str, Any]:
    """The JSON shape of a text that is one of `values`."""
    return {"type": "string", "enum": list(values)}


def array_of(items: Mapping[str, Any]) -> dict[str, Any]:
    """The JSON shape of a list of `items`."""
    return {"type": "array", "items": dict(items)}


def object_schema(properties: Mapping[str, Any]) -> dict[str, Any]:
    """An object's JSON shape: every one of `properties`, and nothing else."""
    return {
        "type": "object",
        "properties": dict(properties),
        "required": list(properties),
        "additionalProperties": False,
    }


def list_of(properties: Mapping[str, Any]) -> dict[str, Any]:
    """The JSON shape of a list of objects, each with every one of `properties`."""
    return array_of(object_schema(properties))


def json_object(text: str, what: str) -> dict[str, Any] | None:
    """The JSON object in `text`, or None, logged as `what`, if it is not one."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        log.warning("The %s could not be read: %s", what, error)
        return None
    if not isinstance(data, dict):
        log.warning("The %s could not be read: it is not an object.", what)
        return None
    return data


def line_of(value: Any) -> str:
    """A model's text on one line, with no end period. Raises TypeError if it is not
    a text, as a model without a strict schema may answer a number or a list."""
    if not isinstance(value, str):
        raise TypeError(f"{value!r} is not a text")
    return one_line(value).rstrip(".").strip()


def objects(items: object) -> list[dict[str, Any]]:
    """The objects in a list an answer gave, if it gave one; anything else in it is
    passed over."""
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def texts(data: Mapping[str, Any], *keys: str) -> tuple[str, ...] | None:
    """The texts an answer gave under `keys`, stripped; or None if any is not a
    text."""
    found = []
    for key in keys:
        value = data.get(key)
        if not isinstance(value, str):
            return None
        found.append(value.strip())
    return tuple(found)


def list_number(value: object, count: int) -> int | None:
    """`value` if it numbers one of `count` things listed from 1; or None."""
    return value if is_whole(value) and 1 <= value <= count else None


def by_number[T](value: object, items: Sequence[T]) -> T | None:
    """The one of `items` an answer names by its number, from 1; or None."""
    number = list_number(value, len(items))
    return items[number - 1] if number is not None else None


def is_new(value: object) -> bool:
    """Whether an answer gave 0, which asks for a new one (never false, which
    Python counts as 0)."""
    return is_whole(value) and value == 0
