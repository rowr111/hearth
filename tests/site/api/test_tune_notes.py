"""A tune's notes, as the player asks for them by its number (see api.tunes)."""

from api_town import NOW

from hearth.making.works import Occasion, Works
from hearth.site.api.tunes import tune_notes


def test_a_tune_s_notes_come_timed_with_its_sounds_and_length(town):
    conn, _, _ = town
    works = Works(conn)
    song = (
        "sound flute\nunder sound pluck\ntempo 120\n# ticking\n"
        "melody D5:1 G5:1 rest:1 B5:1\nunder [G2 D3]:2"
    )
    ticking = works.tune("a ticking song", "Clock", song, Occasion(NOW, "workshop"))
    assert tune_notes(works, ticking.id) == {
        "sound": "flute",
        "underSound": "pluck",
        "seconds": 2.0,
        # At two beats a second; the rest left out, the under part from the start.
        "notes": [
            {"at": 0.0, "seconds": 0.5, "pitches": [74], "under": False},
            {"at": 0.5, "seconds": 0.5, "pitches": [79], "under": False},
            {"at": 1.5, "seconds": 0.5, "pitches": [83], "under": False},
            {"at": 0.0, "seconds": 1.0, "pitches": [43, 50], "under": True},
        ],
    }
    # On one sound, its under part is on it too.
    hush = works.tune(
        "a lullaby", "Hush", "sound bell\nmelody C4:4", Occasion(NOW, "workshop")
    )
    notes = tune_notes(works, hush.id)
    assert notes is not None
    assert (notes["sound"], notes["underSound"]) == ("bell", "bell")


def test_a_number_that_is_none_of_its_tunes_has_no_notes(town):
    conn, _, _ = town
    works = Works(conn)
    painting = works.painting(
        "a sketch", "Noon", "the sun", "circle 1 1 1 fill #000", Occasion(NOW, "x")
    )
    assert tune_notes(works, painting.id) is None
    assert tune_notes(works, painting.id + 1) is None
