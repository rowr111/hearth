"""The JSON answers the models are asked for: the shapes their schemas are built
from, and reading an answer back.

Every object a schema asks for has all of its properties, and nothing else, so an
answer can be read the same way each time. An answer that is not a JSON object is
logged, with why, and read as none.
"""

import json
import logging
from collections.abc import Mapping
from typing import Any

from hearth.words import one_line

log = logging.getLogger(__name__)


def object_schema(properties: Mapping[str, Any]) -> dict[str, Any]:
    """The JSON shape of an object with every one of `properties`, and nothing
    else."""
    return {
        "type": "object",
        "properties": dict(properties),
        "required": list(properties),
        "additionalProperties": False,
    }


def list_of(properties: Mapping[str, Any]) -> dict[str, Any]:
    """The JSON shape of a list of objects, each with every one of `properties`."""
    return {"type": "array", "items": object_schema(properties)}


def json_object(text: str, what: str) -> dict[str, Any] | None:
    """The JSON object a model answered with, in `text`; or None, logged as `what`
    ("reflection") that could not be read, if it is not one."""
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
    """A text a model answered with, on one line and without a period at its end.
    Raises TypeError if it is not a text, as a model without a strict schema may
    answer a number or a list."""
    if not isinstance(value, str):
        raise TypeError(f"{value!r} is not a text")
    return one_line(value).rstrip(".").strip()
