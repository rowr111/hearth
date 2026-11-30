from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.mail.hiding import hide_letter, take_down
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.remembering.memory import Memory
from hearth.resident.threads import ProposedThread, Threads

MORNING = datetime(2026, 11, 30, 9, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield conn
    conn.close()


def exchange(conn, person, text):
    """A note from `person`, read, remembered and answered, as the loop does it;
    the note and the reply."""
    letters, memory = Letters(conn), Memory(conn)
    note = letters.leave(person, MORNING, text)
    letters.screened(note, True, MORNING)
    letters.mark_read([note], MORNING)
    memory.add_feed(MORNING, "noticed", f'read a note: "{text}"', letter=note.id)
    memory.remember(MORNING, "home", f'wrote: "{text}"', 0.6, person, letter=note.id)
    reply = letters.reply([note], MORNING + timedelta(hours=1), f"About {text}")
    memory.add_feed(MORNING, "did", "wrote back", letter=reply.id)
    memory.remember(
        MORNING, "home", "wrote back about it", 0.6, person, letter=reply.id
    )
    return note, reply


def texts(conn, table):
    return [row[0] for row in conn.execute(f"SELECT text FROM {table} ORDER BY id")]


def test_hiding_a_note_forgets_it_and_its_reply(conn):
    note, reply = exchange(conn, "mossy", "Herons!")
    Memory(conn).remember(MORNING, "home", "watered the herbs", 0.5)
    assert hide_letter(conn, note.id, MORNING) == [note.id, reply.id]
    assert Letters(conn).latest() == []
    assert texts(conn, "memories") == ["watered the herbs"]
    assert texts(conn, "feed") == []
    assert hide_letter(conn, note.id, MORNING) == []


def test_revoking_takes_down_everything_to_and_from_them(conn):
    exchange(conn, "mossy", "Herons!")
    mine, _ = exchange(conn, KEEPER, "Moss.")
    memory = Memory(conn)
    memory.remember(MORNING, "home", "Mossy likes herons", 0.6, person="mossy")
    threads = Threads(conn)
    threads.revise(
        [
            ProposedThread(
                "draw Mossy a heron",
                "a heron by the river",
                kind="promise",
                person="mossy",
            ),
            ProposedThread(
                "show the Keeper the moss",
                "the moss by the door",
                kind="promise",
                person=KEEPER,
            ),
        ],
        ["Mossy saw a heron by the river.", "The Keeper likes the moss by the door."],
        MORNING,
    )
    assert len(take_down(conn, "mossy", MORNING + timedelta(days=1))) == 2
    shown = Letters(conn).latest()
    assert [letter.person for letter in shown] == [KEEPER, KEEPER]
    assert texts(conn, "memories") == ['wrote: "Moss."', "wrote back about it"]
    assert texts(conn, "feed") == ['read a note: "Moss."', "wrote back"]
    assert [t.text for t in threads.open_threads()] == ["show the Keeper the moss"]
    assert mine.id in [letter.id for letter in shown]
