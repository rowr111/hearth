"""Small helpers for putting things into words, shared by everything that describes the
world to the resident or writes as it; and for checking what is written, such as
whether it holds a link."""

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

# Characters that show as nothing (a word joiner, as before a dash, a soft hyphen,
# zero-width spaces), left out of a text read from a page, so a line copied from it
# matches.
INVISIBLE = dict.fromkeys(map(ord, (chr(0x2060), chr(0xFEFF), chr(0xAD), chr(0x200B))))

# An address with a scheme ("https://", "ftp://"), or one starting "www.".
SCHEME_OR_WWW = re.compile(r"\b[a-z][a-z0-9+.-]*://|\bwww\.", re.IGNORECASE)
# What could be a domain's ending in a bare address: a dot right after a letter or
# digit, then letters ("example.com", "bit.ly"; an email address ends in one too).
# Every such ending is looked at, so "moss.example.com" is found by its ".com".
BARE_ADDRESS = re.compile(r"(?<=[^\W_])\.([A-Za-z]{2,24})\b")
# The endings of bare addresses taken for links, besides every two-letter one (nearly
# every two-letter ending is a country's): the ones most addresses use.
ENDINGS = frozenset(
    {
        "ai",
        "app",
        "art",
        "biz",
        "blog",
        "club",
        "cloud",
        "com",
        "dev",
        "edu",
        "email",
        "fun",
        "gov",
        "info",
        "int",
        "link",
        "live",
        "mil",
        "net",
        "news",
        "online",
        "org",
        "page",
        "shop",
        "site",
        "space",
        "store",
        "tech",
        "top",
        "town",
        "website",
        "wiki",
        "xyz",
    }
)
# The Japanese full stop, which browsers take for the dot in an address (NFKC has
# made its half-width form this one already).
OTHER_DOTS = str.maketrans({chr(0x3002): "."})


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
    """A text with its curly and Japanese quotation marks made plain, to compare as
    quotes are compared."""
    return text.translate(_PLAIN_QUOTES)


def shorten(text: str, max_words: int, max_chars: int) -> str:
    """A text on one line, cut to `max_words` words and to `max_chars` characters,
    with "..." where it was cut."""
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


def has_link(text: str) -> bool:
    """Whether a text holds a link: an address with a scheme ("https://"), one
    starting "www.", or a bare address ("example.com"). A two-letter ending counts
    only in lowercase, so a sentence that runs on without a space ("today.We") is not
    taken for one. Full-width letters and Japanese full stops count as plain ones."""
    plain = unicodedata.normalize("NFKC", text).translate(OTHER_DOTS)
    if SCHEME_OR_WWW.search(plain):
        return True
    for match in BARE_ADDRESS.finditer(plain):
        ending = match.group(1)
        if ending.lower() in ENDINGS or (len(ending) == 2 and ending.islower()):
            return True
    return False
