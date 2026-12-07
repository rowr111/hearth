"""Gifts in the loop (see loop.gifts): the day's gifts offered once a real day, to
the owner and to each friend seen watching at the front door, made with the day's
ideas, thought up once a real day; taking a gift out of the willow's hollow, keeping
it, turning it down, or washing food in the stream and eating it, and food still
held at bedtime eaten."""

import logging
from datetime import timedelta

from gifting import BELL, CAKE, FROG, ideas, many_ideas
from loop_town import AFTERNOON, TOWN, Prefer, feed, local

from hearth.loop import Loop
from hearth.loop.gifts import GIFT_COMPANY
from hearth.mail.people import KEEPER, People
from hearth.town.clock import ManualClock
from hearth.town.finds import Finds
from hearth.town.gifts import Offerings

LOOK = "look in the willow's hollow"
EAT = "wash the food in the stream and eat it"
KEEP = "keep what you found"
PUT_BACK = "put back what you found"


class Offerer:
    """Offers the same three gifts every day, keeping what it was told to avoid and
    the ideas it was given."""

    def __init__(self):
        self.avoided = []
        self.given = []

    def offer(self, avoid, rng, ideas=None):
        self.avoided.append(list(avoid))
        self.given.append(ideas)
        return [(CAKE, True), (BELL, False), (FROG, True)]


class IdeaMaker:
    """Thinks up the day's ideas (see gifting), with the theme given for each day it
    is asked, in turn, or none for None, or as many as the big model does with
    `many`; keeping the day it was asked for and the days of the ideas it was told
    were thought up lately."""

    def __init__(self, *themes, many=False):
        self.themes = list(themes)
        self.many = many
        self.asked = []

    def ideas(self, day, lately):
        self.asked.append((day, [before.day for before in lately]))
        theme = self.themes.pop(0)
        if theme is None:
            return None
        return many_ideas(day) if self.many else ideas(day, theme)


def unordered(day_s):
    """A day's ideas as what they hold, in any order, as they are kept shuffled."""
    return (
        day_s.day,
        {kind: sorted(names) for kind, names in day_s.examples.items()},
        sorted(day_s.themes),
    )


def hollow_loop(conn, mind, clock=None, place="stream", watching=None, idea_maker=None):
    """A loop at `place`, by the stream unless said, whose day's gifts are the three
    above; who is watching at the front door is whoever is in `watching`, a list, if
    it is given, and the day's ideas are thought up by `idea_maker`, if any."""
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
        idea_maker=idea_maker,
        watching=(lambda: frozenset(watching)) if watching is not None else None,
    )
    loop.world.state.location = place
    return loop, clock, finds, offerings


def leave(loop, finds, name, by=KEEPER):
    """Leave one of the owner's gifts today, by name, in the hollow, today's offered
    first if they are not yet, without the loop choosing anything."""
    loop.gifting.offer_today(loop.life.clock.now())
    [offering] = [o for o in loop.gifting.offerings.latest(KEEPER) if o.name == name]
    return finds.leave_gift(offering, by, AFTERNOON - timedelta(minutes=30))


def go(loop, clock, minutes):
    """Start what it chooses, and finish it."""
    loop.step()
    clock.advance(timedelta(minutes=minutes))
    loop.step()


# --- The day's gifts --------------------------------------------------------------


def test_the_owner_s_gifts_are_offered_once_at_the_day_s_first_tick(conn, caplog):
    caplog.set_level(logging.INFO, logger="hearth.loop.gifts")
    loop, clock, _, offerings = hollow_loop(conn, Prefer("skip stones"))
    loop.step()
    offered = offerings.latest(KEEPER)
    assert [o.name for o in offered] == [
        "a honey cake",
        "a brass bell",
        "a wind-up frog",
    ]
    assert [o.made_up for o in offered] == [True, False, True]
    assert offered[0].day == AFTERNOON.date()
    assert (
        "Today's gifts for the owner: a honey cake; a brass bell; a wind-up frog."
        in caplog.messages
    )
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
    assert offerings.latest(KEEPER)[0].day == AFTERNOON.date() + timedelta(days=1)


def test_a_friend_s_gifts_are_offered_once_a_day_when_first_seen_watching(conn, caplog):
    caplog.set_level(logging.INFO, logger="hearth.loop.gifts")
    people = People(conn)
    mossy, bea = people.add("Mossy", AFTERNOON), people.add("Bea", AFTERNOON)
    watching = []
    loop, clock, _, offerings = hollow_loop(
        conn, Prefer("skip stones"), watching=watching
    )
    loop.step()
    # No one is watching at the front door: the owner's alone.
    assert loop.gifting.offerer.avoided == [[]]
    assert offerings.latest(mossy.id) == []
    # The owner watching there changes nothing; two friends come, and each has
    # theirs, one a tick, as each may be a call to the model.
    watching += [KEEPER, mossy.id, bea.id]
    loop.step()
    assert len(loop.gifting.offerer.avoided) == 2
    loop.step()
    assert len(loop.gifting.offerer.avoided) == 3
    for friend in (mossy, bea):
        [cake, _, _] = offerings.latest(friend.id)
        assert (cake.giver, cake.day) == (friend.id, AFTERNOON.date())
        assert (
            f"Today's gifts for {friend.username}: a honey cake; a brass bell; a "
            "wind-up frog." in caplog.messages
        )
    # Only once a day, however long they watch.
    clock.advance(timedelta(hours=3))
    loop.step()
    assert len(loop.gifting.offerer.avoided) == 3
    # The next real day, Bea alone is watching: theirs are offered, told what they
    # were offered lately; Mossy keeps the last day's until they come back.
    watching.remove(mossy.id)
    clock.advance(timedelta(days=1))
    loop.step()
    loop.step()
    assert loop.gifting.offerer.avoided[-1] == [
        "a honey cake",
        "a brass bell",
        "a wind-up frog",
    ]
    assert offerings.latest(bea.id)[0].day == AFTERNOON.date() + timedelta(days=1)
    assert offerings.latest(mossy.id)[0].day == AFTERNOON.date()


def test_no_gifts_are_offered_to_a_friend_whose_invite_is_revoked(conn):
    people = People(conn)
    mossy = people.add("Mossy", AFTERNOON)
    people.revoke(mossy.id, AFTERNOON)
    loop, _, _, offerings = hollow_loop(
        conn, Prefer("skip stones"), watching=[mossy.id, "nobody"]
    )
    loop.step()
    loop.step()
    assert len(loop.gifting.offerer.avoided) == 1
    assert offerings.latest(mossy.id) == offerings.latest("nobody") == []


# --- The day's ideas --------------------------------------------------------------


def test_the_day_s_ideas_are_thought_up_once_before_its_first_gifts(conn, caplog):
    caplog.set_level(logging.INFO, logger="hearth.loop.gifts")
    mossy = People(conn).add("Mossy", AFTERNOON)
    watching = []
    making = IdeaMaker("the seaside", "autumn")
    loop, clock, _, offerings = hollow_loop(
        conn, Prefer("skip stones"), watching=watching, idea_maker=making
    )
    today = AFTERNOON.date()
    loop.step()
    assert making.asked == [(today, [])]
    kept = offerings.ideas_on(today)
    assert unordered(kept) == unordered(ideas(today, "the seaside"))
    assert "Today's gift ideas: 6 examples and 3 themes." in caplog.messages
    # A friend's gifts that day are made with the same, without asking again: as
    # few as a set is shown, each set is shown them all.
    watching.append(mossy.id)
    loop.step()
    assert loop.gifting.offerer.given == [kept, kept]
    assert len(making.asked) == 1
    # The next real day, new ones are thought up, told the last day's.
    clock.advance(timedelta(days=1))
    loop.step()
    tomorrow = today + timedelta(days=1)
    assert making.asked[1] == (tomorrow, [today])
    assert unordered(loop.gifting.offerer.given[-1]) == unordered(
        ideas(tomorrow, "autumn")
    )


def test_the_day_s_ideas_are_kept_in_a_random_order(conn):
    making = IdeaMaker("the seaside", many=True)
    loop, _, _, offerings = hollow_loop(conn, Prefer("skip stones"), idea_maker=making)
    loop.step()
    kept = offerings.ideas_on(AFTERNOON.date())
    thought_up = many_ideas(AFTERNOON.date())
    assert unordered(kept) == unordered(thought_up)
    assert kept.themes != thought_up.themes


def test_each_set_of_the_day_is_dealt_the_next_share_of_the_day_s_ideas(conn):
    mossy = People(conn).add("Mossy", AFTERNOON)
    watching = []
    loop, _, _, offerings = hollow_loop(conn, Prefer("skip stones"), watching=watching)
    day_s = offerings.keep_ideas(many_ideas(AFTERNOON.date()), AFTERNOON)
    loop.step()
    watching.append(mossy.id)
    loop.step()
    # The owner's first, then the friend's, each its own share.
    assert loop.gifting.offerer.given == [day_s.dealt(0), day_s.dealt(1)]
    assert not set(day_s.dealt(0).themes) & set(day_s.dealt(1).themes)


def test_the_day_s_ideas_kept_already_are_used_without_asking_again(conn):
    # As after hearth is restarted, the day's ideas thought up before it was.
    making = IdeaMaker()
    loop, _, _, offerings = hollow_loop(conn, Prefer("skip stones"), idea_maker=making)
    offerings.keep_ideas(ideas(AFTERNOON.date(), "wool"), AFTERNOON)
    loop.step()
    assert making.asked == []
    assert loop.gifting.offerer.given == [ideas(AFTERNOON.date(), "wool")]


def test_when_no_ideas_are_thought_up_the_latest_kept_are_used(conn):
    mossy = People(conn).add("Mossy", AFTERNOON)
    watching = []
    making = IdeaMaker(None)
    loop, _, _, offerings = hollow_loop(
        conn, Prefer("skip stones"), watching=watching, idea_maker=making
    )
    yesterday = ideas(AFTERNOON.date() - timedelta(days=1), "autumn")
    offerings.keep_ideas(yesterday, AFTERNOON)
    loop.step()
    # Asked once that day, even for a friend's gifts after.
    watching.append(mossy.id)
    loop.step()
    assert len(making.asked) == 1
    assert loop.gifting.offerer.given == [yesterday, yesterday]
    assert offerings.ideas_on(AFTERNOON.date()) is None


def test_with_no_ideas_ever_thought_up_the_gifts_are_made_without(conn):
    loop, _, _, offerings = hollow_loop(conn, Prefer("skip stones"))
    loop.step()
    assert loop.gifting.offerer.given == [None]
    assert len(offerings.latest(KEEPER)) == 3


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
    [cake] = offerings.offer(KEEPER, night.date(), [(CAKE, True)], night)
    finds.leave_gift(cake, KEEPER, night - timedelta(hours=2))
    finds.take_waiting()
    loop.step()  # goes to sleep with the cake in its paws
    assert finds.held() is None and finds.kept() == []
    assert "ate a honey cake at the end of the day, a gift from the Keeper" in feed(
        conn, "noticed"
    )
