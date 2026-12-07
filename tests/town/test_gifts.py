import random
from datetime import date, datetime, timedelta

import pytest
from gifting import BELL, CAKE, FROG, ideas, many_ideas

from hearth.mail.people import KEEPER
from hearth.town.gifts import (
    EACH_KIND,
    EXAMPLES_SHOWN,
    GIFT_KINDS,
    GIFTS_FILE,
    IDEAS_WITHIN,
    OFFERED_WITHIN,
    THEMES_SHOWN,
    Gift,
    GiftsError,
    Offerings,
    load_gifts,
    parse_gifts,
    pick_listed,
)

DAY = date(2026, 12, 5)
NOW = datetime(2026, 12, 5, 9).astimezone()
# A friend, by the internal key a person's id would be.
MOSSY = "mossy"

# With the shared cake, bell and frog (see gifting), two of each kind.
PEAR = Gift("food", "a pear", "a pear with a long curly stem")
CRANE = Gift("trinket", "a paper crane", "a paper crane folded from yellow paper")
KITE = Gift("mend", "a little kite", "a little kite", "its cross stick is loose")
SIX = [CAKE, PEAR, BELL, CRANE, FROG, KITE]


def offered(*gifts, made_up=False):
    return [(gift, made_up) for gift in gifts]


# --- The list ---------------------------------------------------------------------


def test_the_real_list_loads_with_enough_of_every_kind():
    gifts = load_gifts(GIFTS_FILE)
    for kind in GIFT_KINDS:
        assert sum(gift.kind == kind for gift in gifts) >= EACH_KIND
    # Only something to mend, and every one, says what is wrong with it.
    assert all((gift.kind == "mend") == (gift.wrong is not None) for gift in gifts)


def entry(**changes):
    return {"kind": "food", "name": "a pear", "text": "a pear on a leaf"} | changes


def enough(*entries):
    """`entries`, with enough of every kind besides to be a list."""
    others = [
        entry(name=f"a {kind} {number}", kind=kind)
        | ({"wrong": "it is bent"} if kind == "mend" else {})
        for kind in GIFT_KINDS
        for number in range(EACH_KIND)
    ]
    return {"gifts": [*entries, *others]}


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (entry(kind="book"), "'kind' must be one of"),
        (entry(name=""), "'name' must be some text"),
        (entry(text=None), "'text' must be some text"),
        (entry(kind="mend"), "'wrong' must be some text"),
        (entry(wrong="it is bruised"), "only something to mend says"),
        ("a pear", "a gift must be a table"),
    ],
)
def test_mistakes_in_the_list_are_explained(raw, message):
    with pytest.raises(GiftsError, match=message):
        parse_gifts(enough(raw))


def test_two_gifts_cannot_share_a_name_and_every_kind_needs_enough():
    with pytest.raises(GiftsError, match="share a name"):
        parse_gifts(enough(entry(), entry()))
    with pytest.raises(GiftsError, match="these have fewer"):
        parse_gifts({"gifts": [entry()]})


def test_the_list_gives_ones_unlike_what_to_avoid_when_it_can():
    rng = random.Random(1)
    assert pick_listed(SIX, "food", 1, ["a honey cake"], rng) == [PEAR]
    # Only when there are too few others is one like them given.
    picked = pick_listed(SIX, "food", 2, ["a honey cake"], rng)
    assert sorted(gift.name for gift in picked) == ["a honey cake", "a pear"]
    # Never more than are listed.
    assert len(pick_listed(SIX, "food", 3, [], rng)) == 2


# --- The day's offerings ----------------------------------------------------------


def test_a_day_s_offerings_are_kept_once_in_their_order(conn):
    offerings = Offerings(conn)
    assert offerings.latest(KEEPER) == []
    first = offerings.offer(KEEPER, DAY, offered(*SIX, made_up=True), NOW)
    assert [o.name for o in first] == [gift.name for gift in SIX]
    assert first[4].wrong == "its key will not turn"
    assert all(o.made_up and o.day == DAY and o.giver == KEEPER for o in first)
    # Offered again that day, the first stay.
    again = offerings.offer(KEEPER, DAY, offered(PEAR, CAKE), NOW)
    assert again == first == offerings.on(KEEPER, DAY) == offerings.latest(KEEPER)


def test_each_giver_is_offered_gifts_of_their_own(conn):
    offerings = Offerings(conn)
    owners = offerings.offer(KEEPER, DAY, offered(CAKE, BELL), NOW)
    # The same gift may be offered to two givers the same day.
    theirs = offerings.offer(MOSSY, DAY, offered(CAKE, CRANE), NOW)
    assert [o.giver for o in theirs] == [MOSSY, MOSSY]
    assert offerings.on(KEEPER, DAY) == offerings.latest(KEEPER) == owners
    assert offerings.on(MOSSY, DAY) == offerings.latest(MOSSY) == theirs
    assert theirs[0].id != owners[0].id
    assert offerings.latest("bea") == []


def test_each_giver_s_latest_day_s_offerings_are_the_ones_that_may_be_left(conn):
    offerings = Offerings(conn)
    yesterday = offerings.offer(KEEPER, date(2026, 12, 4), offered(CAKE, BELL), NOW)
    theirs = offerings.offer(MOSSY, date(2026, 12, 3), offered(FROG), NOW)
    assert offerings.to_leave(yesterday[0].id) == yesterday[0]
    today = offerings.offer(KEEPER, DAY, offered(PEAR, CRANE), NOW)
    assert [o.name for o in offerings.latest(KEEPER)] == ["a pear", "a paper crane"]
    assert offerings.to_leave(yesterday[0].id) is None
    assert offerings.to_leave(today[1].id) == today[1]
    assert offerings.to_leave(999) is None
    # A giver's last day's stay theirs to leave, however lately others had theirs.
    assert offerings.latest(MOSSY) == theirs
    assert offerings.to_leave(theirs[0].id) == theirs[0]


def test_what_a_giver_was_offered_lately_is_not_offered_them_again(conn):
    offerings = Offerings(conn)
    offerings.offer(KEEPER, DAY - OFFERED_WITHIN - OFFERED_WITHIN, offered(FROG), NOW)
    offerings.offer(KEEPER, DAY - OFFERED_WITHIN, offered(CAKE, BELL), NOW)
    offerings.offer(KEEPER, date(2026, 12, 4), offered(PEAR, CAKE), NOW)
    offerings.offer(KEEPER, DAY, offered(KITE), NOW)
    # What others were offered is theirs.
    offerings.offer(MOSSY, date(2026, 12, 4), offered(CRANE), NOW)
    lately = ["a honey cake", "a brass bell", "a pear"]
    assert offerings.offered_lately(KEEPER, DAY) == lately
    assert offerings.offered_lately(MOSSY, DAY) == ["a paper crane"]


def test_each_giver_leaves_each_of_their_latest_day_s_offerings_once(conn):
    offerings = Offerings(conn)
    [cake, bell] = offerings.offer(KEEPER, date(2026, 12, 4), offered(CAKE, BELL), NOW)
    assert offerings.left_by(KEEPER) == frozenset()
    assert offerings.mark_left(cake, KEEPER, NOW) is True
    assert offerings.mark_left(cake, KEEPER, NOW) is False
    # Another giver leaves theirs apart.
    assert offerings.mark_left(cake, MOSSY, NOW) is True
    assert offerings.left_by(KEEPER) == {cake.id}
    assert offerings.mark_left(bell, KEEPER, NOW) is True
    assert offerings.left_by(KEEPER) == {cake.id, bell.id}
    # Another giver's new day's change nothing of the owner's.
    offerings.offer(MOSSY, DAY, offered(KITE), NOW)
    assert offerings.left_by(KEEPER) == {cake.id, bell.id}
    # Once a new day's are offered them, those are the ones that count.
    [pear, _] = offerings.offer(KEEPER, DAY, offered(PEAR, CRANE), NOW)
    assert offerings.left_by(KEEPER) == frozenset()
    offerings.mark_left(pear, KEEPER, NOW)
    assert offerings.left_by(KEEPER) == {pear.id}


# --- The day's ideas --------------------------------------------------------------


def test_a_day_s_ideas_are_kept_once(conn):
    offerings = Offerings(conn)
    assert offerings.ideas_on(DAY) is None
    assert offerings.latest_ideas() is None
    first = ideas(DAY, "the seaside")
    assert offerings.keep_ideas(first, NOW) == first
    # Thought up again that day, the first stay.
    assert offerings.keep_ideas(ideas(DAY, "autumn"), NOW) == first
    assert offerings.ideas_on(DAY) == offerings.latest_ideas() == first


def test_the_latest_ideas_and_those_of_the_days_before_not_to_repeat(conn):
    offerings = Offerings(conn)
    for days_ago in (IDEAS_WITHIN.days + 1, IDEAS_WITHIN.days, 3, 1):
        offerings.keep_ideas(ideas(DAY - timedelta(days=days_ago), f"{days_ago}"), NOW)
    assert offerings.ideas_on(DAY) is None
    assert offerings.latest_ideas() == ideas(DAY - timedelta(days=1), "1")
    assert [day.themes[0] for day in offerings.ideas_lately(DAY)] == ["1", "3", "7"]
    # The day's own are not among those before it.
    offerings.keep_ideas(ideas(DAY), NOW)
    assert offerings.latest_ideas() == ideas(DAY)
    assert len(offerings.ideas_lately(DAY)) == 3


def test_each_set_of_the_day_is_dealt_the_next_share_of_its_ideas():
    many = many_ideas(DAY)
    dealt = [many.dealt(turn) for turn in range(8)]
    for share in dealt:
        assert share.day == DAY
        assert all(len(share.examples[kind]) == EXAMPLES_SHOWN for kind in GIFT_KINDS)
        assert len(share.themes) == THEMES_SHOWN
    assert dealt[0].themes == ("theme 0", "theme 1", "theme 2")
    assert dealt[1].examples["food"] == ("a food idea 2", "a food idea 3")
    # The day's first sets share none: 5 sets' examples and 6 sets' themes.
    for kind in GIFT_KINDS:
        firsts = [name for share in dealt[:5] for name in share.examples[kind]]
        assert len(set(firsts)) == len(firsts)
    themes = [theme for share in dealt[:6] for theme in share.themes]
    assert len(set(themes)) == len(themes)
    # Then round again from the start, the themes not as they were.
    assert dealt[6].themes == ("theme 18", "theme 19", "theme 0")
    assert dealt[5].examples == dealt[0].examples
    assert len({share.themes for share in dealt}) == len(dealt)


def test_ideas_no_more_than_a_set_is_shown_are_all_dealt_to_each():
    few = ideas(DAY)
    assert few.dealt(0) == few.dealt(3) == few


def test_shuffled_ideas_are_the_same_ideas_in_another_order():
    many = many_ideas(DAY)
    shuffled = many.shuffled(random.Random(1))
    assert shuffled.day == DAY
    assert shuffled.themes != many.themes
    assert sorted(shuffled.themes) == sorted(many.themes)
    for kind in GIFT_KINDS:
        assert sorted(shuffled.examples[kind]) == sorted(many.examples[kind])


def test_how_many_givers_were_offered_gifts_on_a_day(conn):
    offerings = Offerings(conn)
    assert offerings.givers_on(DAY) == 0
    offerings.offer(KEEPER, DAY, offered(CAKE, BELL), NOW)
    offerings.offer(MOSSY, DAY, offered(FROG), NOW)
    offerings.offer(MOSSY, DAY - timedelta(days=1), offered(CAKE), NOW)
    assert offerings.givers_on(DAY) == 2
    assert offerings.givers_on(DAY - timedelta(days=1)) == 1
