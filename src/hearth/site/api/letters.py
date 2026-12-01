"""The Letters page, for anyone watching: every letter everyone may see (the notes
that passed, or were let through, and the resident's replies), newest first, each
with who wrote it, or whom the resident wrote back to, each by name (the owner too),
when, in real time, and what it answered on the noticeboard, if anything. It says
that writing needs an invite, and has no form.

For a friend logged in at the front door (see PageContext.friend), it is theirs:
it has the form to leave a note, as the note page does, and lists their own notes
not yet shown to everyone too, each waiting to be checked, as they see it, whether
it is not checked yet or held: who holds it is not said. Once they have left the
day's notes, it says when they can write again, in hours, in place of the form."""

import sqlite3
from collections.abc import Mapping
from datetime import datetime

from hearth.mail.board import Board, Pin
from hearth.mail.letters import MAX_LETTER_CHARS, Letter, Letters
from hearth.mail.people import People, Person, name_of
from hearth.site.api.shared import (
    NOT_YET_SHOWN,
    NOTES_SHOWN,
    Data,
    about_choice,
    answering,
    letter_line,
    listed,
    notes_again,
    page,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated
from hearth.site.when import real_in
from hearth.town.clock import real_clock


def letters(context: PageContext) -> Data:
    """The Letters page's data."""
    return page(context, _letters)


def _letters(
    context: PageContext, conn: sqlite3.Connection, said: Translated, _: datetime
) -> Data:
    words, name = context.words, context.names.name
    people = People(conn)
    friend = None if context.friend is None else people.get(context.friend)
    if friend is not None and friend.revoked_at is not None:
        friend = None
    shown = Letters(conn).latest(
        NOTES_SHOWN, public=True, own=None if friend is None else friend.id
    )
    known = people.known(context.names.keeper)
    pins = answering(conn, shown)
    letters_page = {
        "about": words.say(
            "letters.about" if friend is None else "letters.about_friend", name=name
        ),
        **listed(
            words.say("note.between", name=name),
            [_letter(context, said, letter, pins, known) for letter in reversed(shown)],
            words.say("note.no_notes"),
        ),
    }
    if friend is None:
        return letters_page
    return {
        **letters_page,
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
    else, and answering a pin on the noticeboard if they choose one; with, once they
    have left the day's notes, when they can write again, in hours (they may live in
    another time zone), to show in place of it."""
    words, name = context.words, context.names.name
    again = None
    moment = notes_again(conn, context.clock, friend.id)
    if moment is not None:
        now = real_clock(context.clock).now()
        again = words.say("letters.again", when=real_in(words, moment, now))
    return {
        "heading": words.say("note.title", name=name),
        "status": f"{words.say('letters.will_find', name=name)} "
        f"{words.say('note.no_links')}",
        "from": None,
        "about": about_choice(
            words, said, Board(conn).pinned(), Letters(conn).answered_pins()
        ),
        "label": words.say("note.your_note"),
        "send": words.say("note.send"),
        "max": MAX_LETTER_CHARS,
        "again": again,
    }


def _letter(
    context: PageContext,
    said: Translated,
    letter: Letter,
    pins: Mapping[int, Pin | None],
    known: Mapping[str, str],
) -> Data:
    """A letter (see letter_line), with who wrote it, or whom the resident wrote
    back to; and, for a friend's own note not yet shown to everyone, that it is
    waiting to be checked."""
    words, who = context.words, name_of(letter.person, known)
    if letter.direction == "from resident":
        status = words.say("note.wrote_back_to", name=context.names.name, friend=who)
    elif letter.screening in NOT_YET_SHOWN:
        waiting = words.say("note.waiting")
        status = words.say("note.from_friend", friend=who, status=waiting)
    else:
        status = words.say("cards.mail.from_friend", friend=who)
    return letter_line(words, said, letter, status, pins, context.clock)
