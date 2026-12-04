"""What is true for the resident right now, as situation.Situation works it out for
the loop's world and the Details page's alike."""

from fakes import NOW, TOWN

from hearth.making.works import Works
from hearth.situation import AbleToAll, Situation, Tables
from hearth.town.clock import ManualClock


class TooTired(AbleToAll):
    """Able to do all of it but paint and make up tunes, as when the day's allowance
    no longer allows the big model."""

    def can_paint(self) -> bool:
        return False

    def can_play(self) -> bool:
        return False


def test_what_it_has_it_in_it_to_do_decides_the_room_to_paint_and_play(conn):
    tables = Tables(works=Works(conn))
    able = Situation(TOWN, ManualClock(NOW), tables).conditions()
    assert {"room to paint", "room to play"} <= able
    tired = Situation(TOWN, ManualClock(NOW), tables, TooTired()).conditions()
    assert not {"room to paint", "room to play"} & tired
