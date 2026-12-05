"""The old willow's hollow on the Town page: its card, which says whether a gift waits
there and, for the owner, has the day's gifts to leave in it (see town.gifts); and
what its form does, leave one. The card's form is sent with the token its data
carries, as the note page's are (see web for how the requests are checked)."""

import sqlite3
from collections.abc import Mapping
from http import HTTPStatus

from hearth.mail.people import KEEPER
from hearth.site.api.shared import Data, refusal, written
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.town.finds import Finds
from hearth.town.gifts import GIFT_KINDS, Offering, Offerings

# What the form sends to leave a gift anonymously.
ANONYMOUS = "1"


def hollow_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """Whether anything waits in the willow's hollow for the resident; and, for the
    owner, the form to leave one of the day's gifts there (see _leave_form), or,
    for anyone else, that friends can leave gifts there."""
    words, name = context.words, context.names.name
    waiting = Finds(conn, ()).waiting()
    if waiting:
        tucked = words.say("cards.hollow.waiting", count=len(waiting), name=name)
    else:
        tucked = words.say("cards.hollow.nothing")
    owner = not context.visitor
    return {
        "title": words.say("cards.hollow.title"),
        "waiting": tucked,
        "leave": _leave_form(context, conn, said) if owner else None,
        "friends": None if owner else words.say("cards.hollow.friends", name=name),
    }


def _leave_form(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """The form to leave a gift: the latest day's gifts by kind, each by its name
    (and, for something to mend, what is wrong with it), as the translations have
    them; whom it says it is from, and the choice to leave it anonymously."""
    words, name = context.words, context.names.name
    offered = Offerings(conn).latest()
    kinds = [
        {
            "kind": kind,
            "label": words.say(f"cards.hollow.kinds.{kind}"),
            "gifts": [
                _gift(context, said, offering)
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
        "heading": words.say("cards.hollow.leave_heading", name=name),
        "kinds": [kind for kind in kinds if kind["gifts"]],
        "nothing": words.say("cards.hollow.nothing_offered"),
        "named": words.say("cards.hollow.named", name=name),
        "anonymous": words.say("cards.hollow.anonymous"),
        "button": words.say("cards.hollow.leave"),
    }


def _gift(context: PageContext, said: Translated, offering: Offering) -> Data:
    """One of the day's gifts, as the form offers it: its id, and its name as a
    sentence, with what is wrong with it if it is something to mend, worded as on
    the workshop's shelf of half-mended things."""
    name = {"said": written(said, offering.name)}
    if offering.wrong is None:
        shown = [name]
    else:
        wrong = {"said": written(said, offering.wrong)}
        shown = context.words.parts("cards.mending.thing", name=name, wrong=wrong)
    return {"id": offering.id, "said": shown}


# --- What its form does -------------------------------------------------------------


def leave_gift(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Leave one of the latest day's gifts (`offering`, its id) in the willow's
    hollow, from the owner, or anonymously if `anonymous` is ANONYMOUS, through
    `conn`, and say it is there; raises Refused if that gift may no longer be left
    (a new day's are offered). The owner may leave as many as they like."""
    chosen = fields.get("offering", "")
    offering = Offerings(conn).to_leave(int(chosen)) if chosen.isdecimal() else None
    if offering is None:
        raise refusal(context.words, HTTPStatus.CONFLICT, "gift_gone")
    by = None if fields.get("anonymous") == ANONYMOUS else KEEPER
    Finds(conn, ()).leave_gift(offering, by, context.clock.now())
    return {"said": context.words.say("cards.hollow.left", name=context.names.name)}
