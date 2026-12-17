"""The Letters page: every conversation with the resident, earlier ones by month. A
friend logged in at the front door sees their own first, with a form to write back
in each and one to begin another; then everyone else's."""

from datetime import datetime

from hearth.site.api.shared.mail import (
    Conversations,
    note_form,
    notes_again,
    write_back,
    your_friendship,
)
from hearth.site.api.shared.page import Data, Page, forms, page_data
from hearth.site.context import PageContext
from hearth.site.when import real_in
from hearth.town.clock import real_clock


def letters(context: PageContext, month: str = "") -> Data:
    """The Letters page's data, with the conversations of the month `month` names
    ("2026-11") open in each list's earlier ones."""
    return page_data(context, _letters, month)


def _letters(page: Page, month: str) -> Data:
    words, name, friend = page.words, page.names.name, page.friend
    if friend is None:
        return {
            "about": words.say("letters.about", name=name),
            "yours": None,
            **Conversations(page).shown(
                words.say("note.between", name=name), words.say("note.no_notes"), month
            ),
        }
    # Once they have left the day's notes, when they can write again.
    again = notes_again(page.context, page.conn, friend.id)
    back = write_back(words, again=_said_again(page, again, "conversations.again"))
    return {
        "about": words.say("letters.about_friend", name=name),
        "yours": Conversations(page, yours=friend.id, write={friend.id: back}).shown(
            words.say("conversations.yours", name=name),
            words.say("conversations.none_yours", name=name),
            month,
        ),
        **Conversations(page, besides=friend.id).shown(
            words.say("conversations.others"),
            words.say("conversations.none_others"),
            month,
        ),
        "friendship": your_friendship(page),
        # Its form is sent with no token: the front door checks its own forms.
        **forms(page.context),
        # The form to leave a note, as the note page's but from them alone.
        "write": note_form(
            page,
            words.say("letters.will_find", name=name),
            friend.id,
            again=_said_again(page, again, "letters.again"),
        ),
    }


def _said_again(page: Page, again: datetime | None, key: str) -> str | None:
    """When a friend can write again (`again`, None while they can), in hours (they
    may live in another time zone), as `key` words it."""
    if again is None:
        return None
    now = real_clock(page.context.clock).now()
    return page.words.say(key, when=real_in(page.words, again, now))
