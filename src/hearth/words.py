"""Small helpers for putting things into words, shared by everything that describes the
world to the resident or writes as it."""

import math
import re
import unicodedata
from collections.abc import Iterable

# Where one sentence ends and the next begins: after its stop, at the space.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

# A first sentence ends at a period, exclamation point or question mark followed by a
# space or the end, or at the Japanese ones, which need no space after them.
_FIRST_SENTENCE = re.compile(
    r"\s*(.+?(?:[.!?](?=\s|$)"
    r"|[\N{IDEOGRAPHIC FULL STOP}\N{FULLWIDTH EXCLAMATION MARK}"
    r"\N{FULLWIDTH QUESTION MARK}]))",
    re.DOTALL,
)

# An excerpt is cut to this many characters too, for writing without spaces, such as
# Japanese, which a count of words cannot shorten.
MAX_EXCERPT_CHARS = 240

# What a text cut short does not end on, before its mark: spaces, and the stops that
# would leave it hanging.
_CUT_TRAILING = " \t\n,;:-"

# Quotation marks, curly and Japanese, and the plain ones each is compared as.
QUOTES = {
    chr(0x201C): '"',
    chr(0x201D): '"',
    chr(0x2018): "'",
    chr(0x2019): "'",
    chr(0x300C): '"',
    chr(0x300D): '"',
    chr(0x300E): '"',
    chr(0x300F): '"',
}
_PLAIN_QUOTES = str.maketrans(QUOTES)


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


def fold_quotes(text: str) -> str:
    """A text with its curly and Japanese quotation marks made plain (see QUOTES),
    to compare as quotes are compared."""
    return text.translate(_PLAIN_QUOTES)


def shorten(text: str, max_words: int, max_chars: int) -> str:
    """A text on one line, cut to `max_words` words, and to `max_chars` characters
    too, for writing without spaces, such as Japanese, which a count of words cannot
    shorten. "..." marks where it was cut."""
    words = text.split()
    short = " ".join(words[:max_words])
    shortened = len(words) > max_words
    if len(short) > max_chars:
        short, shortened = short[:max_chars].rstrip(), True
    return f"{short}..." if shortened else short


def cut(text: str, most: int, mark: str = "") -> str:
    """`text`, cut at its last whole word to fit `most` characters if it runs long
    (or at `most` itself, for one long word, or writing without spaces), with `mark`
    after it to show where (" ...")."""
    if len(text) <= most:
        return text
    kept = text[: most + 1]
    space = max(kept.rfind(" "), kept.rfind("\n"))
    kept = kept[:space] if space > 0 else text[:most]
    return kept.rstrip(_CUT_TRAILING) + mark


def excerpt(text: str, max_words: int = 30) -> str:
    """The first sentence of a text, cut to `max_words` words if it runs long."""
    first = _FIRST_SENTENCE.match(text)
    return shorten(first.group(1) if first else text, max_words, MAX_EXCERPT_CHARS)


def fold(name: str) -> str:
    """A name as names are compared: in one form (NFKC, so a full-width letter is
    the letter), lowercase, and only its letters and digits."""
    folded = unicodedata.normalize("NFKC", name).casefold()
    return "".join(ch for ch in folded if ch.isalnum())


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
