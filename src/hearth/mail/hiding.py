"""Taking letters down, at the owner's word, for good: kept so the rest still fits,
but never shown again, and the resident forgets what came from them. A note takes
its reply too, as that may tell what it said. What the resident wrote in its own
words elsewhere (its diary, beliefs, thoughts) stays.
"""

import sqlite3
from datetime import datetime

from hearth.mail.letters import Letters
from hearth.remembering.memory import Memory
from hearth.resident.threads import Threads
from hearth.storage import transaction


def hide_letter(conn: sqlite3.Connection, letter_id: int, at: datetime) -> list[int]:
    """Take a letter (and a note's reply) down and forget what came from them, at once:
    the ids taken down, none if there is no such letter or it is hidden already."""
    with transaction(conn):
        ids = Letters(conn).hide(letter_id, at)
        Memory(conn).forget_letters(ids)
    return ids


def take_down(conn: sqlite3.Connection, person: str, at: datetime) -> list[int]:
    """Take down every letter to and from `person`, forgetting what came of them and
    every memory of them, and let its promises to them drift: the ids taken down."""
    with transaction(conn):
        ids = Letters(conn).hide_from(person, at)
        memory = Memory(conn)
        memory.forget_letters(ids)
        memory.forget_person(person)
        Threads(conn).drift_promises_to(person, at)
    return ids
