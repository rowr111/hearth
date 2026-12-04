"""Fixation ceilings: no one word or idea may take over what the resident keeps.

Left to itself, a model comes back to the same few things again and again, until what
it keeps is mostly one idea worded many ways. Plain code stops that, after the model:
a new item is refused when it would make any content word appear in more than a
ceiling's worth of the items already held, or any pair of content words in more than
its pair ceiling. Counting pairs catches an idea spread across several words, which a
word ceiling alone lets through. Kept memories compete instead of being refused: a
new one may take the place of the weakest memory crowding it (see memory).

Content words are what an item is about: small words, and the words hearth itself
puts around a memory ("finished ...", "came to believe: ..."), never count, and
neither do names, such as the resident's own and the Keeper's.

Words are read in German and Japanese as well as English. Japanese has no spaces
between words, so its runs of kanji and of katakana count as its words, and its
hiragana, which mostly carries the grammar, is left out: a rough rule, but one that
needs no word splitter.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, groupby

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

# Small German words, with umlauts spelled out ("fuer", "ueber"), as words are read.
GERMAN_SMALL_WORDS = frozenset(
    [
        "aber",
        "alle",
        "alles",
        "als",
        "am",
        "an",
        "auch",
        "auf",
        "aus",
        "bei",
        "bin",
        "bist",
        "da",
        "dann",
        "das",
        "dass",
        "dein",
        "deine",
        "dem",
        "den",
        "der",
        "des",
        "dich",
        "die",
        "dir",
        "doch",
        "dort",
        "du",
        "durch",
        "ein",
        "eine",
        "einem",
        "einen",
        "einer",
        "eines",
        "er",
        "es",
        "etwas",
        "euch",
        "fuer",
        "ganz",
        "gestern",
        "habe",
        "haben",
        "hast",
        "hat",
        "hatte",
        "hatten",
        "heute",
        "hier",
        "ich",
        "ihm",
        "ihn",
        "ihnen",
        "ihr",
        "ihre",
        "im",
        "immer",
        "in",
        "ist",
        "ja",
        "jetzt",
        "kann",
        "kein",
        "keine",
        "keinen",
        "koennen",
        "mal",
        "mehr",
        "mein",
        "meine",
        "meinem",
        "meinen",
        "mich",
        "mir",
        "mit",
        "morgen",
        "muss",
        "nach",
        "nein",
        "nicht",
        "nichts",
        "nie",
        "noch",
        "nur",
        "ob",
        "oder",
        "ohne",
        "schon",
        "sehr",
        "sein",
        "seine",
        "sich",
        "sie",
        "sind",
        "so",
        "soll",
        "ueber",
        "um",
        "und",
        "uns",
        "unser",
        "unsere",
        "unter",
        "viel",
        "vom",
        "von",
        "vor",
        "war",
        "waren",
        "warum",
        "was",
        "weil",
        "wenn",
        "wer",
        "werden",
        "wie",
        "wieder",
        "will",
        "wir",
        "wird",
        "wo",
        "wurde",
        "zu",
        "zum",
        "zur",
    ]
)


@dataclass(frozen=True, slots=True)
class Ceiling:
    """How many held items one content word, or one pair of them, may appear in."""

    words: int
    pairs: int


# Kept memories, and the resident's own lines (and later its interests), of which
# there are only a few.
MEMORY_CEILING = Ceiling(words=4, pairs=2)
LINE_CEILING = Ceiling(words=2, pairs=1)
# Open threads may share an idea, as a project and a promise about the same pocket
# watch do, but at most two of them; between threads of the same kind LINE_CEILING
# applies, so one is not opened twice in other words.
THREAD_CEILING = Ceiling(words=3, pairs=2)
# What it has said about itself may come back to one thing, as a favorite color and a
# favorite flower do, but no one word or idea may fill the list.
SETTLED_CEILING = Ceiling(words=3, pairs=2)

# Plurals that add "es" after these endings drop all of it, as "watches", "dishes",
# "glasses" and "boxes" do. Not after "z": most such plurals are of words that end in
# "ze" ("prizes", "breezes").
ES_AFTER = ("ch", "sh", "ss", "x")

# A word is a run of letters, in any alphabet, with apostrophes inside it.
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
_APOSTROPHES = str.maketrans({"\u2018": "'", "\u2019": "'"})
# German umlauts are read as their usual spellings without them, so "Bruecke" and
# "Brucke" with an umlaut are the same word (and the word lists stay plain ASCII).
_UMLAUTS = str.maketrans(
    {
        "\N{LATIN SMALL LETTER A WITH DIAERESIS}": "ae",
        "\N{LATIN SMALL LETTER O WITH DIAERESIS}": "oe",
        "\N{LATIN SMALL LETTER U WITH DIAERESIS}": "ue",
    }
)

# Japanese, by code point: kanji and katakana carry what a text is about, hiragana
# mostly its grammar.
_HIRAGANA = (0x3040, 0x309F)
_KATAKANA = (0x30A0, 0x30FF)
_KANJI = ((0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF))


def content_words(text: str, names: Collection[str] = ()) -> frozenset[str]:
    """What a text is about: its words, folded to one case and spelling and made
    singular, without small words, hearth's own wording, or the words of `names`."""
    return _content(text, _name_words(names))


def content_words_in_order(text: str, names: Collection[str] = ()) -> tuple[str, ...]:
    """A text's content words (see content_words) in the order they first come."""
    return _content_in_order(text, _name_words(names))


def name_word(name: str) -> str | None:
    """The word that names a thing outright: the last content word of its name,
    which says most what it is, or None if it has none ("someone"). The same every
    time, even when one written word holds several ("pocket-watch")."""
    words = content_words_in_order(name)
    return words[-1] if words else None


def telling_words(
    wanted: frozenset[str], held: Collection[frozenset[str]], share: float
) -> frozenset[str]:
    """The words of `wanted` that tell items apart, given each item's content words
    `held`: those in at least one item and in at most `share` of them (or in only
    one), since a word nearly every item has is a reminder of nothing."""
    found_in = Counter(word for words in held for word in words & wanted)
    most = max(1.0, share * len(held))
    return frozenset(word for word in wanted if 0 < found_in[word] <= most)


def _content(text: str, exempt: frozenset[str]) -> frozenset[str]:
    return frozenset(_content_in_order(text, exempt))


# Recall works out the content words of every memory each time, and the same texts
# come up again and again, so the content words of the latest CONTENT_CACHED texts
# are kept.
CONTENT_CACHED = 65_536


@lru_cache(maxsize=CONTENT_CACHED)
def _content_in_order(text: str, exempt: frozenset[str]) -> tuple[str, ...]:
    skipped = SMALL_WORDS | GERMAN_SMALL_WORDS | HEARTH_WORDS | exempt
    words: dict[str, None] = {}  # a set that keeps the order words come in
    for word in _words(text):
        if _script(word[0]) != "other":
            if word not in exempt:
                words[word] = None  # Japanese: kept as it is
            continue
        word = word.removesuffix("'s")
        if "'" in word or word in SMALL_WORDS or word in GERMAN_SMALL_WORDS:
            continue  # contractions ("don't", "I'm") are all small words
        word = _singular(word)
        if len(word) > 2 and word not in skipped:
            words[word] = None
    return tuple(words)


def _words(text: str) -> Iterator[str]:
    """A text's words, folded: in one standard form (NFKC), case-folded, with
    umlauts spelled out. Japanese, written without spaces, gives its runs of kanji
    and of katakana as words, and leaves out its hiragana."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    folded = folded.translate(_APOSTROPHES).translate(_UMLAUTS)
    for word in _WORD.findall(folded):
        if all(_script(c) == "other" for c in word):
            yield word
            continue
        for script, run in groupby(word, key=_script):
            if script != "hiragana":
                yield "".join(run)


def _script(character: str) -> str:
    """Which kind of Japanese writing a character is, or "other"."""
    point = ord(character)
    if _HIRAGANA[0] <= point <= _HIRAGANA[1]:
        return "hiragana"
    if _KATAKANA[0] <= point <= _KATAKANA[1]:
        return "katakana"
    if any(low <= point <= high for low, high in _KANJI):
        return "kanji"
    return "other"


def over_ceiling(
    text: str, held: Iterable[str], ceiling: Ceiling, names: Collection[str] = ()
) -> str | None:
    """What adding `text` to the `held` items would push over the ceiling: a content
    word, or a pair of them joined by "and". None if nothing would."""
    crowded = crowding(text, held, ceiling, names)
    return crowded[0][0] if crowded else None


def crowding(
    text: str, held: Iterable[str], ceiling: Ceiling, names: Collection[str] = ()
) -> list[tuple[str, list[int]]]:
    """Everything adding `text` to the `held` items would push over the ceiling: each
    content word, or pair of them joined by "and", with the positions in `held` of
    the items it is already in. Words come first, each in order. Empty if nothing
    would go over."""
    exempt = _name_words(names)
    new = _content(text, exempt)
    with_word: defaultdict[str, list[int]] = defaultdict(list)
    with_pair: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
    for position, other in enumerate(held):
        shared = _content(other, exempt) & new
        for word in shared:
            with_word[word].append(position)
        for pair in _pairs(shared):
            with_pair[pair].append(position)
    crowded = [
        (word, with_word[word])
        for word in sorted(new)
        if len(with_word[word]) >= ceiling.words
    ]
    crowded += [
        (" and ".join(pair), with_pair[pair])
        for pair in _pairs(new)
        if len(with_pair[pair]) >= ceiling.pairs
    ]
    return crowded


def _name_words(names: Collection[str]) -> frozenset[str]:
    words = set()
    for name in names:
        for word in _words(name):
            if word not in SMALL_WORDS:
                words.add(_singular(word.removesuffix("'s")))
    return frozenset(words)


def _singular(word: str) -> str:
    """A rough singular, the same every time: enough to count "gears" as "gear", and
    "watches" as "watch". A few words that really end in "che", such as "cache",
    come out wrong ("cach"), and are rare."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("es") and word[:-2].endswith(ES_AFTER):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _pairs(words: Iterable[str]) -> Iterator[tuple[str, str]]:
    return combinations(sorted(words), 2)
