"""A piece of its writing, whole, as the app asks for it when one is opened."""

from datetime import timedelta

import pytest
from api_town import NOW, in_japanese, translate

from hearth.making.works import Occasion, Works
from hearth.site.api.writing import writing


def test_a_piece_on_its_own_comes_whole(town):
    conn, owner, visitor = town
    poem = Works(conn).piece(
        "a poem", "Moss", "Moss on the stones\nrain.", Occasion(NOW, "home")
    )
    for context in (owner, visitor):
        shown = writing(context, str(poem.id))
        assert shown["parts"] == [
            {
                "title": {"text": "Moss"},
                "part": None,
                "said": {"text": "Moss on the stones\nrain."},
            }
        ]
        assert shown["shown"] == 0


def test_a_part_of_a_serial_comes_with_every_part_opening_at_itself(town):
    conn, owner, _ = town
    works = Works(conn)
    first = works.start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "It began.",
        Occasion(NOW - timedelta(days=1), "home"),
    )
    second = works.next_part(
        1, "The Bridge", "Then.", "A lamp, a bridge.", Occasion(NOW, "home")
    )
    for part, opens in ((first, 0), (second, 1)):
        shown = writing(owner, str(part.id))
        assert [part["title"]["text"] for part in shown["parts"]] == [
            "The Lamp",
            "The Bridge",
        ]
        assert shown["parts"][1]["part"] == "Part 2 of The Lantern Keeper"
        assert shown["parts"][1]["said"] == {"text": "Then."}
        assert shown["shown"] == opens


def test_it_comes_translated_as_far_as_the_translations_go(town):
    conn, owner, _ = town
    poem = Works(conn).piece(
        "a poem", "Moss", "Moss on the stones.", Occasion(NOW, "home")
    )
    translate(conn, "Moss on the stones.", ja="ishi no ue no koke.")
    [part] = writing(in_japanese(owner), str(poem.id))["parts"]
    assert part["said"] == {"text": "ishi no ue no koke."}
    # Its title, not yet translated, as written, marked English.
    assert part["title"] == {"text": "Moss", "lang": "en"}


@pytest.mark.parametrize("number", ["", "0", "07", "x", "-1", "99", "2"])
def test_nothing_comes_for_a_number_that_is_none_of_its_writing(town, number):
    conn, owner, _ = town
    works = Works(conn)
    works.piece("a poem", "Moss", "Moss on the stones.", Occasion(NOW, "home"))
    # The second work is a painting, whose text is its picture.
    works.painting(
        "a sketch", "Sun", "the sun", "circle 1 1 1 fill #000000", Occasion(NOW, "home")
    )
    shown = writing(owner, number)
    assert (shown["parts"], shown["shown"]) == ([], 0)
