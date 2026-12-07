"""The old willow's hollow on the Town page: its card, which says how many gifts wait
there, and to a friend at the front door how well the resident knows them; for the
owner, and for a friend logged in at the front door, the form to
leave one of their own day's gifts in it (see town.gifts), which the panels carry
beside its newest thought and the feed, to open in a popup; and what the form does,
leave one. The form is sent with the token its data carries, as the note page's are
(see web for how the requests are checked).

Each giver has gifts of their own each day, and may leave each once. hearth notes
which the owner left (see Offerings.mark_left); the front door notes which a friend
left, and marks them in their form, as it alone knows who left a gift anonymously:
it gives hearth such a gift as from someone it does not name (SOMEONE; see
frontdoor.queue), which may be any friend's."""

import sqlite3
from collections.abc import Mapping
from http import HTTPStatus

from hearth.mail.people import KEEPER, SOMEONE, People
from hearth.site.api.shared import (
    Data,
    form_id,
    refusal,
    written,
    your_friendship,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.storage import transaction
from hearth.town.finds import Finds
from hearth.town.gifts import GIFT_KINDS, Offering, Offerings

# What the form sends to leave a gift anonymously.
ANONYMOUS = "1"


def hollow_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """How many gifts wait in the willow's hollow for the resident, if any; and, for
    a friend logged in at the front door, how well it knows them (see
    your_friendship)."""
    words, name = context.words, context.names.name
    waiting = Finds(conn, ()).waiting()
    if waiting:
        tucked = words.say("cards.hollow.waiting", count=len(waiting), name=name)
    else:
        tucked = words.say("cards.hollow.nothing")
    return {
        "title": words.say("cards.hollow.title"),
        "waiting": tucked,
        "friendship": your_friendship(context, conn),
    }


def gift_form(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data | None:
    """For the owner, or a friend logged in at the front door (see
    PageContext.friend) whose invite is not revoked, the form to leave a gift: their
    own latest day's gifts by kind, each by its name (and, for something to mend,
    what is wrong with it), as the translations have them, and whether the owner
    left it already, as each may be left once (none, for a friend: the front door
    marks theirs); whom it says it is from, and the choice to leave it anonymously.
    None for anyone else."""
    if not context.visitor:
        giver = KEEPER
    elif context.friend is not None and _may_give(conn, context.friend):
        giver = context.friend
    else:
        return None
    words, name = context.words, context.names.name
    offerings = Offerings(conn)
    offered = offerings.latest(giver)
    left = frozenset() if context.visitor else offerings.left_by(KEEPER)
    kinds = [
        {
            "kind": kind,
            "label": words.say(f"gift.kinds.{kind}"),
            "gifts": [
                _gift(context, said, offering, offering.id in left)
                for offering in offered
                if offering.kind == kind
            ],
        }
        for kind in GIFT_KINDS
    ]
    return {
        # What the form is sent with (see web), and whether it is signed on the
        # device: at the front door (see frontdoor.devices).
        "token": context.token,
        "signs": context.door,
        # What it says when hearth cannot be reached to send it.
        "trouble": words.say("errors.try_again"),
        # The link that opens it, and its popup's heading.
        "heading": words.say("gift.heading", name=name),
        "kinds": [kind for kind in kinds if kind["gifts"]],
        "nothing": words.say("gift.nothing_offered"),
        "named": words.say("gift.named", name=name),
        "anonymous": words.say("gift.anonymous"),
        "button": words.say("gift.leave"),
        # Beside a gift the owner left already.
        "leftToday": words.say("gift.left_today"),
        # The popup's own button.
        "close": words.say("gift.close"),
    }


def _gift(
    context: PageContext, said: Translated, offering: Offering, left: bool
) -> Data:
    """One of the day's gifts, as the form offers it: its id; its name as a
    sentence, with what is wrong with it if it is something to mend, worded as on
    the workshop's shelf of half-mended things; and whether it was `left` already."""
    name = {"said": written(said, offering.name)}
    if offering.wrong is None:
        shown = [name]
    else:
        wrong = {"said": written(said, offering.wrong)}
        shown = context.words.parts("cards.mending.thing", name=name, wrong=wrong)
    return {"id": offering.id, "said": shown, "left": left}


def _may_give(conn: sqlite3.Connection, person: str | None) -> bool:
    """Whether `person` is a friend, by their id, whose invite is not revoked."""
    return person is not None and People(conn).friend(person) is not None


# --- What its form does -------------------------------------------------------------


def leave_gift(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Leave one of the sender's latest day's gifts (`offering`, its id) in the
    willow's hollow, from `from` (the owner, by default; a friend by their id, whose
    invite is not revoked; or SOMEONE, for a friend's left anonymously, as the front
    door gives it), or anonymously if `anonymous` is ANONYMOUS, as someone's always
    is, through `conn`, and say it is there, by its name as the translations have
    it; raises Refused if that gift may no longer be left (a new day's are offered)
    or is not the sender's (from SOMEONE, any friend's whose invite is not revoked,
    as the front door does not say whose), or if the owner left it already, by name
    or anonymously: each of their day's gifts once (a friend's the front door
    counts). Noting who left it and leaving it go in together, or not at all."""
    sender = fields.get("from", KEEPER)
    anonymous = fields.get("anonymous") == ANONYMOUS
    if sender == SOMEONE:
        # Someone the front door does not name only ever leaves one anonymously.
        allowed = anonymous
    else:
        allowed = sender == KEEPER or _may_give(conn, sender)
    if not allowed:
        raise refusal(context.words, HTTPStatus.BAD_REQUEST, "status.400")
    offerings = Offerings(conn)
    chosen = form_id(fields.get("offering", ""))
    offering = offerings.to_leave(chosen) if chosen is not None else None
    if offering is None or not _offered_to(conn, offering, sender):
        raise refusal(context.words, HTTPStatus.CONFLICT, "gift_gone")
    now = context.clock.now()
    with transaction(conn):
        if sender == KEEPER and not offerings.mark_left(offering, KEEPER, now):
            raise refusal(context.words, HTTPStatus.CONFLICT, "gift_left")
        Finds(conn, ()).leave_gift(offering, None if anonymous else sender, now)
    gift = Translated(conn, context.language).text(offering.name)
    said = context.words.say("gift.left", gift=gift, name=context.names.name)
    return {"said": said}


def _offered_to(conn: sqlite3.Connection, offering: Offering, sender: str) -> bool:
    """Whether `offering` is one of `sender`'s gifts: for SOMEONE, whom the front
    door does not name, any friend's whose invite is not revoked."""
    if sender == SOMEONE:
        return offering.giver != KEEPER and _may_give(conn, offering.giver)
    return offering.giver == sender
