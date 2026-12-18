"""Evidence: what nightly reflection quotes from the day to show something is so,
checked by plain code so nothing is taken on the model's word alone.
"""

import unicodedata
from collections.abc import Sequence

from hearth.words import fold_quotes, one_line

# A quote of at least MIN_EVIDENCE_WORDS words, or MIN_EVIDENCE_CHARS characters in
# writing without spaces, such as Japanese.
MIN_EVIDENCE_WORDS = 3
MIN_EVIDENCE_CHARS = 6
MAX_EVIDENCE_CHARS = 300

# Punctuation and brackets trimmed from around a quote before it is compared.
_QUOTE_TRIM = (
    " \"'.,;:!?-"
    "\N{IDEOGRAPHIC FULL STOP}\N{IDEOGRAPHIC COMMA}"
    "\N{LEFT CORNER BRACKET}\N{RIGHT CORNER BRACKET}"
)


def borne_out_by(evidence: str, texts: Sequence[str]) -> bool:
    """Whether `evidence` is a long enough quote from one of the `texts`."""
    if len(evidence) > MAX_EVIDENCE_CHARS:
        return False
    quote = normalized(evidence).strip(_QUOTE_TRIM)
    if not _long_enough(quote):
        return False
    return any(quote in normalized(text) for text in texts)


def quoted(evidence: str, texts: Sequence[str]) -> str | None:
    """`evidence` on one line, if the texts bear it out (see borne_out_by)."""
    evidence = one_line(evidence)
    return evidence if borne_out_by(evidence, texts) else None


def same_words(text: str, other: str) -> bool:
    """Whether two texts say the same, compared as quotes are (see normalized)."""
    return normalized(text) == normalized(other)


def _long_enough(quote: str) -> bool:
    if len(quote.split()) >= MIN_EVIDENCE_WORDS:
        return True
    unspaced = sum(1 for c in quote if unicodedata.east_asian_width(c) in ("W", "F"))
    return unspaced >= MIN_EVIDENCE_CHARS


def normalized(text: str) -> str:
    """A text as quotes are compared: NFKC (so full-width letters match ordinary ones),
    case-folded, quotation marks straightened and spacing made single."""
    text = fold_quotes(unicodedata.normalize("NFKC", text))
    return one_line(text.casefold())
