"""Fixation ceilings: no one word or idea may take over what the resident keeps.

Left to itself, a model comes back to the same few things again and again, until what
it keeps is mostly one idea worded many ways. Plain code stops that, after the model:
a new item is refused when it would make any content word appear in more than a
ceiling's worth of the items already held, or any pair of content words in more than
its pair ceiling. Counting pairs catches an idea spread across several words, which a
word ceiling alone lets through.

Content words are what an item is about: small words, and the words hearth itself
puts around a memory ("finished ...", "came to believe: ..."), never count, and
neither do names, such as the resident's own and the Keeper's.
"""

import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from itertools import combinations

# Small words that say nothing about what something is about.
SMALL_WORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "almost",
        "also",
        "always",
        "am",
        "among",
        "an",
        "and",
        "another",
        "any",
        "are",
        "around",
        "as",
        "at",
        "away",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "done",
        "down",
        "during",
        "each",
        "either",
        "else",
        "enough",
        "even",
        "ever",
        "every",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "least",
        "less",
        "let",
        "like",
        "me",
        "more",
        "most",
        "much",
        "must",
        "my",
        "myself",
        "near",
        "never",
        "next",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "often",
        "on",
        "once",
        "one",
        "only",
        "onto",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "quite",
        "rather",
        "really",
        "same",
        "shall",
        "she",
        "should",
        "since",
        "so",
        "some",
        "still",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "though",
        "through",
        "to",
        "too",
        "toward",
        "towards",
        "under",
        "until",
        "up",
        "upon",
        "us",
        "very",
        "was",
        "we",
        "well",
        "were",
        "what",
        "when",
        "where",
        "whether",
        "which",
        "while",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "within",
        "without",
        "would",
        "yes",
        "yet",
        "you",
        "your",
        "yours",
        "yourself",
        "get",
        "got",
        "go",
        "goes",
        "going",
        "gone",
        "went",
        "come",
        "comes",
        "coming",
        "came",
        "take",
        "takes",
        "taking",
        "took",
        "make",
        "makes",
        "making",
        "made",
        "put",
        "seem",
        "seemed",
        "feel",
        "feels",
        "feeling",
        "felt",
        "know",
        "knew",
        "think",
        "thought",
        "want",
        "wanted",
        "keep",
        "kept",
        "try",
        "tried",
        "something",
        "anything",
        "nothing",
        "everything",
        "someone",
        "little",
        "bit",
        "lot",
        "way",
        "back",
        "first",
        "last",
        "today",
        "tonight",
        "yesterday",
        "tomorrow",
        "morning",
        "afternoon",
        "evening",
        "night",
        "day",
        "time",
    ]
)

# Words hearth itself puts around memories and the resident's lines, which say
# nothing about what they are about.
HEARTH_WORDS = frozenset(
    [
        "finished",
        "started",
        "believe",
        "learned",
        "changed",
        "mind",
        "wrote",
        "answered",
        "read",
        "reread",
        "diary",
        "entry",
        "written",
        "pinned",
        "noticeboard",
        "wish",
        "question",
        "note",
        "ease",
        "found",
        "saw",
        "carried",
        "turned",
        "paw",
        "answer",
        "promise",
    ]
)


@dataclass(frozen=True, slots=True)
class Ceiling:
    """How many held items one content word, or one pair of them, may appear in."""

    words: int
    pairs: int


# Kept memories (Pino's numbers), and the resident's own lines (and later its
# interests), of which there are only a few.
MEMORY_CEILING = Ceiling(words=4, pairs=2)
LINE_CEILING = Ceiling(words=2, pairs=1)
# Open threads may share an idea, as a project and a promise about the same pocket
# watch do, but at most two of them; between threads of the same kind LINE_CEILING
# applies, so one is not opened twice in other words.
THREAD_CEILING = Ceiling(words=3, pairs=2)

_WORD = re.compile(r"[a-z]+(?:'[a-z]+)*")
_APOSTROPHES = str.maketrans({"\u2018": "'", "\u2019": "'"})


def content_words(text: str, names: Collection[str] = ()) -> frozenset[str]:
    """What a text is about: its words, lower-cased and singular, without small
    words, hearth's own wording, or the words of `names`."""
    return _content(text, _name_words(names))


def _content(text: str, exempt: frozenset[str]) -> frozenset[str]:
    skipped = SMALL_WORDS | HEARTH_WORDS | exempt
    words = set()
    for word in _WORD.findall(text.translate(_APOSTROPHES).lower()):
        word = word.removesuffix("'s")
        if "'" in word or word in SMALL_WORDS:
            continue  # contractions ("don't", "I'm") are all small words
        word = _singular(word)
        if len(word) > 2 and word not in skipped:
            words.add(word)
    return frozenset(words)


def over_ceiling(
    text: str, held: Iterable[str], ceiling: Ceiling, names: Collection[str] = ()
) -> str | None:
    """What adding `text` to the `held` items would push over the ceiling: a content
    word, or a pair of them joined by "and". None if nothing would."""
    exempt = _name_words(names)
    new = _content(text, exempt)
    word_counts: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    for other in held:
        shared = _content(other, exempt) & new
        word_counts.update(shared)
        pair_counts.update(_pairs(shared))
    for word in sorted(new):
        if word_counts[word] >= ceiling.words:
            return word
    for pair in _pairs(new):
        if pair_counts[pair] >= ceiling.pairs:
            return " and ".join(pair)
    return None


def _name_words(names: Collection[str]) -> frozenset[str]:
    words = set()
    for name in names:
        for word in _WORD.findall(name.translate(_APOSTROPHES).lower()):
            if word not in SMALL_WORDS:
                words.add(_singular(word.removesuffix("'s")))
    return frozenset(words)


def _singular(word: str) -> str:
    """A rough singular, the same every time: enough to count "gears" as "gear"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _pairs(words: Iterable[str]) -> Iterator[tuple[str, str]]:
    return combinations(sorted(words), 2)
