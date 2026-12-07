"""Friendship (see mail.friendship): the real days a friend was in touch, by a note
the resident read or a gift by name, each counted once; what fades while they are
away, for good; the four levels; and what the resident is told."""

from datetime import timedelta

from fakes import NOW
from gifting import BELL

from hearth.mail.friendship import Friendship, Friendships, faded, standing, told
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.town.clock import ManualClock, Pace, TownClock
from hearth.town.finds import Finds
from hearth.town.gifts import Offerings

TODAY = NOW.date()
DAY = timedelta(days=1)


def wrote(conn, person, at, cleared=True, read=True):
    """A note from `person`, written at `at`: cleared (passed its check) and read
    by the resident, unless not."""
    letters = Letters(conn)
    note = letters.leave(person, at, "Hello, Juniper!")
    if person != KEEPER:
        letters.screened(note, cleared, at)
    if read:
        letters.mark_read([note], at)
    return note


def gave(conn, person, at):
    """A gift left in the hollow at `at`, by `person` (None: anonymously)."""
    [offering] = Offerings(conn).offer(KEEPER, at.date(), [(BELL, False)], at)
    return Finds(conn, ()).leave_gift(offering, person, at)


def test_each_real_day_in_touch_counts_once_however_much_happened_on_it(conn):
    mossy = People(conn).add("Mossy", NOW - 10 * DAY)
    for at in (NOW - 3 * DAY, NOW - 3 * DAY + timedelta(hours=1)):
        wrote(conn, mossy.id, at)
    gave(conn, mossy.id, NOW - 3 * DAY)
    wrote(conn, mossy.id, NOW - 2 * DAY)
    gave(conn, mossy.id, NOW)
    assert Friendships(conn, ManualClock(NOW)).of(mossy.id) == Friendship(
        standing=3, wrote=2, gave=2
    )


def test_only_notes_it_read_and_gifts_left_by_name_count(conn):
    people = People(conn)
    mossy = people.add("Mossy", NOW - 10 * DAY)
    friendships = Friendships(conn, ManualClock(NOW))
    # Not read yet, discarded by its check, read but taken down since, or anonymous.
    wrote(conn, mossy.id, NOW - 4 * DAY, read=False)
    wrote(conn, mossy.id, NOW - 3 * DAY, cleared=False, read=False)
    hidden = wrote(conn, mossy.id, NOW - 2 * DAY)
    Letters(conn).hide(hidden.id, NOW)
    gave(conn, None, NOW - DAY)
    # And the owner is no friend, so has none.
    wrote(conn, KEEPER, NOW)
    gave(conn, KEEPER, NOW)
    assert friendships.of(mossy.id) is None
    assert friendships.everyone() == {}
    # One it read, and theirs alone.
    wrote(conn, mossy.id, NOW)
    bea = people.add("Bea", NOW)
    assert friendships.everyone() == {mossy.id: Friendship(1, wrote=1, gave=0)}
    assert friendships.of(bea.id) is None


def test_days_are_real_days_though_the_town_s_run_faster(conn):
    mossy = People(conn).add("Mossy", NOW - DAY)
    # Eight times as fast: two town days pass in six real hours, the same real day.
    clock = TownClock(ManualClock(NOW), [Pace(NOW, NOW, 8.0)])
    wrote(conn, mossy.id, NOW)
    gave(conn, mossy.id, NOW + 2 * DAY)
    friendship = Friendships(conn, clock).of(mossy.id)
    assert friendship == Friendship(standing=1, wrote=1, gave=1)


def test_nothing_fades_for_two_weeks_away_then_a_day_s_worth_a_week():
    days = [TODAY - n * DAY for n in range(5)]
    assert standing(days, TODAY + 14 * DAY) == 5
    assert standing(days, TODAY + 20 * DAY) == 5
    assert standing(days, TODAY + 21 * DAY) == 4
    assert standing(days, TODAY + 28 * DAY) == 3
    assert standing(days, TODAY + 365 * DAY) == 0
    assert standing([], TODAY) == 0
    assert faded(TODAY, TODAY + 14 * DAY) == 0
    assert faded(TODAY, TODAY + 21 * DAY) == 1


def test_what_faded_is_gone_when_they_come_back():
    days = [TODAY - n * DAY for n in range(5)]
    # Away five weeks, three days' worth faded; back, a day more.
    back = TODAY + 35 * DAY
    assert standing([*days, back], back) == 3
    # A day of contact counts once, though it is given twice.
    assert standing([*days, *days], TODAY) == 5


def test_the_levels_come_at_one_five_fifteen_and_forty_days():
    levels = {
        days: Friendship(days, wrote=days, gave=0).level
        for days in (0, 1, 4, 5, 14, 15, 39, 40, 100)
    }
    assert levels == {
        0: None,
        1: "getting_to_know",
        4: "getting_to_know",
        5: "knows",
        14: "knows",
        15: "friend",
        39: "friend",
        40: "close_friend",
        100: "close_friend",
    }


def test_the_resident_is_told_how_well_it_knows_them_and_roughly_what_they_did():
    assert told("Mossy", Friendship(15, wrote=6, gave=2)) == (
        "Mossy is your friend: they have written to you on many days and left you "
        "gifts on a few days."
    )
    assert told("Mossy", Friendship(1, wrote=1, gave=0)) == (
        "You are getting to know Mossy: they have written to you on one day."
    )
    assert told("Bea", Friendship(40, wrote=0, gave=40)) == (
        "Bea is one of your close friends: they have left you gifts on many days."
    )
    # All of it faded.
    assert told("Mossy", Friendship(0, wrote=3, gave=0)) is None
