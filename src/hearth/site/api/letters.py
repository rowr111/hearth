"""The Letters page, for anyone watching: the conversations between the resident
and each person who writes to it, latest first, each of the letters everyone may
see (the notes that passed, and the resident's replies), each with who wrote it,
by name (the owner too), when, in real time, and what the conversation began by
answering on the noticeboard, if anything (see conversation_items). It says that
writing needs an invite, and has no form. The conversations before the latest go by
year and month, a month's shown when the page's address names it (see
conversation_list).

For a friend logged in at the front door (see PageContext.friend), it is theirs:
their own conversations come first, with their own notes not shown to everyone
too: each waiting to be checked, or, discarded by the check, saying it was not
passed on; and each with the form to write back in it. Everyone else's
conversations come after. It has the form to leave a note, beginning a
conversation, as the note page does. Once they have left the day's notes, it says
when they can write again, in hours, in place of the forms. And it says how well
the resident knows them, in words (see friendship), once they have been in
touch."""

import sqlite3
from datetime import datetime

from hearth.mail.people import People, Person
from hearth.site.api.shared import (
    Data,
    conversation_list,
    note_form,
    notes_again,
    page,
    write_back,
    your_friendship,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.site.when import real_in
from hearth.town.clock import real_clock


def letters(context: PageContext, month: str = "") -> Data:
    """The Letters page's data, with the conversations of the month `month` names
    ("2026-11") open in each list's earlier ones (see conversation_list)."""

    def make(
        context: PageContext, conn: sqlite3.Connection, said: Translated, _: datetime
    ) -> Data:
        return _letters(context, conn, said, month)

    return page(context, make)


def _letters(
    context: PageContext, conn: sqlite3.Connection, said: Translated, month: str
) -> Data:
    words, name = context.words, context.names.name
    friend = None if context.friend is None else People(conn).friend(context.friend)
    if friend is None:
        return {
            "about": words.say("letters.about", name=name),
            "yours": None,
            **conversation_list(
                context,
                conn,
                said,
                words.say("note.between", name=name),
                words.say("note.no_notes"),
                month=month,
            ),
        }
    again = _again(context, conn, friend, "conversations.again")
    return {
        "about": words.say("letters.about_friend", name=name),
        "yours": conversation_list(
            context,
            conn,
            said,
            words.say("conversations.yours", name=name),
            words.say("conversations.none_yours", name=name),
            month=month,
            person=friend.id,
            own=friend.id,
            you=friend.id,
            write={friend.id: write_back(words, again=again)},
        ),
        **conversation_list(
            context,
            conn,
            said,
            words.say("conversations.others"),
            words.say("conversations.none_others"),
            month=month,
            besides=friend.id,
        ),
        "friendship": your_friendship(context, conn),
        # What the form is sent with (none: the front door checks its own forms),
        # and what it says when the note cannot be sent.
        "token": context.token,
        "trouble": words.say("errors.try_again"),
        "write": _write(context, conn, said, friend),
    }


def _write(
    context: PageContext, conn: sqlite3.Connection, said: Translated, friend: Person
) -> Data:
    """The form for `friend` to leave a note, as the note page's, but from no one
    else, and answering a pin on the noticeboard if they choose one (one they have
    not answered yet); with, once they have left the day's notes, when they can
    write again, in hours (they may live in another time zone), to show in place
    of it."""
    words, name = context.words, context.names.name
    again = _again(context, conn, friend, "letters.again")
    will_find = words.say("letters.will_find", name=name)
    return note_form(context, conn, said, will_find, friend.id, again=again)


def _again(
    context: PageContext, conn: sqlite3.Connection, friend: Person, key: str
) -> str | None:
    """Once `friend` has left the day's notes, when they can write again, in hours
    (they may live in another time zone), as the words `key` names say it; None
    while they can write (see notes_again)."""
    moment = notes_again(context, conn, friend.id)
    if moment is None:
        return None
    now = real_clock(context.clock).now()
    return context.words.say(key, when=real_in(context.words, moment, now))
