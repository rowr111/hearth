import logging
import random
import sqlite3
from datetime import timedelta

import pytest
from fakes import FakeScreener
from loop_town import (
    AFTERNOON,
    TOWN,
    ChooseFirst,
    FakeReflector,
    FakeWriter,
    Plans,
    Prefer,
    feed,
    kept_texts,
    live,
    locked_on,
    threads_loop,
)

from hearth import storage
from hearth.loop import Loop
from hearth.loop.mail import SCREEN_AGAIN_AFTER
from hearth.mail.board import BOARD_SIZE, Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.remembering.memory import Memory
from hearth.resident.threads import ProposedThread
from hearth.thinking.screening import Verdict
from hearth.thinking.writer import LetterText, PinText
from hearth.town.clock import ManualClock
from hearth.town.finds import Find, Finds

# --- Mail -------------------------------------------------------------------------


def test_juniper_reads_the_keeper_s_note(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "I planted some thyme for you.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("check the mailbox"),
        letters=letters,
        keeper="the Keeper",
    )
    loop.needs.levels["company"] = 0.6
    loop.step()
    assert loop.world.state.underway.move.label == "check the mailbox"
    clock.advance(timedelta(minutes=5))
    loop.step()

    assert feed(conn, "noticed") == [
        'read a note from the Keeper: "I planted some thyme for you."'
    ]
    assert letters.unread() == []
    assert loop.needs.levels["company"] < 0.6
    [about] = conn.execute(
        "SELECT text FROM memories WHERE person = 'keeper'"
    ).fetchall()
    assert about["text"] == 'the Keeper wrote: "I planted some thyme for you."'


def test_with_no_mail_the_mailbox_is_not_on_offer(conn):
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        ChooseFirst("check the mailbox"),
        letters=Letters(conn),
    )
    loop.step()
    assert loop.world.state.underway.move.label != "check the mailbox"


class LetterWriter(FakeWriter):
    """Writes back `text` to every letter; with none, writes nothing; or, if
    `rests`, lets every one rest."""

    def __init__(self, text="Thank you, Keeper.", rests=False):
        super().__init__()
        self.letter_text = text
        self.rests = rests
        self.letter_contexts = []

    def write_letter(self, context):
        self.letter_contexts.append(context)
        if self.rests:
            return LetterText(None)
        return None if self.letter_text is None else LetterText(self.letter_text)


def test_juniper_reads_the_note_and_writes_back(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "How is the workshop?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    assert loop.world.state.underway.move.label == "write a reply"
    clock.advance(timedelta(minutes=10))
    loop.step()

    [context] = writer.letter_contexts
    assert context.sender == "the Keeper"
    assert [letter.text for letter in context.letters] == ["How is the workshop?"]
    # The owner is no friend, so it is told no friendship.
    assert context.friendship is None
    assert letters.unanswered() == []
    assert letters.recent(KEEPER)[-1].text == "Thank you, Keeper."
    assert "wrote back to the Keeper" in feed(conn, "did")
    texts = [
        row["text"]
        for row in conn.execute(
            "SELECT text FROM memories WHERE person = 'keeper' ORDER BY id"
        )
    ]
    assert texts[-1] == 'wrote back to the Keeper: "Thank you, Keeper."'


def test_a_friend_s_note_is_read_and_answered_by_their_username(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    letters = Letters(conn)
    letters.leave(mossy.id, AFTERNOON, "Hello from the hill.")
    writer = LetterWriter(text="Hello, Mossy.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
        screener=FakeScreener(),
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    assert feed(conn, "noticed") == ['read a note from Mossy: "Hello from the hill."']
    clock.advance(timedelta(minutes=10))
    loop.step()

    [context] = writer.letter_contexts
    assert context.sender == "Mossy"
    # The note it read is their first day in touch.
    assert context.friendship == (
        "You are getting to know Mossy: they have written to you on one day."
    )
    assert letters.recent(mossy.id)[-1].text == "Hello, Mossy."
    texts = [
        row["text"]
        for row in conn.execute(
            "SELECT text FROM memories WHERE person = ? ORDER BY id", (mossy.id,)
        )
    ]
    assert texts == [
        'Mossy wrote: "Hello from the hill."',
        'wrote back to Mossy: "Hello, Mossy."',
    ]


def screening_loop(conn, clock, screener):
    return Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("check the mailbox"),
        letters=Letters(conn),
        keeper="the Keeper",
        screener=screener,
    )


def test_a_friend_s_note_discarded_when_checked_never_reaches_juniper(conn, caplog):
    caplog.set_level(logging.INFO, logger="hearth.loop")
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    note = Letters(conn).leave(mossy.id, AFTERNOON, "Call me on 555-0100!")
    clock = ManualClock(AFTERNOON)
    screener = FakeScreener(Verdict(False, "shares a phone number"))
    loop = screening_loop(conn, clock, screener)
    loop.step()
    assert screener.checked == ["Call me on 555-0100!"]
    discarded = loop.mail.letters.get(note.id)
    assert (discarded.screening, discarded.text) == ("discarded", "")
    # The log says so, but nothing of the note, nor why.
    assert "A note from Mossy was discarded." in caplog.messages
    assert not [said for said in caplog.messages if "phone" in said or "555" in said]
    assert loop.mail.letters.unread() == []
    assert "mail waiting" not in loop.world.conditions
    live(loop, clock, hours=1)
    assert loop.mail.letters.get(note.id).read_at is None
    assert not [text for text in feed(conn) if "555-0100" in text]


def test_the_owner_s_notes_are_never_checked(conn):
    Letters(conn).leave(KEEPER, AFTERNOON, "Hello, Juniper!")
    screener = FakeScreener()
    loop = screening_loop(conn, ManualClock(AFTERNOON), screener)
    loop.step()
    assert screener.checked == []
    assert [letter.text for letter in loop.mail.letters.unread()] == ["Hello, Juniper!"]


def test_a_note_that_cannot_be_checked_yet_waits_and_is_tried_again_later(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    letters = Letters(conn)
    letters.leave(mossy.id, AFTERNOON, "One.")
    letters.leave(mossy.id, AFTERNOON, "Two.")
    clock = ManualClock(AFTERNOON)
    screener = FakeScreener(None)
    loop = screening_loop(conn, clock, screener)
    loop.step()
    # The rest wait with the one that could not be checked.
    assert screener.checked == ["One."]
    assert [note.text for note in letters.waiting_to_screen()] == ["One.", "Two."]
    clock.advance(SCREEN_AGAIN_AFTER - timedelta(seconds=1))
    loop.step()
    assert screener.checked == ["One."]
    screener.verdict = Verdict(True)
    clock.advance(timedelta(seconds=1))
    loop.step()
    assert screener.checked == ["One.", "One.", "Two."]
    assert letters.waiting_to_screen() == []


def test_without_a_screener_a_friend_s_note_waits_unchecked(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=1))
    note = Letters(conn).leave(mossy.id, AFTERNOON, "Hello!")
    clock = ManualClock(AFTERNOON)
    loop = screening_loop(conn, clock, None)
    live(loop, clock, hours=1)
    assert [waiting.id for waiting in loop.mail.letters.waiting_to_screen()] == [
        note.id
    ]
    assert loop.mail.letters.unread() == []


def test_what_it_reads_and_writes_back_is_tied_to_the_letter(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON, "How is the workshop?")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=LetterWriter(),
        letters=letters,
        keeper="the Keeper",
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    clock.advance(timedelta(minutes=10))
    loop.step()
    [reply] = [
        letter for letter in letters.latest() if letter.direction == "from resident"
    ]
    tied = [
        (row["text"], row["letter"])
        for row in conn.execute(
            "SELECT text, letter FROM feed WHERE letter IS NOT NULL ORDER BY id"
        )
    ]
    assert tied == [
        ('read a note from the Keeper: "How is the workshop?"', note.id),
        ("wrote back to the Keeper", reply.id),
    ]
    tied = [
        (row["text"], row["letter"])
        for row in conn.execute(
            "SELECT text, letter FROM memories WHERE letter IS NOT NULL ORDER BY id"
        )
    ]
    assert tied == [
        ('the Keeper wrote: "How is the workshop?"', note.id),
        ('wrote back to the Keeper: "Thank you, Keeper."', reply.id),
    ]


def test_when_no_reply_comes_the_letter_still_waits_for_one(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON, "Hello?")
    letters.mark_read([note], AFTERNOON)
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply"),
        writer=LetterWriter(text=None),
        letters=letters,
    )
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert "sat down to write back but found no words" in feed(conn, "did")
    assert [letter.text for letter in letters.unanswered()] == ["Hello?"]


def test_a_letter_is_written_with_the_promises_to_that_person(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "How is the workshop?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop, threads = threads_loop(
        conn,
        clock,
        Prefer("write a reply", "check the mailbox"),
        None,
        writer=writer,
        letters=letters,
    )
    threads.revise(
        [
            ProposedThread(
                "tell the Keeper about the watch",
                "How is the workshop",
                kind="promise",
                person="keeper",
            ),
            ProposedThread("oil the hinges", "How is the workshop", kind="promise"),
        ],
        ["How is the workshop?"],
        AFTERNOON - timedelta(hours=1),
    )
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.letter_contexts
    assert context.promises == ["tell the Keeper about the watch"]


def test_what_a_letter_says_brings_back_an_earlier_day(conn):
    Memory(conn).remember(
        AFTERNOON - timedelta(days=4),
        "stream",
        "found a blue feather by the stream",
        0.4,
    )
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "Did you ever find another blue feather?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.letter_contexts
    assert "found a blue feather by the stream" in [
        r.text for r in context.recollections
    ]


def test_it_can_reread_your_old_notes_and_think_of_you(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON - timedelta(days=3), "The moths are back.")
    letters.mark_read([note], AFTERNOON - timedelta(days=3))
    Memory(conn).remember(
        AFTERNOON - timedelta(days=2),
        "home",
        "the Keeper wrote about moths",
        0.6,
        person=KEEPER,
    )
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("reread your old notes", "tidy the den"),
        letters=letters,
        keeper="the Keeper",
    )
    loop.needs.levels["company"] = 0.5
    live(loop, clock, hours=0.2)
    assert 'reread a note from the Keeper: "The moths are back."' in feed(
        conn, "noticed"
    )
    assert loop.needs.levels["company"] < 0.5
    [recall_days] = conn.execute(
        "SELECT recall_days FROM memories WHERE text = 'the Keeper wrote about moths'"
    ).fetchone()
    assert recall_days == 1


def test_a_friend_s_old_note_can_be_reread_too(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=5))
    letters = Letters(conn)
    note = letters.leave(
        mossy.id, AFTERNOON - timedelta(days=3), "Hello from the hill."
    )
    letters.mark_read([note], AFTERNOON - timedelta(days=3))
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("reread your old notes", "tidy the den"),
        letters=letters,
        keeper="the Keeper",
    )
    assert "has notes" in loop.world.conditions
    live(loop, clock, hours=0.2)
    assert 'reread a note from Mossy: "Hello from the hill."' in feed(conn, "noticed")
    [person, letter] = conn.execute(
        "SELECT person, letter FROM memories WHERE text LIKE 'reread a note from Mossy%'"
    ).fetchone()
    assert (person, letter) == (mossy.id, note.id)


def test_with_no_notes_yet_there_is_nothing_to_reread(conn):
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("tidy the den"),
        letters=Letters(conn),
    )
    assert "has notes" not in loop.world.conditions
    assert "reread your old notes" not in [m.label for m in loop.world.offered_moves()]


def test_the_first_note_from_the_keeper_is_kept_at_once(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "Hello, little one.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("check the mailbox"),
        letters=letters,
        keeper="the Keeper",
    )
    live(loop, clock, hours=0.2)
    assert 'the Keeper wrote: "Hello, little one."' in kept_texts(conn)
    letters.leave(KEEPER, clock.now(), "And again.")
    live(loop, clock, hours=0.2)
    assert 'the Keeper wrote: "And again."' not in kept_texts(conn)


def test_writing_back_brings_back_what_its_promises_to_them_were_made_from(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(yesterday, "workshop", "the pocket watch finally ticked", 0.6)
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread(
            "tell the Keeper about the watch",
            "the pocket watch finally ticked",
            kind="promise",
            person="keeper",
        )
    ]
    letters = Letters(conn)
    writer = LetterWriter()
    loop, _ = threads_loop(
        conn,
        clock,
        Prefer("write a reply", "check the mailbox", "tidy the den"),
        reflector,
        letters=letters,
        writer=writer,
    )
    loop.step()  # reflects on yesterday and opens the promise
    letters.leave(KEEPER, clock.now(), "What have you been making?")
    clock.advance(timedelta(minutes=30))
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    [context] = writer.letter_contexts
    assert "the pocket watch finally ticked" in [r.text for r in context.recollections]


def test_mail_that_fails_partway_is_read_again_whole(conn, monkeypatch):
    letters = Letters(conn)
    moss = letters.leave(KEEPER, AFTERNOON, "The moss is soft.")
    kettle = letters.leave(KEEPER, AFTERNOON, "The kettle is on.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Prefer("check the mailbox"), letters=letters)
    loop.step()
    clock.advance(timedelta(minutes=5))
    # The first letter is read and remembered before the second fails to be.
    locked_on(monkeypatch, Memory, "remember", call=2)
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert len(letters.unread()) == 2
    assert feed(conn, "noticed") == []
    loop.world.state.underway = None  # free to check again right away
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    assert letters.unread() == []
    assert len(feed(conn, "noticed")) == 2
    remembered = [
        row[0]
        for row in conn.execute(
            "SELECT letter FROM memories WHERE letter IS NOT NULL ORDER BY letter"
        )
    ]
    assert remembered == [moss.id, kettle.id]


# --- The noticeboard --------------------------------------------------------------


def test_writing_back_brings_up_what_they_ask_about_but_nobody_else(conn):
    finds = Finds(conn, [Find("a rusty key", "stream", "object", "a rusty key")])
    finds.come_across("stream", AFTERNOON - timedelta(days=2), random.Random(0))
    finds.keep_held(AFTERNOON - timedelta(days=2))
    letters = Letters(conn)
    other = letters.leave("friend", AFTERNOON - timedelta(days=1), "A key, too?")
    letters.mark_read([other], AFTERNOON - timedelta(days=1))
    letters.reply([other], AFTERNOON - timedelta(days=1), "Yes, a rusty one.")
    letters.leave(KEEPER, AFTERNOON, "Do you still have that key?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
        finds=finds,
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    clock.advance(timedelta(minutes=10))
    loop.step()

    [context] = writer.letter_contexts
    assert context.known[0].startswith("a rusty key, which you found 2 days ago")
    for words in ("A key, too?", "a rusty one", "someone", "Do you still have"):
        assert not any(words in line for line in context.known)


POND = PinText("wish", "I wish the garden had a pond.")


class PinWriter(LetterWriter):
    def __init__(self, pin=POND):
        super().__init__()
        self.pin = pin
        self.pin_contexts = []

    def write_pin(self, context):
        self.pin_contexts.append(context)
        return self.pin


def board_loop(conn, writer, *favorites):
    clock = ManualClock(AFTERNOON)
    board = Board(conn)
    letters = Letters(conn)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer(*favorites),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
        board=board,
    )
    return loop, clock, board, letters


def test_at_the_noticeboard_it_sees_what_is_pinned_and_how_many_answered(conn):
    loop, _, board, letters = board_loop(conn, PinWriter(), "tidy the den")
    question = board.pin(
        AFTERNOON - timedelta(days=1), "question", "Why is moss green?"
    )
    board.pin(AFTERNOON - timedelta(hours=1), "wish", "I wish for a pond.")
    # Two answers from one person count once; one not read yet does not count.
    answers = [
        letters.leave(KEEPER, AFTERNOON - timedelta(hours=3), text, question.id)
        for text in ("It likes the rain.", "Or the shade.")
    ]
    letters.mark_read(answers, AFTERNOON - timedelta(hours=2))
    letters.leave("friend", AFTERNOON - timedelta(hours=2), "Hm.", question.id)
    loop.world.state.location = "garden"
    [notice] = loop.world.observe().notices
    assert "(pinned yesterday, answered by one person)" in notice
    assert "(pinned earlier today, no answer read yet)" in notice
    loop.world.state.location = "home"
    assert not [n for n in loop.world.observe().notices if "noticeboard" in n]


def test_at_home_it_sees_the_mailbox_flag_up_while_mail_is_waiting(conn):
    loop, _, _, letters = board_loop(conn, PinWriter(), "tidy the den")
    flag = "The mailbox flag is up: there is mail waiting."
    from_afar = (
        "From here you can see the mailbox flag is up at home: there is mail waiting."
    )
    loop.world.state.location = "home"
    assert flag not in loop.world.observe().notices
    note = letters.leave(KEEPER, AFTERNOON - timedelta(hours=1), "Hello, Juniper!")
    assert flag in loop.world.observe().notices
    assert from_afar not in loop.world.observe().notices
    # The garden has the den in sight, so it sees the flag from there too; the
    # workshop does not.
    loop.world.state.location = "garden"
    assert from_afar in loop.world.observe().notices
    assert flag not in loop.world.observe().notices
    loop.world.state.location = "workshop"
    assert not [n for n in loop.world.observe().notices if "mailbox" in n]
    letters.mark_read([note], AFTERNOON)
    for place in ("home", "garden"):
        loop.world.state.location = place
        assert not [n for n in loop.world.observe().notices if "mailbox" in n]


def test_an_empty_noticeboard_says_so(conn):
    loop, _, _, _ = board_loop(conn, PinWriter(), "tidy the den")
    loop.world.state.location = "garden"
    assert "The noticeboard is empty." in loop.world.observe().notices


def test_a_pin_brings_up_where_it_is_but_nothing_tied_to_a_person(conn):
    writer = PinWriter()
    loop, clock, _, letters = board_loop(
        conn, writer, "pin something on the noticeboard", "go to the garden"
    )
    note = letters.leave(KEEPER, AFTERNOON - timedelta(days=1), "I love the garden.")
    letters.mark_read([note], AFTERNOON - timedelta(days=1))
    letters.reply([note], AFTERNOON - timedelta(days=1), "So do I.")
    loop.step()  # walks to the garden
    clock.advance(timedelta(minutes=2))
    loop.step()  # arrives, starts pinning
    clock.advance(timedelta(minutes=5))
    loop.step()

    [context] = writer.pin_contexts
    assert any(line.startswith("the garden:") for line in context.known)
    assert not any("Keeper" in line or "So do I" in line for line in context.known)


def test_juniper_pins_a_wish_in_the_garden(conn):
    writer = PinWriter()
    loop, clock, board, _ = board_loop(
        conn, writer, "pin something on the noticeboard", "go to the garden"
    )
    loop.step()  # walks to the garden
    clock.advance(timedelta(minutes=2))
    loop.step()  # arrives, starts pinning
    assert loop.world.state.underway.move.label == "pin something on the noticeboard"
    clock.advance(timedelta(minutes=5))
    loop.step()

    [pin] = board.pinned()
    assert (pin.kind, pin.text) == ("wish", "I wish the garden had a pond.")
    assert writer.pin_contexts[0].keeper == "the Keeper"
    assert 'pinned a wish on the noticeboard: "I wish the garden had a pond."' in feed(
        conn, "did"
    )


def test_a_second_pin_on_a_board_the_first_filled_is_refused_before_writing(conn):
    board = Board(conn)
    for n in range(BOARD_SIZE - 1):
        board.pin(AFTERNOON, "question", f"Question number {n}?")
    writer = PinWriter()
    pin = "pin something on the noticeboard"
    loop = Loop(
        conn,
        TOWN,
        clock := ManualClock(AFTERNOON),
        Plans("go to the garden", pin, pin),
        writer=writer,
        board=board,
    )
    loop.step()  # walks to the garden
    clock.advance(timedelta(minutes=2))
    loop.step()  # arrives, starts pinning
    clock.advance(timedelta(minutes=5))
    loop.step()  # the first pin fills the board, so the second is not started
    assert len(writer.pin_contexts) == 1
    assert len(board.pinned()) == BOARD_SIZE
    assert any(text.startswith(f"could not {pin}:") for text in feed(conn))


def test_a_planned_fourth_go_in_a_row_is_refused_as_had_enough(conn):
    clock = ManualClock(AFTERNOON)
    loop = Loop(conn, TOWN, clock, Plans("tidy the den", "tidy the den"))
    loop.needs.recent = ["tidy the den", "tidy the den"]
    loop.step()  # the third go in a row
    clock.advance(timedelta(minutes=20))
    loop.step()
    refused = "could not tidy the den: you have had enough of tidying the den for now"
    assert refused in feed(conn)


def test_an_answer_to_a_wish_is_read_as_its_answer(conn):
    loop, clock, board, letters = board_loop(conn, PinWriter(), "check the mailbox")
    pin = board.pin(AFTERNOON, "wish", "I wish the garden had a pond.")
    letters.leave(KEEPER, AFTERNOON, "I will dig one this weekend!", about_wish=pin.id)
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()

    answer = (
        'read the Keeper\'s answer to "I wish the garden had a pond.": '
        '"I will dig one this weekend!"'
    )
    assert feed(conn, "noticed") == [answer]
    assert board.get(pin.id).answered_at is not None


def test_taking_something_down_from_the_noticeboard(conn):
    loop, clock, board, _ = board_loop(
        conn,
        PinWriter(),
        "take something down from the noticeboard",
        "go to the garden",
    )
    board.pin(AFTERNOON, "question", "Where do moths go by day?")
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    assert board.pinned() == []
    assert 'took "Where do moths go by day?" down from the noticeboard' in feed(
        conn, "did"
    )


def test_when_nothing_comes_to_mind_nothing_is_pinned(conn):
    loop, clock, board, _ = board_loop(
        conn,
        PinWriter(pin=None),
        "pin something on the noticeboard",
        "go to the garden",
    )
    loop.step()
    clock.advance(timedelta(minutes=2))
    loop.step()
    clock.advance(timedelta(minutes=5))
    loop.step()
    assert board.pinned() == []
    assert "stood at the noticeboard but could not think what to pin" in feed(
        conn, "did"
    )


def test_a_note_left_through_another_connection_is_seen_on_the_next_tick(
    conn, tmp_path
):
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("check the mailbox"),
        letters=Letters(conn),
    )
    loop.step()
    loop.mail.letters.unread()  # a read left open after the tick's last write
    page = storage.connect(tmp_path / "hearth.sqlite3")  # the note page's connection
    try:
        Letters(page).leave(KEEPER, AFTERNOON, "Hello from the page!")
    finally:
        page.close()
    loop.world.state.underway = None  # free to choose again right away
    loop.step()
    assert loop.world.state.underway.move.label == "check the mailbox"


# --- Conversations ----------------------------------------------------------------


def test_each_conversation_is_answered_alone_with_what_came_before_it(conn):
    writer = LetterWriter()
    loop, _, board, letters = board_loop(conn, writer, "tidy the den")
    pin = board.pin(AFTERNOON - timedelta(days=1), "wish", "I wish for a pond.")
    began = letters.leave(KEEPER, AFTERNOON - timedelta(hours=5), "Dig one!", pin.id)
    letters.mark_read([began], AFTERNOON - timedelta(hours=4))
    answered = letters.reply([began], AFTERNOON - timedelta(hours=3), "I will!")
    more = letters.leave(
        KEEPER, AFTERNOON - timedelta(hours=2), "How deep?", conversation=began.id
    )
    other = letters.leave(KEEPER, AFTERNOON - timedelta(hours=1), "Something else.")
    letters.mark_read([more, other], AFTERNOON)

    loop.mail.write_letter(AFTERNOON, "home")
    [context] = writer.letter_contexts
    assert [letter.id for letter in context.letters] == [more.id]
    assert [letter.id for letter in context.earlier] == [began.id, answered.id]
    assert context.pin.id == pin.id
    # The other conversation waits for its own reply.
    assert [letter.id for letter in letters.unanswered()] == [other.id]
    [reply] = letters.conversation(began.id)[-1:]
    assert (reply.direction, reply.in_reply_to) == ("from resident", more.id)


def test_juniper_can_let_a_conversation_rest(conn):
    loop, _, _, letters = board_loop(conn, LetterWriter(rests=True), "tidy the den")
    note = letters.leave(KEEPER, AFTERNOON, "Thank you for the drawing!")
    letters.mark_read([note], AFTERNOON)
    loop.mail.write_letter(AFTERNOON, "home")
    assert letters.unanswered() == []
    assert letters.conversation(note.conversation) == [letters.get(note.id)]
    assert "let the Keeper's letter rest, as it needed no answer" in feed(conn, "did")


def test_a_pin_comes_down_two_real_days_after_its_first_answer(conn):
    loop, clock, board, _ = board_loop(conn, PinWriter(), "tidy the den")
    long_ago = board.pin(AFTERNOON, "wish", "I wish for a pond.")
    lately = board.pin(AFTERNOON, "question", "Why is moss green?")
    board.answered(long_ago.id, AFTERNOON)
    board.answered(lately.id, AFTERNOON + timedelta(days=1))
    clock.advance(timedelta(days=2))
    loop.step()
    assert [pin.id for pin in board.pinned()] == [lately.id]
    assert 'took "I wish for a pond." down from the noticeboard, answered' in feed(
        conn, "did"
    )
