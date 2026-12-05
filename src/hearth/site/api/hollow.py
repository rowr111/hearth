"""The old willow's hollow on the Town page: its card, which says how many gifts wait
there; for the owner, the form to leave one of the day's gifts in it (see
town.gifts), which the panels carry beside its newest thought and the feed, to open
in a popup; and what the form does, leave one. The form is sent with the token its
data carries, as the note page's are (see web for how the requests are checked)."""

import sqlite3
from collections.abc import Mapping
from http import HTTPStatus

from hearth.mail.people import KEEPER
from hearth.site.api.shared import Data, refusal, written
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
    """How many gifts wait in the willow's hollow for the resident, if any."""
    words, name = context.words, context.names.name
    waiting = Finds(conn, ()).waiting()
    if waiting:
        tucked = words.say("cards.hollow.waiting", count=len(waiting), name=name)
    else:
        tucked = words.say("cards.hollow.nothing")
    return {"title": words.say("cards.hollow.title"), "waiting": tucked}


def gift_form(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data | None:
    """For the owner, the form to leave a gift: the latest day's gifts by kind,
    each by its name (and, for something to mend, what is wrong with it), as the
    translations have them, and whether the owner left it already, as each may be
    left once; whom it says it is from, and the choice to leave it anonymously.
    None for anyone else."""
    if context.visitor:
        return None
    words, name = context.words, context.names.name
    offerings = Offerings(conn)
    offered, left = offerings.latest(), offerings.left_by(KEEPER)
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
        # Once one is left: the button to leave another, and the popup's own.
        "another": words.say("gift.another"),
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


# --- What its form does -------------------------------------------------------------


def leave_gift(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Leave one of the latest day's gifts (`offering`, its id) in the willow's
    hollow, from the owner, or anonymously if `anonymous` is ANONYMOUS, through
    `conn`, and say it is there, by its name as the translations have it; raises
    Refused if that gift may no longer be left (a new day's are offered), or if the
    owner left it already, by name or anonymously: each of the day's gifts once.
    Noting who left it and leaving it go in together, or not at all."""
    offerings = Offerings(conn)
    chosen = fields.get("offering", "")
    offering = offerings.to_leave(int(chosen)) if chosen.isdecimal() else None
    if offering is None:
        raise refusal(context.words, HTTPStatus.CONFLICT, "gift_gone")
    by = None if fields.get("anonymous") == ANONYMOUS else KEEPER
    now = context.clock.now()
    with transaction(conn):
        if not offerings.mark_left(offering, KEEPER, now):
            raise refusal(context.words, HTTPStatus.CONFLICT, "gift_left")
        Finds(conn, ()).leave_gift(offering, by, now)
    gift = Translated(conn, context.language).text(offering.name)
    said = context.words.say("gift.left", gift=gift, name=context.names.name)
    return {"said": said}
