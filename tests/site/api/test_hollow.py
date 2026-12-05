"""The old willow's hollow on the Town page (see api.hollow): its card, how many
gifts wait in the hollow; for the owner, the form to leave one of the day's gifts
there, which the panels carry; and what the form does, leave one, from the owner or
anonymously."""

from dataclasses import replace
from datetime import timedelta
from http import HTTPStatus

from api_town import NOW, fresh, in_japanese, refused, translate
from gifting import BELL, CAKE, FROG

from hearth.mail.people import KEEPER
from hearth.site.api.hollow import ANONYMOUS, gift_form, leave_gift
from hearth.site.api.town import cards, panels
from hearth.site.translated import Translated
from hearth.town.finds import Finds
from hearth.town.gifts import Offerings

TODAY = NOW.date()


def offer(conn, day=TODAY):
    """The day's gifts: a cake, a bell and a frog to mend, in that order."""
    return Offerings(conn).offer(day, [(CAKE, True), (BELL, False), (FROG, True)], NOW)


def said(text):
    return {"said": {"text": text}}


def form_for(context, conn):
    """The gift form, as the panels carry it for `context`."""
    return gift_form(context, conn, Translated(conn, context.language))


# --- The card -----------------------------------------------------------------------


def test_the_card_says_how_many_gifts_wait_to_anyone(town):
    conn, owner, visitor = town
    nothing = {
        "title": "The willow's hollow",
        "waiting": "Nothing is tucked in the hollow.",
    }
    assert cards(owner)["hollow"] == nothing
    [cake, bell, _] = offer(conn)
    finds = Finds(conn, ())
    finds.leave_gift(cake, KEEPER, NOW)
    finds.leave_gift(bell, None, NOW)
    two = "2 things are tucked in the hollow, waiting for Juniper."
    for context in (owner, visitor):
        assert cards(context)["hollow"] == {"title": nothing["title"], "waiting": two}
    finds.take_waiting()
    assert cards(owner)["hollow"]["waiting"] == (
        "Something is tucked in the hollow, waiting for Juniper."
    )


# --- The form ------------------------------------------------------------------------


def test_the_owner_is_offered_the_day_s_gifts_by_kind(town):
    conn, owner, _ = town
    cake, bell, frog = offer(conn)
    form = form_for(owner, conn)
    assert (form["token"], form["signs"]) == (owner.token, False)
    assert form["heading"] == "Leave a gift for Juniper"
    assert form["kinds"] == [
        {
            "kind": "food",
            "label": "Something to eat",
            "gifts": [{"id": cake.id, "said": [said("a honey cake")], "left": False}],
        },
        {
            "kind": "trinket",
            "label": "A trinket",
            "gifts": [{"id": bell.id, "said": [said("a brass bell")], "left": False}],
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
                    "left": False,
                }
            ],
        },
    ]
    assert form["named"] == "Juniper will know it is from you, as will anyone watching."
    assert form["anonymous"] == "Leave it anonymously"
    assert (form["button"], form["another"], form["close"]) == (
        "Leave it in the hollow",
        "Leave another",
        "Close",
    )
    assert form["leftToday"] == "left today"


def test_each_gift_the_owner_left_already_is_marked_named_or_not(town):
    conn, owner, _ = town
    [cake, bell, _] = offer(conn)
    leave_gift(owner, conn, {"offering": str(cake.id)})
    leave_gift(owner, conn, {"offering": str(bell.id), "anonymous": ANONYMOUS})
    kinds = form_for(owner, fresh(conn))["kinds"]
    left = [gift["left"] for kind in kinds for gift in kind["gifts"]]
    assert left == [True, True, False]


def test_before_the_day_s_gifts_are_offered_there_is_nothing_to_leave(town):
    conn, owner, _ = town
    form = form_for(owner, conn)
    assert form["kinds"] == []
    assert form["nothing"] == "There are no gifts to leave just now."


def test_the_day_before_s_gifts_may_be_left_until_the_new_day_s_are_offered(town):
    conn, owner, _ = town
    offer(conn, TODAY - timedelta(days=1))
    [food, _, _] = form_for(owner, conn)["kinds"]
    [yesterdays] = food["gifts"]
    [cake, _, _] = offer(conn)
    [food, _, _] = form_for(owner, conn)["kinds"]
    assert food["gifts"] == [
        {"id": cake.id, "said": [said("a honey cake")], "left": False}
    ]
    assert yesterdays["id"] != cake.id


def test_the_form_is_the_owner_s_alone_under_the_thought_and_the_feed(world):
    conn, owner = world
    offer(conn)
    assert panels(owner)["right"]["gift"]["heading"] == "Leave a gift for Juniper"
    assert panels(replace(owner, visitor=True))["right"]["gift"] is None


def test_the_gifts_are_named_as_the_translations_have_them(town):
    conn, owner, _ = town
    offer(conn)
    kane = "".join(map(chr, (0x771F, 0x936E, 0x306E, 0x9234)))
    translate(conn, "a brass bell", en="a brass bell", ja=kane)
    context = in_japanese(owner)
    [food, trinket, _] = form_for(context, conn)["kinds"]
    [bell] = trinket["gifts"]
    assert bell["said"] == [said(kane)]
    # Not translated yet: shown as it was written, marked English.
    [cake] = food["gifts"]
    assert cake["said"] == [{"said": {"text": "a honey cake", "lang": "en"}}]


# --- Leaving a gift -----------------------------------------------------------------


def test_the_owner_leaves_a_gift_in_the_hollow(town):
    conn, owner, _ = town
    [_, bell, frog] = offer(conn)
    done = leave_gift(owner, conn, {"offering": str(bell.id)})
    left = "You left a brass bell in the willow's hollow for Juniper to find."
    assert done == {"said": left}
    [waiting] = Finds(fresh(conn), ()).waiting()
    assert (waiting.name, waiting.gift, waiting.given_by) == (
        "a brass bell",
        "trinket",
        KEEPER,
    )
    # Another of the day's gifts as well: each of them once.
    leave_gift(owner, conn, {"offering": str(frog.id)})
    assert len(Finds(fresh(conn), ()).waiting()) == 2


def test_a_gift_the_owner_left_already_is_refused_named_or_not(town):
    conn, owner, _ = town
    [cake, bell, _] = offer(conn)
    leave_gift(owner, conn, {"offering": str(cake.id), "anonymous": ANONYMOUS})
    leave_gift(owner, conn, {"offering": str(bell.id)})
    again = ["You already left that one today; choose another."]
    for fields in (
        {"offering": str(cake.id)},
        {"offering": str(bell.id), "anonymous": ANONYMOUS},
    ):
        assert refused(leave_gift, owner, fields) == (HTTPStatus.CONFLICT, again)
    # Nothing more waits in the hollow than the two left.
    assert len(Finds(fresh(conn), ()).waiting()) == 2


def test_a_gift_left_anonymously_says_no_one(town):
    conn, owner, _ = town
    [cake, _, _] = offer(conn)
    leave_gift(owner, conn, {"offering": str(cake.id), "anonymous": ANONYMOUS})
    [waiting] = Finds(fresh(conn), ()).waiting()
    assert waiting.given_by is None


def test_what_was_left_is_named_as_the_translations_have_it(town):
    conn, owner, _ = town
    [_, bell, _] = offer(conn)
    kane = "".join(map(chr, (0x771F, 0x936E, 0x306E, 0x9234)))
    translate(conn, "a brass bell", en="a brass bell", ja=kane)
    context = in_japanese(owner)
    done = leave_gift(context, conn, {"offering": str(bell.id)})
    name = context.names.name
    assert done == {"said": context.words.say("gift.left", gift=kane, name=name)}
    assert kane in done["said"]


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
