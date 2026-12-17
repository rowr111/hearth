"""The Letters page: every conversation between the resident and those who write to
it, as everyone may see them, earlier ones by year and month; writing needs an
invite. For a friend logged in at the front door it is theirs: their own
conversations first, with their notes still waiting or discarded and a form to
write back in each, then everyone else's, and a form to begin one."""

from hearth.mail.people import Person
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
    again = _again(page, friend, "conversations.again")
    return {
        "about": words.say("letters.about_friend", name=name),
        "yours": Conversations(
            page, yours=friend.id, write={friend.id: write_back(words, again=again)}
        ).shown(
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
        "write": _write(page, friend),
    }


def _write(page: Page, friend: Person) -> Data:
    """The form for `friend` to leave a note, as the note page's but from them
    alone, with when they can write again once they have left the day's notes."""
    again = _again(page, friend, "letters.again")
    will_find = page.words.say("letters.will_find", name=page.names.name)
    return note_form(page, will_find, friend.id, again=again)


def _again(page: Page, friend: Person, key: str) -> str | None:
    """Once `friend` has left the day's notes, when they can write again, in hours
    (they may live in another time zone), as `key` words it; None while they can."""
    moment = notes_again(page.context, page.conn, friend.id)
    if moment is None:
        return None
    now = real_clock(page.context.clock).now()
    return page.words.say(key, when=real_in(page.words, moment, now))
