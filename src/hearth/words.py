"""Small helpers for putting things into words, shared by everything that describes the
world to the resident or writes as it."""

from collections.abc import Iterable


def join(items: Iterable[str], last: str = " and ") -> str:
    """A list in words: "a, b and c", or "a, b or c" with `last=" or "`."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + last + items[-1]


def times(count: int) -> str:
    """How often, in words: "once", "3 times"."""
    return "once" if count == 1 else f"{count} times"
