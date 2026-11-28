"""Evidence: what nightly reflection quotes from the day to show something is so.

Its lines about itself, its threads, interests, tips, views, the things it has settled
about itself, and its asks to learn a craft all need it: a few words copied exactly
from that day's texts (its diary, memories or own writing), which plain code checks
really are there, so nothing is taken on the model's word alone.
"""

import unicodedata
from collections.abc import Sequence

from hearth.words import one_line

# Evidence is a quote from the day of at least MIN_EVIDENCE_WORDS words, or, for
# writing without spaces between words such as Japanese, of at least
# MIN_EVIDENCE_CHARS such characters.
MIN_EVIDENCE_WORDS = 3
MIN_EVIDENCE_CHARS = 6
MAX_EVIDENCE_CHARS = 300

# Quotes are compared ignoring case, spacing, the punctuation around them, and curly
# quotation marks. Letters are also compared in one standard form (NFKC), so a letter
# typed one way matches the same letter typed another, and full-width Latin letters
# and signs match ordinary ones.
_QUOTE_MARKS = str.maketrans(
    {
        "\N{LEFT SINGLE QUOTATION MARK}": "'",
        "\N{RIGHT SINGLE QUOTATION MARK}": "'",
        "\N{LEFT DOUBLE QUOTATION MARK}": '"',
        "\N{RIGHT DOUBLE QUOTATION MARK}": '"',
    }
)
_QUOTE_TRIM = (
    " \"'.,;:!?-"
    "\N{IDEOGRAPHIC FULL STOP}\N{IDEOGRAPHIC COMMA}"
    "\N{LEFT CORNER BRACKET}\N{RIGHT CORNER BRACKET}"
)


def borne_out_by(evidence: str, texts: Sequence[str]) -> bool:
    """Whether `evidence` is a quote of at least MIN_EVIDENCE_WORDS words from one of
    the texts (or MIN_EVIDENCE_CHARS characters of writing without spaces)."""
    if len(evidence) > MAX_EVIDENCE_CHARS:
        return False
    quote = normalized(evidence).strip(_QUOTE_TRIM)
    if not _long_enough(quote):
        return False
    return any(quote in normalized(text) for text in texts)


def _long_enough(quote: str) -> bool:
    if len(quote.split()) >= MIN_EVIDENCE_WORDS:
        return True
    unspaced = sum(1 for c in quote if unicodedata.east_asian_width(c) in ("W", "F"))
    return unspaced >= MIN_EVIDENCE_CHARS


def normalized(text: str) -> str:
    """A text as quotes are compared: in one standard form and case, with curly
    quotation marks made straight and its spacing made single."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTE_MARKS)
    return one_line(text.casefold())
