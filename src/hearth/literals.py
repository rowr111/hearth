"""The values of a Literal type, so a vocabulary is written once, as its type."""

import types
import typing
from typing import Any


def literal_values(alias: object) -> tuple[Any, ...]:
    """The values a Literal type allows, in order, through type aliases and unions of
    them: ("diary", "letter", "pin", "work", ...) for moves' Writing."""
    hint = unaliased(alias)
    origin = typing.get_origin(hint)
    if origin is typing.Literal:
        return typing.get_args(hint)
    if origin is types.UnionType:
        return tuple(
            value for arg in typing.get_args(hint) for value in literal_values(arg)
        )
    raise TypeError(f"{alias!r} is not a Literal type.")


def unaliased(hint: object) -> object:
    """`hint`, through any type aliases (`type Kind = Literal[...]`)."""
    while isinstance(hint, typing.TypeAliasType):
        hint = hint.__value__
    return hint
