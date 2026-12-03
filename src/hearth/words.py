"""Small helpers for putting things into words, shared by everything that describes the
world to the resident or writes as it."""

import math
import re
from collections.abc import Iterable

# Where one sentence ends and the next begins: after its stop, at the space.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def join(items: Iterable[str], last: str = " and ") -> str:
    """A list in words: "a, b and c", or "a, b or c" with `last=" or "`."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + last + items[-1]


def times(count: int) -> str:
    """How often, in words: "once", "3 times"."""
    return "once" if count == 1 else f"{count} times"


def count_of(count: int, one: str, many: str) -> str:
    """A count of something, in words: "1 go", "3 goes"."""
    return f"{count} {one if count == 1 else many}"


def minutes_text(minutes: float) -> str:
    """A number of minutes in words, rounded up, and at least one: "1 minute", "20
    minutes"."""
    whole = max(1, math.ceil(minutes - 1e-9))
    return count_of(whole, "minute", "minutes")


def one_line(text: str) -> str:
    """A text on one line, with its spacing made single and trimmed."""
    return " ".join(text.split())


def shorten(text: str, max_words: int, max_chars: int) -> str:
    """A text on one line, cut to `max_words` words, and to `max_chars` characters
    too, for writing without spaces, such as Japanese, which a count of words cannot
    shorten. "..." marks where it was cut."""
    words = text.split()
    short = " ".join(words[:max_words])
    cut = len(words) > max_words
    if len(short) > max_chars:
        short, cut = short[:max_chars].rstrip(), True
    return f"{short}..." if cut else short


def sentences(text: str) -> list[str]:
    """A text's sentences, each on one line."""
    parts = (one_line(part) for part in _SENTENCE_END.split(text))
    return [part for part in parts if part]


def whole_sentences(text: str, max_chars: int) -> str:
    """A text on one line, as many of its sentences from the start as fit in
    `max_chars`: never one cut partway. Empty if even the first does not fit."""
    kept = ""
    for sentence in sentences(text):
        longer = f"{kept} {sentence}" if kept else sentence
        if len(longer) > max_chars:
            break
        kept = longer
    return kept
