import pytest

from hearth.remembering.fixation import (
    LINE_CEILING,
    MEMORY_CEILING,
    Ceiling,
    content_words,
    content_words_in_order,
    crowding,
    over_ceiling,
    telling_words,
    too_close,
)

CURLY_APOSTROPHE = chr(0x2019)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        (
            "finished tinkering at the workbench, for the first time",
            {"tinkering", "workbench"},
        ),
        ('came to believe: "Naps restore me."', {"nap", "restore"}),
        ('pinned a wish on the noticeboard: "I wish for a pond."', {"pond"}),
        ("I don't think it's raining again", {"raining"}),
        ("The gears and the GEAR", {"gear"}),
        ("glass berries", {"glass", "berry"}),
    ],
)
def test_content_words_are_what_a_text_is_about(text, words):
    assert content_words(text) == words


@pytest.mark.parametrize(
    ("plural", "singular"),
    [
        ("watches", "watch"),
        ("benches", "bench"),
        ("dishes", "dish"),
        ("glasses", "glass"),
        ("boxes", "box"),
        ("axes", "axe"),  # too short for the "es" rule
        ("prizes", "prize"),  # not after "z"
        ("gears", "gear"),
        ("berries", "berry"),
    ],
)
def test_a_plural_and_its_singular_are_the_same_word(plural, singular):
    assert content_words(plural) == content_words(singular) == {singular}


def test_telling_words_are_in_some_items_but_not_most():
    held = [
        frozenset({"stream", "heron"}),
        frozenset({"stream", "reed"}),
        frozenset({"stream", "stone"}),
        frozenset({"lamp"}),
    ]
    wanted = frozenset({"stream", "heron", "moon"})
    assert telling_words(wanted, held, 0.5) == {"heron"}
    assert telling_words(wanted, held, 0.75) == {"stream", "heron"}
    assert telling_words(frozenset({"heron"}), held[:1], 0.25) == {"heron"}


def test_names_and_possessives_never_count():
    straight = "The Keeper's gears, Juniper's lamp"
    curly = f"The Keeper{CURLY_APOSTROPHE}s gears"
    names = ["Juniper", "the Keeper"]
    assert content_words(straight, names) == {"gear", "lamp"}
    assert content_words(curly, names) == {"gear"}


def test_each_set_of_names_leaves_out_its_own_words_however_given():
    text = "Juniper and Mossy mended the lamp"
    assert content_words(text, ["Juniper", "the Keeper"]) == {"mossy", "mended", "lamp"}
    assert content_words(text, ("the Keeper", "Juniper")) == {"mossy", "mended", "lamp"}
    assert content_words(text, {"Mossy"}) == {"juniper", "mended", "lamp"}


def test_one_word_may_own_only_so_many_items():
    held = [f"the clock, part {part}" for part in ("one", "two", "three", "four")]
    assert over_ceiling("I wound the clock", held[:3], MEMORY_CEILING) is None
    assert over_ceiling("I wound the clock", held, MEMORY_CEILING) == "clock"


def test_a_pair_of_words_may_own_fewer():
    held = ["the clock spring snapped", "found a clock spring at last"]
    assert over_ceiling("wound the clock spring", held[:1], MEMORY_CEILING) is None
    assert over_ceiling("wound the clock spring", held, MEMORY_CEILING) == (
        "clock and spring"
    )


def test_names_are_left_out_of_the_count():
    held = [f"the Keeper wrote about {thing}" for thing in "abcdefgh"]
    assert (
        over_ceiling("the Keeper smiled", held, MEMORY_CEILING, ["the Keeper"]) is None
    )
    assert over_ceiling("the Keeper smiled", held, MEMORY_CEILING) == "keeper"


def test_lines_have_a_tighter_ceiling():
    assert LINE_CEILING == Ceiling(words=2, pairs=1)
    held = ["I love the rain."]
    assert over_ceiling("Rain makes me hum.", held, LINE_CEILING) is None
    assert (
        over_ceiling("I love the rain so much.", held, LINE_CEILING) == "love and rain"
    )


def test_nothing_held_means_nothing_is_over():
    assert over_ceiling("anything at all", [], MEMORY_CEILING) is None


# --- Other languages --------------------------------------------------------------

U_UMLAUT = "\N{LATIN SMALL LETTER U WITH DIAERESIS}"
NEKO = "\N{CJK UNIFIED IDEOGRAPH-732B}"  # cat
NIWA = "\N{CJK UNIFIED IDEOGRAPH-5EAD}"  # garden
GA = "\N{HIRAGANA LETTER GA}"
NI = "\N{HIRAGANA LETTER NI}"
IRU = "\N{HIRAGANA LETTER I}\N{HIRAGANA LETTER RU}"
COFFEE = (
    "\N{KATAKANA LETTER KO}\N{KATAKANA-HIRAGANA PROLONGED SOUND MARK}"
    "\N{KATAKANA LETTER HI}\N{KATAKANA-HIRAGANA PROLONGED SOUND MARK}"
)


def test_german_small_words_are_left_out_and_umlauts_spelled_out():
    text = f"Die Uhren in der Werkstatt, {U_UMLAUT}ber die Br{U_UMLAUT}cke"
    assert content_words(text) == {"uhren", "werkstatt", "bruecke"}
    assert content_words("die Bruecke") == content_words(f"die Br{U_UMLAUT}cke")


def test_japanese_keeps_kanji_and_katakana_and_leaves_out_hiragana():
    assert content_words(f"{NIWA}{NI}{NEKO}{GA}{IRU}") == {NIWA, NEKO}
    assert content_words(f"{COFFEE}{GA}{IRU}") == {COFFEE}


def test_content_words_can_be_had_in_the_order_they_come_each_once():
    text = "The old pocket-watch, and the other watch by the stream"
    assert content_words_in_order(text) == ("old", "pocket", "watch", "stream")
    assert content_words_in_order(f"{NIWA}{NI}{NEKO}{GA}{IRU}") == (NIWA, NEKO)


def test_the_ceiling_works_in_japanese_too():
    held = [f"{NEKO}{GA}{IRU}"] * 4
    assert over_ceiling(f"{NIWA}{NI}{NEKO}", held[:3], MEMORY_CEILING) is None
    assert over_ceiling(f"{NIWA}{NI}{NEKO}", held, MEMORY_CEILING) == NEKO


def test_crowding_says_what_is_over_and_which_items_hold_it():
    held = [
        "wound the clock",
        "dusted the clock",
        "fixed the brass clock",
        "polished the brass clock",
        "watched the rain",
    ]
    tight = Ceiling(words=4, pairs=2)
    assert crowding("oiled the brass clock", held, tight) == [
        ("clock", [0, 1, 2, 3]),
        ("brass and clock", [2, 3]),
    ]
    assert crowding("watched the snow", held, tight) == []
    assert over_ceiling("oiled the brass clock", held, tight) == "clock"


def test_a_text_that_is_one_of_the_others_or_much_like_one_is_too_close():
    recent = ["a jar of screws tipped over and scattered across the floor"]
    assert too_close(recent[0], recent)
    assert too_close("a jar of screws tipped over", recent)
    assert not too_close("a robin sang on the mossy wall", recent)
    assert not too_close("a robin sang on the mossy wall", [])
