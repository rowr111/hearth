"""The old willow's hollow on the Town page (see api.hollow): its card, how many
gifts wait in the hollow, and to a friend how well the resident knows them; for the
owner, and for a friend at the front door, the form to leave one of their own day's
gifts there, which the panels carry; and what the form does, leave one, from the
owner or a friend, or anonymously, as someone the front door does not name."""

from dataclasses import replace
from datetime import timedelta
from http import HTTPStatus

from api_town import NOW, at_the_door, fresh, in_japanese, refused, translate
from gifting import BELL, CAKE, FROG

from hearth.mail.people import KEEPER, SOMEONE, People
from hearth.site.api.hollow import ANONYMOUS, gift_form, leave_gift
from hearth.site.api.shared.page import Page
from hearth.site.api.town import cards, panels
from hearth.site.context import Viewer
from hearth.site.translated import Translated
from hearth.town.finds import Finds
from hearth.town.gifts import Offerings

TODAY = NOW.date()


def offer(conn, day=TODAY, giver=KEEPER):
    """The day's gifts for `giver`, the owner unless said: a cake, a bell and a frog
    to mend, in that order."""
    offered = [(CAKE, True), (BELL, False), (FROG, True)]
    return Offerings(conn).offer(giver, day, offered, NOW)


def said(text):
    return {"said": {"text": text}}


def form_for(context, conn):
    """The gift form, as the panels carry it for `context`."""
    page = Page(context, conn, Translated(conn, context.language), context.clock.now())
    return gift_form(page)


# --- The card -----------------------------------------------------------------------


def test_the_card_says_how_many_gifts_wait_to_anyone(town):
    conn, owner, visitor = town
    nothing = {
        "title": "The willow's hollow",
        "waiting": "Nothing is tucked in the hollow.",
        "friendship": None,
    }
    assert cards(owner)["hollow"] == nothing
    [cake, bell, _] = offer(conn)
    finds = Finds(conn, ())
    finds.leave_gift(cake, KEEPER, NOW)
    finds.leave_gift(bell, None, NOW)
    two = "2 things are tucked in the hollow, waiting for Juniper."
    for context in (owner, visitor):
        assert cards(context)["hollow"] == {**nothing, "waiting": two}
    finds.take_waiting()
    assert cards(owner)["hollow"]["waiting"] == (
        "Something is tucked in the hollow, waiting for Juniper."
    )


def test_a_friend_s_card_says_how_well_the_resident_knows_them(town):
    conn, owner, visitor = town
    [cake, _, _] = offer(conn)
    people = People(conn)
    mossy = people.add("Mossy", NOW)
    theirs = at_the_door(visitor, mossy)
    # Not before they have been in touch.
    assert cards(theirs)["hollow"]["friendship"] is None
    Finds(conn, ()).leave_gift(cake, mossy.id, NOW)
    assert cards(theirs)["hollow"]["friendship"] == "Juniper is getting to know you."
    ja = visitor.assets.wording["ja"]
    assert cards(in_japanese(theirs))["hollow"]["friendship"] == ja.say(
        "friendship.yours.getting_to_know", name=in_japanese(theirs).names.name
    )
    # Theirs alone: not the owner's, nor everyone's; nor theirs once revoked.
    for context in (owner, visitor):
        assert cards(context)["hollow"]["friendship"] is None
    people.revoke(mossy.id, NOW)
    assert cards(theirs)["hollow"]["friendship"] is None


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
    assert (form["button"], form["close"]) == ("Leave it in the hollow", "Close")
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


def test_the_form_is_the_owner_s_and_friends_under_the_thought_and_the_feed(world):
    conn, owner = world
    offer(conn)
    mossy = People(conn).add("Mossy", NOW)
    heading = "Leave a gift for Juniper"
    for context in (owner, at_the_door(owner, mossy)):
        assert panels(context)["right"]["gift"]["heading"] == heading
    # Not for anyone else watching, nor a friend whose invite is revoked.
    assert panels(replace(owner, viewer=Viewer(person=None)))["right"]["gift"] is None
    People(conn).revoke(mossy.id, NOW)
    assert panels(at_the_door(owner, mossy))["right"]["gift"] is None


def test_a_friend_is_offered_their_own_gifts_not_the_owner_s(town):
    conn, _, visitor = town
    people = People(conn)
    mossy, bea = people.add("Mossy", NOW), people.add("Bea", NOW)
    offer(conn)
    theirs = at_the_door(visitor, mossy)
    # Before theirs are offered, there is nothing for them to leave.
    assert form_for(theirs, conn)["kinds"] == []
    [cake, _, _] = offer(conn, giver=mossy.id)
    offer(conn, giver=bea.id)
    [food, _, _] = form_for(theirs, conn)["kinds"]
    assert food["gifts"] == [
        {"id": cake.id, "said": [said("a honey cake")], "left": False}
    ]


def test_a_friend_s_form_marks_none_left_as_the_front_door_marks_theirs(town):
    conn, owner, visitor = town
    mossy = People(conn).add("Mossy", NOW)
    [cake, _, _] = offer(conn, giver=mossy.id)
    leave_gift(owner, conn, {"offering": str(offer(conn)[0].id)})
    theirs = at_the_door(visitor, mossy)
    leave_gift(theirs, conn, {"offering": str(cake.id), "from": mossy.id})
    form = form_for(theirs, fresh(conn))
    left = [gift["left"] for kind in form["kinds"] for gift in kind["gifts"]]
    assert left == [False, False, False]
    assert (form["token"], form["signs"]) == ("", False)
    assert form["named"] == "Juniper will know it is from you, as will anyone watching."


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
    [todays, _, _] = offer(conn)
    gone = ["That gift is no longer on offer; there are new ones today."]
    # Today's written other than its one way: with a leading zero, in full-width
    # digits; and a number far too long to be one.
    wide = "".join(chr(0xFF10 + int(digit)) for digit in str(todays.id))
    others = (f"0{todays.id}", wide, "9" * 5000)
    for asked in (str(yesterdays.id), "999", "x", "", *others):
        assert refused(leave_gift, owner, {"offering": asked}) == (
            HTTPStatus.CONFLICT,
            gone,
        )
    assert Finds(fresh(conn), ()).waiting() == []


def test_a_friend_leaves_a_gift_by_name_counted_at_the_front_door_not_here(town):
    conn, owner, _ = town
    mossy = People(conn).add("Mossy", NOW)
    [_, bell, _] = offer(conn, giver=mossy.id)
    theirs = at_the_door(owner, mossy)
    fields = {"offering": str(bell.id), "from": mossy.id}
    done = leave_gift(theirs, conn, fields)
    assert done == {
        "said": "You left a brass bell in the willow's hollow for Juniper to find."
    }
    [waiting] = Finds(fresh(conn), ()).waiting()
    assert (waiting.name, waiting.given_by) == ("a brass bell", mossy.id)
    # Which of theirs a friend left, the front door keeps; and the owner's own are
    # still the owner's to leave.
    assert Offerings(fresh(conn)).left_by(mossy.id) == frozenset()
    [_, owners_bell, _] = offer(conn)
    leave_gift(owner, conn, {"offering": str(owners_bell.id)})
    assert len(Finds(fresh(conn), ()).waiting()) == 2


def test_someone_the_front_door_does_not_name_leaves_one_only_anonymously(town):
    conn, _, visitor = town
    people = People(conn)
    mossy, bea = people.add("Mossy", NOW), people.add("Bea", NOW)
    [cake, _, _] = offer(conn, giver=mossy.id)
    [_, bell, _] = offer(conn, giver=bea.id)
    fields = {"offering": str(cake.id), "from": SOMEONE, "anonymous": ANONYMOUS}
    leave_gift(visitor, conn, fields)
    [waiting] = Finds(fresh(conn), ()).waiting()
    assert (waiting.name, waiting.given_by) == ("a honey cake", None)
    # Named, it is no one's to leave; nor a friend's whose invite is revoked, nor
    # anyone's the resident does not know.
    people.revoke(bea.id, NOW)
    for sender in (SOMEONE, bea.id, "nobody"):
        fields = {"offering": str(bell.id), "from": sender}
        assert refused(leave_gift, visitor, fields)[0] == HTTPStatus.BAD_REQUEST
    assert len(Finds(fresh(conn), ()).waiting()) == 1


def test_a_gift_is_left_only_from_the_sender_s_own(town):
    conn, owner, visitor = town
    people = People(conn)
    mossy, bea = people.add("Mossy", NOW), people.add("Bea", NOW)
    [owners, _, _] = offer(conn)
    [mossys, _, _] = offer(conn, giver=mossy.id)
    [beas, _, _] = offer(conn, giver=bea.id)
    gone = (
        HTTPStatus.CONFLICT,
        ["That gift is no longer on offer; there are new ones today."],
    )
    theirs = at_the_door(visitor, mossy)
    for context, fields in (
        # The owner, a friend's.
        (owner, {"offering": str(mossys.id)}),
        # A friend, the owner's, or another friend's, named or not.
        (theirs, {"offering": str(owners.id), "from": mossy.id}),
        (theirs, {"offering": str(beas.id), "from": mossy.id}),
        (
            theirs,
            {"offering": str(beas.id), "from": mossy.id, "anonymous": ANONYMOUS},
        ),
        # Someone the front door does not name, the owner's; or, once that friend's
        # invite is revoked, theirs.
        (
            visitor,
            {"offering": str(owners.id), "from": SOMEONE, "anonymous": ANONYMOUS},
        ),
    ):
        assert refused(leave_gift, context, fields) == gone
    people.revoke(bea.id, NOW)
    fields = {"offering": str(beas.id), "from": SOMEONE, "anonymous": ANONYMOUS}
    assert refused(leave_gift, visitor, fields) == gone
    assert Finds(fresh(conn), ()).waiting() == []


def test_the_refusal_is_in_the_page_s_language(town):
    _, owner, _ = town
    context = in_japanese(owner)
    status, said_back = refused(leave_gift, context, {"offering": "1"})
    assert status == HTTPStatus.CONFLICT
    assert said_back == [context.words.say("errors.gift_gone")]
    assert said_back != ["That gift is no longer on offer; there are new ones today."]
