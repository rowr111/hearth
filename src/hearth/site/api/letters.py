"""The Letters page, for anyone watching: every letter everyone may see (the notes
that passed, or were let through, and the resident's replies), newest first, each
with who wrote it, or whom the resident wrote back to, each by name (the owner too),
when, in real time, and what it answered on the noticeboard, if anything. It says
that writing needs an invite, and has no form."""

import sqlite3
from collections.abc import Mapping
from datetime import datetime

from hearth.mail.board import Pin
from hearth.mail.letters import Letter, Letters
from hearth.mail.people import People, name_of
from hearth.site.api.shared import (
    NOTES_SHOWN,
    Data,
    answering,
    letter_line,
    listed,
    page,
)
from hearth.site.context import PageContext
from hearth.site.translated import Translated


def letters(context: PageContext) -> Data:
    """The Letters page's data."""
    return page(context, _letters)


def _letters(
    context: PageContext, conn: sqlite3.Connection, said: Translated, _: datetime
) -> Data:
    words, name = context.words, context.names.name
    shown = Letters(conn).latest(NOTES_SHOWN, public=True)
    known = People(conn).known(context.names.keeper)
    pins = answering(conn, shown)
    return {
        "about": words.say("letters.about", name=name),
        **listed(
            words.say("note.between", name=name),
            [_letter(context, said, letter, pins, known) for letter in reversed(shown)],
            words.say("note.no_notes"),
        ),
    }


def _letter(
    context: PageContext,
    said: Translated,
    letter: Letter,
    pins: Mapping[int, Pin | None],
    known: Mapping[str, str],
) -> Data:
    """A letter (see letter_line), with who wrote it, or whom the resident wrote
    back to."""
    words, who = context.words, name_of(letter.person, known)
    if letter.direction == "from resident":
        status = words.say("note.wrote_back_to", name=context.names.name, friend=who)
    else:
        status = words.say("cards.mail.from_friend", friend=who)
    return letter_line(words, said, letter, status, pins, context.clock)
