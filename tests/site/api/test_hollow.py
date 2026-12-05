"""The old willow's hollow on the Town page (see api.hollow): its card, what waits in
the hollow and, for the owner, the day's gifts to leave there, and its form, leaving
one, from the owner or anonymously."""

from datetime import timedelta
from http import HTTPStatus

from api_town import NOW, fresh, in_japanese, refused, translate

from hearth.mail.people import KEEPER
from hearth.site.api.hollow import ANONYMOUS, leave_gift
from hearth.site.api.town import cards
from hearth.town.finds import Finds
from hearth.town.gifts import Gift, Offerings

CAKE = Gift("food", "a honey cake", "a honey cake wrapped in a fig leaf")
BELL = Gift("trinket", "a brass bell", "a brass bell on a red ribbon")
FROG = Gift("mend", "a wind-up frog", "a wind-up frog", "its key will not turn")


TODAY = NOW.date()


def offer(conn, day=TODAY):
    """The day's gifts: a cake, a bell and a frog to mend, in that order."""
    return Offerings(conn).offer(day, [(CAKE, True), (BELL, False), (FROG, True)], NOW)


def said(text):
    return {"said": {"text": text}}


# --- The card -----------------------------------------------------------------------


def test_the_owner_is_offered_the_day_s_gifts_by_kind(town):
    conn, owner, _ = town
    cake, bell, frog = offer(conn)
    card = cards(owner)["hollow"]
    assert card["title"] == "The willow's hollow"
    assert card["waiting"] == "Nothing is tucked in the hollow."
    assert card["friends"] is None
    form = card["leave"]
    assert (form["token"], form["signs"]) == (owner.token, False)
    assert form["heading"] == "Leave a gift for Juniper"
    assert form["kinds"] == [
        {
            "kind": "food",
            "label": "Something to eat",
            "gifts": [{"id": cake.id, "said": [said("a honey cake")]}],
        },
        {
            "kind": "trinket",
            "label": "A trinket",
            "gifts": [{"id": bell.id, "said": [said("a brass bell")]}],
        },
        {
            "kind": "mend",
            "label": "Something to mend",
            "gifts": [
                {
                    "id": frog.id,
                    "said": [
                        said("a wind-up frog"),
                        ": ",
                        said("its key will not turn"),
                    ],
                }
            ],
        },
    ]
    assert form["named"] == "Juniper will know it is from you, as will anyone watching."
    assert form["anonymous"] == "Leave it anonymously"


def test_before_the_day_s_gifts_are_offered_there_is_nothing_to_leave(town):
    _, owner, _ = town
    form = cards(owner)["hollow"]["leave"]
    assert form["kinds"] == []
    assert form["nothing"] == "There are no gifts to leave just now."


def test_the_day_before_s_gifts_may_be_left_until_the_new_day_s_are_offered(town):
    conn, owner, _ = town
    offer(conn, TODAY - timedelta(days=1))
    [food, _, _] = cards(owner)["hollow"]["leave"]["kinds"]
    [yesterdays] = food["gifts"]
    [cake, _, _] = offer(conn)
    [food, _, _] = cards(owner)["hollow"]["leave"]["kinds"]
    assert food["gifts"] == [{"id": cake.id, "said": [said("a honey cake")]}]
    assert yesterdays["id"] != cake.id


def test_anyone_else_sees_what_waits_and_that_friends_can_leave_gifts(town):
    conn, owner, visitor = town
    [cake, bell, _] = offer(conn)
    finds = Finds(conn, ())
    finds.leave_gift(cake, KEEPER, NOW)
    finds.leave_gift(bell, None, NOW)
    card = cards(visitor)["hollow"]
    assert card["leave"] is None
    assert card["friends"] == "Friends can leave gifts for Juniper here."
    assert card["waiting"] == "2 things are tucked in the hollow, waiting for Juniper."
    finds.take_waiting()
    assert cards(owner)["hollow"]["waiting"] == (
        "Something is tucked in the hollow, waiting for Juniper."
    )


def test_the_gifts_are_named_as_the_translations_have_them(town):
    conn, owner, _ = town
    offer(conn)
    kane = "".join(map(chr, (0x771F, 0x936E, 0x306E, 0x9234)))
    translate(conn, "a brass bell", en="a brass bell", ja=kane)
    context = in_japanese(owner)
    [food, trinket, _] = cards(context)["hollow"]["leave"]["kinds"]
    [bell] = trinket["gifts"]
    assert bell["said"] == [said(kane)]
    # Not translated yet: shown as it was written, marked English.
    [cake] = food["gifts"]
    assert cake["said"] == [{"said": {"text": "a honey cake", "lang": "en"}}]


# --- Leaving a gift -----------------------------------------------------------------


def test_the_owner_leaves_a_gift_in_the_hollow(town):
    conn, owner, _ = town
    [_, bell, _] = offer(conn)
    done = leave_gift(owner, conn, {"offering": str(bell.id)})
    assert done == {"said": "It is tucked in the hollow for Juniper to find."}
    [waiting] = Finds(fresh(conn), ()).waiting()
    assert (waiting.name, waiting.gift, waiting.given_by) == (
        "a brass bell",
        "trinket",
        KEEPER,
    )
    # As many as they like, the same one again too.
    leave_gift(owner, conn, {"offering": str(bell.id)})
    assert len(Finds(fresh(conn), ()).waiting()) == 2


def test_a_gift_left_anonymously_says_no_one(town):
    conn, owner, _ = town
    [cake, _, _] = offer(conn)
    leave_gift(owner, conn, {"offering": str(cake.id), "anonymous": ANONYMOUS})
    [waiting] = Finds(fresh(conn), ()).waiting()
    assert waiting.given_by is None


def test_a_gift_no_longer_on_offer_is_refused(town):
    conn, owner, _ = town
    [yesterdays, _, _] = offer(conn, TODAY - timedelta(days=1))
    offer(conn)
    gone = ["That gift is no longer on offer; there are new ones today."]
    for asked in (str(yesterdays.id), "999", "x", ""):
        assert refused(leave_gift, owner, {"offering": asked}) == (
            HTTPStatus.CONFLICT,
            gone,
        )
    assert Finds(fresh(conn), ()).waiting() == []


def test_the_refusal_is_in_the_page_s_language(town):
    _, owner, _ = town
    context = in_japanese(owner)
    status, said_back = refused(leave_gift, context, {"offering": "1"})
    assert status == HTTPStatus.CONFLICT
    assert said_back == [context.words.say("errors.gift_gone")]
    assert said_back != ["That gift is no longer on offer; there are new ones today."]
