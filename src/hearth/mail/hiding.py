"""Taking letters down, at the owner's word, for good.

A letter taken down (hidden) is kept, so the letters, memories and threads around it
still fit together, but it is never read or shown again (see letters), and the
resident forgets what came from it: the memories made of reading it, writing it or
rereading it, and the lines in the feed that told of it (see memory). A note takes
the reply that answered it down with it, even if that reply answered other notes
too, since it may tell what the note said.

Revoking a friend's invite takes down everything they wrote and every reply to them;
the resident forgets every memory about them, and lets its promises to them drift.
What the resident wrote in its own words elsewhere stays: its diary, its nightly
look-backs, its beliefs and lines, and its thoughts.
"""

import sqlite3
from datetime import datetime

from hearth.mail.letters import Letters
from hearth.remembering.memory import Memory
from hearth.resident.threads import Threads
from hearth.storage import transaction


def hide_letter(conn: sqlite3.Connection, letter_id: int, at: datetime) -> list[int]:
    """Take a letter down at `at`, and with a note the reply that answered it, and
    forget what came from them, all at once. Returns the ids of the letters taken
    down, or none if there is no such letter, or it is hidden already."""
    with transaction(conn):
        ids = Letters(conn).hide(letter_id, at)
        Memory(conn).forget_letters(ids)
    return ids


def take_down(conn: sqlite3.Connection, person: str, at: datetime) -> list[int]:
    """Take down every letter to and from a person at `at`, forget what came from
    them and every memory about the person, and let the resident's promises to them
    drift, all at once. Returns the ids of the letters taken down."""
    with transaction(conn):
        ids = Letters(conn).hide_from(person, at)
        memory = Memory(conn)
        memory.forget_letters(ids)
        memory.forget_person(person)
        Threads(conn).drift_promises_to(person, at)
    return ids
