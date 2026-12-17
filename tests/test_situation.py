"""What is true for the resident right now, as situation.Situation works it out for
the loop's world and the Details page's alike."""

from dataclasses import fields
from types import SimpleNamespace

from fakes import NOW, TOWN
from gifting import BELL, CAKE

from hearth.mail.people import KEEPER
from hearth.making.works import Works
from hearth.records import Records
from hearth.situation import AbleToAll, Situation, place_notices
from hearth.town.clock import ManualClock
from hearth.town.finds import Finds
from hearth.town.gifts import Offerings
from hearth.town.moves import CONDITIONS


class TooTired(AbleToAll):
    """Able to do all of it but paint and make up tunes, as when the day's allowance
    no longer allows the big model."""

    def can_paint(self) -> bool:
        return False

    def can_play(self) -> bool:
        return False


class SaysYes:
    """Every record at once, saying yes to whatever it is asked; it holds `held`."""

    def __init__(self, held: object = None) -> None:
        self.held = lambda: held

    def __getattr__(self, name: str) -> object:
        return lambda *args: True


def test_every_condition_can_come_true_and_nothing_else_does():
    def true_holding(held):
        everything = SaysYes(held)
        records = Records(**{field.name: everything for field in fields(Records)})
        return Situation(TOWN, ManualClock(NOW), records).conditions()

    came_true = (
        true_holding(None)
        | true_holding(SimpleNamespace(wrong="its key sticks", gift=None))
        | true_holding(SimpleNamespace(wrong=None, gift="food"))
    )
    assert came_true == set(CONDITIONS)


def test_what_it_has_it_in_it_to_do_decides_the_room_to_paint_and_play(conn):
    records = Records(works=Works(conn))
    able = Situation(TOWN, ManualClock(NOW), records).conditions()
    assert {"room to paint", "room to play"} <= able
    tired = Situation(TOWN, ManualClock(NOW), records, TooTired()).conditions()
    assert not {"room to paint", "room to play"} & tired


# --- Gifts ------------------------------------------------------------------------


def left(conn, *gifts):
    """Finds with `gifts` left in the willow's hollow, anonymously, in that order."""
    finds = Finds(conn, [])
    offered = Offerings(conn).offer(KEEPER, NOW.date(), [(g, True) for g in gifts], NOW)
    for offering in offered:
        finds.leave_gift(offering, None, NOW)
    return finds


def conditions(finds):
    return Situation(TOWN, ManualClock(NOW), Records(finds=finds)).conditions()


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


def test_something_tucked_in_the_hollow_is_noticed_at_the_stream_and_from_the_garden(
    conn,
):
    finds = left(conn, BELL)
    tucked = "Something is tucked in the willow's hollow."
    from_afar = (
        "From here you can see something tucked in the willow's hollow on the path "
        "by the stream."
    )

    def noticed(place):
        return place_notices(TOWN, place, None, None, NOW, finds=finds)

    assert tucked in noticed("stream")
    assert from_afar not in noticed("stream")
    # The garden has the stream in sight; the workshop does not.
    assert from_afar in noticed("garden")
    assert tucked not in noticed("garden")
    assert not {tucked, from_afar} & set(noticed("workshop"))
    finds.take_waiting()
    for place in ("stream", "garden"):
        assert not {tucked, from_afar} & set(noticed(place))
