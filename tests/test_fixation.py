import pytest

from hearth.fixation import (
    LINE_CEILING,
    MEMORY_CEILING,
    Ceiling,
    content_words,
    over_ceiling,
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


def test_names_and_possessives_never_count():
    straight = "The Keeper's gears, Juniper's lamp"
    curly = f"The Keeper{CURLY_APOSTROPHE}s gears"
    names = ["Juniper", "the Keeper"]
    assert content_words(straight, names) == {"gear", "lamp"}
    assert content_words(curly, names) == {"gear"}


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
