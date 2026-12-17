"""The Letters page, for anyone watching: the conversations between the resident
and each person who writes to it, latest first, as everyone may see them (the notes
that passed, and its replies), earlier ones by year and month (see
conversation_list). It says that writing needs an invite, and has no form.

For a friend logged in at the front door, it is theirs: their own conversations
first, with their notes still waiting or discarded by the check, and a form to
write back in each; then everyone else's; the form to begin a conversation, as on
the note page; when they can write again, once they have left the day's notes; and
how well the resident knows them (see friendship)."""

from hearth.mail.people import People, Person
from hearth.site.api.shared import (
    Data,
    Page,
    conversation_list,
    note_form,
    notes_again,
    page_data,
    write_back,
    your_friendship,
)
from hearth.site.context import PageContext
from hearth.site.when import real_in
from hearth.town.clock import real_clock


def letters(context: PageContext, month: str = "") -> Data:
    """The Letters page's data, with the conversations of the month `month` names
    ("2026-11") open in each list's earlier ones (see conversation_list)."""
    return page_data(context, _letters, month)


def _letters(page: Page, month: str) -> Data:
    context, conn, words, name = page.context, page.conn, page.words, page.names.name
    friend = None if context.friend is None else People(conn).friend(context.friend)
    if friend is None:
        return {
            "about": words.say("letters.about", name=name),
            "yours": None,
            **conversation_list(
                page,
                words.say("note.between", name=name),
                words.say("note.no_notes"),
                month=month,
            ),
        }
    again = _again(page, friend, "conversations.again")
    return {
        "about": words.say("letters.about_friend", name=name),
        "yours": conversation_list(
            page,
            words.say("conversations.yours", name=name),
            words.say("conversations.none_yours", name=name),
            month=month,
            person=friend.id,
            own=friend.id,
            you=friend.id,
            write={friend.id: write_back(words, again=again)},
        ),
        **conversation_list(
            page,
            words.say("conversations.others"),
            words.say("conversations.none_others"),
            month=month,
            besides=friend.id,
        ),
        "friendship": your_friendship(page),
        # What the form is sent with (none: the front door checks its own forms),
        # and what it says when the note cannot be sent.
        "token": context.token,
        "trouble": words.say("errors.try_again"),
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
