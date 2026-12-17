import pytest

from hearth.resident.evidence import borne_out_by, quoted, same_words

DAY = [
    "I hummed the whole time I fixed the lamp.",
    "read a note from the Keeper, for the first time",
    "The rain on the roof sounded like applause.",
]


# --- Evidence ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "evidence",
    [
        "hummed the whole time",
        "  Hummed   the WHOLE time.  ",
        '"the rain on the roof"',
        "sounded like applause",
        "I hummed the whole time I fixed the lamp.",
    ],
)
def test_evidence_is_a_quote_from_the_day(evidence):
    assert borne_out_by(evidence, DAY)


def test_curly_quotation_marks_count_as_straight_ones():
    assert borne_out_by("note from the Keeper", ["a note from the Keeper\u2019s desk"])
    assert borne_out_by("the Keeper\u2019s desk", ["a note from the Keeper's desk"])


@pytest.mark.parametrize(
    "evidence",
    [
        "",
        "hummed",
        "hummed the",
        "hummed while I fixed",  # not what it wrote
        "fixed the lamp. read a note",  # runs across two moments
        "hummed the whole time " * 20,  # far too long to be a quote
    ],
)
def test_evidence_that_is_not_a_quote_of_three_words_or_more_is_refused(evidence):
    assert not borne_out_by(evidence, DAY)


# --- Quotes and the same words ----------------------------------------------------


def test_a_quote_comes_back_on_one_line_if_the_day_bears_it_out():
    assert quoted("  hummed the\n whole time ", DAY) == "hummed the whole time"
    assert quoted("hummed while I fixed", DAY) is None


def test_the_same_words_are_compared_as_quotes_are():
    curly = chr(0x2019)
    wide_moths = "".join(chr(ord(letter) + 0xFEE0) for letter in "moths")
    assert same_words(f"The Keeper{curly}s  desk", "the keeper's desk")
    assert same_words(wide_moths, "moths")
    assert not same_words("moths", "moth")


# --- Other languages --------------------------------------------------------------

NEKO = "\N{CJK UNIFIED IDEOGRAPH-732B}"  # cat
GA = "\N{HIRAGANA LETTER GA}"
NIWA = "\N{CJK UNIFIED IDEOGRAPH-5EAD}"  # garden
NI = "\N{HIRAGANA LETTER NI}"
IRU = "\N{HIRAGANA LETTER I}\N{HIRAGANA LETTER RU}"
MARU = "\N{IDEOGRAPHIC FULL STOP}"
JAPANESE_DAY = [f"{NIWA}{NI}{NEKO}{GA}{IRU}{MARU}"]  # there is a cat in the garden


def test_a_quote_in_japanese_counts_its_characters():
    assert borne_out_by(f"{NIWA}{NI}{NEKO}{GA}{IRU}", JAPANESE_DAY)
    assert borne_out_by(f"{NIWA}{NI}{NEKO}{GA}{IRU}{MARU}", JAPANESE_DAY)
    assert not borne_out_by(f"{NEKO}{GA}{IRU}", JAPANESE_DAY)  # too short


def test_german_and_accented_letters_match_however_they_are_written():
    sharp_s = "\N{LATIN SMALL LETTER SHARP S}"
    assert borne_out_by("DIE STRASSE WAR NASS", [f"Die Stra{sharp_s}e war nass."])
    composed = "caf\N{LATIN SMALL LETTER E WITH ACUTE}"
    decomposed = "cafe\N{COMBINING ACUTE ACCENT}"
    assert borne_out_by(
        f"the {decomposed} by the stream", [f"the {composed} by the stream"]
    )
