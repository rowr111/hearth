"""What is true for the resident right now, as situation.Situation works it out for
the loop's world and the Details page's alike."""

from fakes import NOW, TOWN

from hearth.making.works import Works
from hearth.situation import AbleToAll, Situation, Tables, place_notices
from hearth.town.clock import ManualClock
from hearth.town.finds import Finds
from hearth.town.gifts import Gift, Offerings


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


# --- Gifts ------------------------------------------------------------------------

CAKE = Gift("food", "a honey cake", "a honey cake wrapped in a fig leaf")
BELL = Gift("trinket", "a brass bell", "a brass bell on a red ribbon")


def left(conn, *gifts):
    """Finds with `gifts` left in the willow's hollow, anonymously, in that order."""
    finds = Finds(conn, [])
    offered = Offerings(conn).offer(NOW.date(), [(g, True) for g in gifts], NOW)
    for offering in offered:
        finds.leave_gift(offering, None, NOW)
    return finds


def conditions(finds):
    return Situation(TOWN, ManualClock(NOW), Tables(finds=finds)).conditions()


def test_a_gift_in_the_hollow_can_be_taken_only_with_free_paws(conn):
    finds = left(conn, CAKE, BELL)
    assert "a gift in the hollow" in conditions(finds)
    finds.take_waiting()  # the cake
    holding = conditions(finds)
    assert "a gift in the hollow" not in holding
    # Food is eaten or put back, never kept.
    assert {"holding a find", "holding food"} <= holding
    assert "holding something to keep" not in holding
    finds.eat_held(NOW)
    finds.take_waiting()  # the bell
    assert {"holding a find", "holding something to keep"} <= conditions(finds)
    assert "holding food" not in conditions(finds)


def test_something_tucked_in_the_hollow_is_noticed_at_the_stream_only(conn):
    finds = left(conn, BELL)
    tucked = "Something is tucked in the willow's hollow."
    assert tucked in place_notices(TOWN, "stream", None, None, NOW, finds=finds)
    assert tucked not in place_notices(TOWN, "garden", None, None, NOW, finds=finds)
    finds.take_waiting()
    assert tucked not in place_notices(TOWN, "stream", None, None, NOW, finds=finds)
