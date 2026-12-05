"""Gifts in the loop (see loop.gifts): the day's gifts offered once a real day,
taking a gift out of the willow's hollow, keeping it, turning it down, or washing
food in the stream and eating it, and food still held at bedtime eaten."""

from datetime import timedelta

from loop_town import AFTERNOON, TOWN, Prefer, feed, local

from hearth.loop import Loop
from hearth.loop.gifts import GIFT_COMPANY
from hearth.mail.people import KEEPER
from hearth.town.clock import ManualClock
from hearth.town.finds import Finds
from hearth.town.gifts import Gift, Offerings

CAKE = Gift("food", "a honey cake", "a honey cake wrapped in a fig leaf")
BELL = Gift("trinket", "a brass bell", "a brass bell on a red ribbon")
FROG = Gift("mend", "a wind-up frog", "a wind-up frog", "its key will not turn")

LOOK = "look in the willow's hollow"
EAT = "wash the food in the stream and eat it"
KEEP = "keep what you found"
PUT_BACK = "put back what you found"


class Offerer:
    """Offers the same three gifts every day, keeping what it was told to avoid."""

    def __init__(self):
        self.avoided = []

    def offer(self, avoid, rng):
        self.avoided.append(list(avoid))
        return [(CAKE, True), (BELL, False), (FROG, True)]


def hollow_loop(conn, mind, clock=None, place="stream"):
    """A loop at `place`, by the stream unless said, whose day's gifts are the three
    above."""
    clock = clock if clock is not None else ManualClock(AFTERNOON)
    finds = Finds(conn, [])
    offerings = Offerings(conn)
    loop = Loop(
        conn,
        TOWN,
        clock,
        mind,
        finds=finds,
        offerings=offerings,
        offerer=Offerer(),
    )
    loop.world.state.location = place
    return loop, clock, finds, offerings


def leave(loop, finds, name, by=KEEPER):
    """Leave one of today's gifts, by name, in the hollow, today's offered first if
    they are not yet, without the loop choosing anything."""
    loop.gifting.offer_today(loop.life.clock.now())
    [offering] = [o for o in loop.gifting.offerings.latest() if o.name == name]
    return finds.leave_gift(offering, by, AFTERNOON - timedelta(minutes=30))


def go(loop, clock, minutes):
    """Start what it chooses, and finish it."""
    loop.step()
    clock.advance(timedelta(minutes=minutes))
    loop.step()


# --- The day's gifts --------------------------------------------------------------


def test_the_day_s_gifts_are_offered_once_at_its_first_tick(conn):
    loop, clock, _, offerings = hollow_loop(conn, Prefer("skip stones"))
    loop.step()
    offered = offerings.latest()
    assert [o.name for o in offered] == [
        "a honey cake",
        "a brass bell",
        "a wind-up frog",
    ]
    assert [o.made_up for o in offered] == [True, False, True]
    assert offered[0].day == AFTERNOON.date()
    clock.advance(timedelta(hours=3))
    loop.step()
    assert loop.gifting.offerer.avoided == [[]]
    # The next real day, a new day's are offered, told what was offered lately.
    clock.advance(timedelta(days=1))
    loop.step()
    assert loop.gifting.offerer.avoided[1] == [
        "a honey cake",
        "a brass bell",
        "a wind-up frog",
    ]
    assert offerings.latest()[0].day == AFTERNOON.date() + timedelta(days=1)


# --- Taking a gift out ------------------------------------------------------------


def test_a_gift_is_taken_out_of_the_hollow_with_who_left_it(conn):
    loop, clock, finds, _ = hollow_loop(conn, Prefer(LOOK))
    leave(loop, finds, "a brass bell")
    assert "a gift in the hollow" in loop.world.conditions
    loop.needs.levels["company"] = 0.5
    go(loop, clock, 3)
    assert finds.held().name == "a brass bell"
    noticed = feed(conn, "noticed")
    assert (
        "found a brass bell on a red ribbon in the willow's hollow, left by the Keeper"
        in noticed
    )
    # Someone thought of it, whoever it was.
    assert loop.needs.levels["company"] < 0.5 - GIFT_COMPANY / 2
    [(person,)] = conn.execute(
        "SELECT person FROM memories WHERE text LIKE 'found %'"
    ).fetchall()
    assert person == KEEPER


def test_an_anonymous_gift_is_kept_saying_its_giver_did_not_say(conn):
    loop, clock, finds, _ = hollow_loop(conn, Prefer(KEEP, LOOK))
    leave(loop, finds, "a brass bell", by=None)
    go(loop, clock, 3)
    go(loop, clock, 2)
    assert [found.name for found in finds.kept()] == ["a brass bell"]
    noticed = feed(conn, "noticed")
    assert (
        "found a brass bell on a red ribbon in the willow's hollow, left by someone "
        "who didn't say" in noticed
    )
    assert "kept a brass bell, a gift from someone who didn't say" in noticed


def test_a_gift_can_be_turned_down(conn):
    loop, clock, finds, _ = hollow_loop(conn, Prefer(PUT_BACK, LOOK))
    leave(loop, finds, "a wind-up frog")
    go(loop, clock, 3)
    assert (
        "found a wind-up frog in the willow's hollow, left by the Keeper: its key will "
        "not turn" in feed(conn, "noticed")
    )
    go(loop, clock, 2)
    assert finds.held() is None and finds.kept() == []
    assert "turned down a wind-up frog, a gift from the Keeper" in feed(conn, "noticed")


# --- Food -------------------------------------------------------------------------


def test_food_is_washed_in_the_stream_and_eaten_never_kept(conn):
    loop, clock, finds, _ = hollow_loop(conn, Prefer(KEEP, EAT, LOOK))
    leave(loop, finds, "a honey cake")
    go(loop, clock, 3)
    assert "holding food" in loop.world.conditions
    assert "holding something to keep" not in loop.world.conditions
    go(loop, clock, 10)  # eating it, as keeping it is not on offer
    assert finds.held() is None and finds.kept() == []
    assert (
        "washed a honey cake in the stream and ate it, a gift from the Keeper"
        in feed(conn, "noticed")
    )


def test_food_still_held_at_bedtime_is_eaten(conn):
    night = local(2026, 11, 27, 23)
    loop, _, finds, offerings = hollow_loop(
        conn, Prefer("sleep"), ManualClock(night), place="home"
    )
    [cake] = offerings.offer(night.date(), [(CAKE, True)], night)
    finds.leave_gift(cake, KEEPER, night - timedelta(hours=2))
    finds.take_waiting()
    loop.step()  # goes to sleep with the cake in its paws
    assert finds.held() is None and finds.kept() == []
    assert "ate a honey cake at the end of the day, a gift from the Keeper" in feed(
        conn, "noticed"
    )
