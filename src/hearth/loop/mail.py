"""What passes between the resident and people (see mail): friends' notes checked
before it can find them (see screening), the letters it reads, rereads and writes
back, or lets rest, and what it pins on the noticeboard, or takes down: a pin it has
read an answer to comes down by itself a while after, if it has not taken it down
already."""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta

from hearth.loop.life import Life, noticed_in
from hearth.mail.board import Board, BoardError, Pin
from hearth.mail.friendship import Friendships, told
from hearth.mail.letters import Letter, LetterError, Letters
from hearth.mail.people import name_of
from hearth.remembering.keys import letter_key, pin_key
from hearth.remembering.knowledge import Moment
from hearth.remembering.memory import Recollection
from hearth.storage import transaction
from hearth.thinking.screening import Screener
from hearth.thinking.writer import LetterContext, PinContext, Writer
from hearth.town.clock import real_time
from hearth.words import excerpt

# How long, in real time, before trying again to check the notes waiting, after one
# could not be checked (the allowance was spent, or the model could not be reached).
SCREEN_AGAIN_AFTER = timedelta(minutes=5)

# How strong the memory of reading a letter starts: letters matter.
LETTER_MEMORY_STRENGTH = 0.7

# How strong the memory of pinning something, or taking it down, starts.
PIN_MEMORY_STRENGTH = 0.5

# How many of the earlier letters in a conversation it has in front of it when it
# writes back: plenty to carry on from, with room for long ones.
CONVERSATION_SHOWN = 10

# How long, in real time, a pin stays up once the resident has read its first
# answer, if it has not taken it down itself, so others have a while to answer too.
PIN_UP_ONCE_ANSWERED = timedelta(days=2)

log = logging.getLogger(__name__)


class Mail:
    def __init__(
        self,
        life: Life,
        letters: Letters | None = None,
        board: Board | None = None,
        writer: Writer | None = None,
        screener: Screener | None = None,
    ) -> None:
        """`letters` keeps its letters, `board` the noticeboard, and `writer` writes
        its replies and pins. `screener` checks friends' notes before the resident
        can find them; without one, each waits unchecked."""
        self.life = life
        self.letters = letters
        self.board = board
        self.writer = writer
        self.screener = screener
        # When to try again to check the notes waiting, in real time, after one
        # could not be checked.
        self._screen_after: datetime | None = None

    def screen_waiting(self, now: datetime) -> None:
        """Check the friends' notes waiting to be checked, oldest first, before the
        resident can find them (see screening). When one cannot be checked yet, the
        rest wait with it, and none is tried again until SCREEN_AGAIN_AFTER has
        passed (`now` is real time)."""
        if self.screener is None or self.letters is None:
            return
        if self._screen_after is not None and now < self._screen_after:
            return
        waiting = self.letters.waiting_to_screen()
        if not waiting:
            return
        known = self.life.known_people()
        for letter in waiting:
            verdict = self.screener.screen(letter.text)
            if verdict is None:
                self._screen_after = now + SCREEN_AGAIN_AFTER
                return
            self.letters.screened(letter, verdict.passes, self.life.clock.now())
            name = name_of(letter.person, known)
            if verdict.passes:
                log.info("A note from %s passed its check.", name)
            else:
                log.info("A note from %s was discarded.", name)
        self._screen_after = None

    def write_letter(self, at: datetime, place: str) -> None:
        """Write back to the conversation whose letters have waited longest since
        they were read, or let it rest."""
        if self.writer is None or self.letters is None:
            return
        waiting = self.letters.unanswered()
        if not waiting:
            return
        memory, threads = self.life.memory, self.life.threads
        conversation = waiting[0].conversation
        answering = [
            letter for letter in waiting if letter.conversation == conversation
        ]
        person = answering[0].person
        # The rest of the conversation, which it can carry on from, and the pin it
        # began with, if it did.
        whole = self.letters.conversation(conversation) if conversation else answering
        answered = {letter.id for letter in answering}
        earlier = [letter for letter in whole if letter.id not in answered]
        earlier = earlier[-CONVERSATION_SHOWN:]
        pin = self._pin_answered_by(whole[0].about_wish if whole else None)
        sender = name_of(person, self.life.known_people())
        friendship = Friendships(self.life.conn, self.life.clock).of(person)
        context = LetterContext(
            now=at,
            sender=sender,
            letters=answering,
            # What they wrote brings back earlier days it touches on, and so do its
            # promises to them.
            recollections=self._recall_for_letter(person, answering, at),
            feelings=self.life.needs.describe(),
            today=self.life.feed_today(at),
            promises=([t.text for t in threads.promises_to(person)] if threads else ()),
            interests=self.life.described_interests(at),
            # What they wrote, and who they are, bring up what it knows; the letters
            # it is answering are already in front of it, and so are the earlier ones
            # in their conversation.
            known=self.life.knowledge.known(
                Moment(
                    text="\n".join(letter.text for letter in answering),
                    person=person,
                    told=frozenset(
                        letter_key(letter.id) for letter in [*earlier, *answering]
                    ),
                ),
                at,
            ),
            # Reading mail asks no model, so it is told how well it knows a friend
            # as it writes back to them.
            friendship=None if friendship is None else told(sender, friendship),
            earlier=earlier,
            pin=pin,
        )
        written = self.writer.write_letter(context)
        # The reply, and what it makes of writing it, go in together.
        with transaction(self.life.conn):
            if written is not None and written.text is None:
                # It lets the conversation rest; taking the letter down takes what it
                # made of it too (see hiding).
                self.letters.rest(answering, at)
                memory.add_feed(
                    at,
                    "did",
                    f"let {sender}'s letter rest, as it needed no answer",
                    letter=answering[-1].id,
                )
                log.info("Let a letter from %s rest.", sender)
                return
            reply = None
            if written is not None and written.text is not None:
                try:
                    reply = self.letters.reply(answering, at, written.text)
                except LetterError as error:
                    log.info("The reply could not be kept: %s", error)
            if reply is None:
                memory.add_feed(at, "did", "sat down to write back but found no words")
                return
            # Both come from the reply, so taking it down takes them too (see hiding).
            memory.add_feed(at, "did", f"wrote back to {sender}", letter=reply.id)
            memory.remember(
                at,
                place,
                f'wrote back to {sender}: "{excerpt(reply.text)}"',
                LETTER_MEMORY_STRENGTH,
                person=person,
                letter=reply.id,
            )
        log.info("Wrote back to %s (%d words).", sender, len(reply.text.split()))

    def _recall_for_letter(
        self, person: str, answering: Sequence[Letter], at: datetime
    ) -> list[Recollection]:
        """What it remembers when writing back to someone: memories about them,
        those their letters touch on, and those linked to its promises to them."""
        memory, threads = self.life.memory, self.life.threads
        recalled = memory.recall_about(
            person, at, cue="\n".join(letter.text for letter in answering)
        )
        if threads is not None:
            linked = [
                memory_id
                for thread in threads.promises_to(person)
                for memory_id in threads.memories_of(thread.id)
            ]
            recalled += memory.bring_back(list(dict.fromkeys(linked)), at)
        return sorted(recalled, key=lambda recollection: recollection.at)

    def read_mail(self, at: datetime, place: str) -> None:
        """Read every letter waiting in the mailbox, and remember each one, all at
        once: if it fails partway, none is read, and they are read on the next visit
        as if for the first time."""
        if self.letters is None:
            return
        memory = self.life.memory
        with transaction(self.life.conn):
            waiting = self.letters.unread()
            # The very first note from someone is a big moment.
            heard_from: set[str] = set()
            known = self.life.known_people()
            for letter in waiting:
                first = letter.person not in heard_from and not self.letters.read_from(
                    letter.person
                )
                heard_from.add(letter.person)
                sender = name_of(letter.person, known)
                pin = self._pin_answered_by(letter.about_wish)
                if pin is not None:
                    read = f'read {sender}\'s answer to "{pin.text}": "{letter.text}"'
                    remembered = (
                        f'{sender} answered "{excerpt(pin.text)}": '
                        f'"{excerpt(letter.text)}"'
                    )
                    self.board.answered(pin.id, at)
                elif letter.in_reply_to is not None:
                    # More in a conversation they are in the middle of.
                    read = f'read {sender}\'s next letter: "{letter.text}"'
                    remembered = f'{sender} wrote again: "{excerpt(letter.text)}"'
                else:
                    read = f'read a note from {sender}: "{letter.text}"'
                    remembered = f'{sender} wrote: "{excerpt(letter.text)}"'
                # Both come from the letter, so taking it down takes them too.
                memory.add_feed(at, "noticed", read, letter=letter.id)
                memory.remember(
                    at,
                    place,
                    remembered,
                    LETTER_MEMORY_STRENGTH,
                    person=letter.person,
                    big=first,
                    letter=letter.id,
                )
            self.letters.mark_read(waiting, at)
        log.info("Read %d letters.", len(waiting))

    def reread_notes(self, at: datetime, place: str) -> None:
        """Reread one of the notes it has had, from anyone, at random, and think of who
        wrote it."""
        if self.letters is None:
            return
        notes = self.letters.read_notes()
        if not notes:
            return
        note = self.life.rng.choice(notes)
        text = (
            f"reread a note from {name_of(note.person, self.life.known_people())}: "
            f'"{excerpt(note.text)}"'
        )
        with transaction(self.life.conn):
            self.life.reread(at, place, text, person=note.person, letter=note.id)
            # What it remembers of them comes back, which counts as being reminded.
            self.life.memory.recall_about(note.person, at, cue=note.text)

    def _pin_answered_by(self, about_wish: int | None) -> Pin | None:
        if about_wish is None or self.board is None:
            return None
        return self.board.get(about_wish)

    def pin(self, at: datetime, place: str) -> None:
        """Pin a wish or a question on the noticeboard."""
        if self.writer is None or self.board is None:
            return
        pinned = self.board.pinned()
        today = self.life.feed_today(at)
        noticed = noticed_in(today)
        context = PinContext(
            now=at,
            keeper=self.life.keeper,
            pinned=pinned,
            feelings=self.life.needs.describe(),
            today=today,
            interests=self.life.described_interests(at),
            # What it noticed today, what is pinned already, and where it is bring up
            # what it knows; anyone may read the board, so nothing tied to a person.
            known=self.life.knowledge.known(
                Moment(
                    text="\n".join(noticed + [pin.text for pin in pinned]),
                    place=place,
                    told=frozenset(pin_key(pin.id) for pin in pinned),
                    public=True,
                ),
                at,
            ),
        )
        written = self.writer.write_pin(context)
        # The pin, and what it makes of pinning it, go in together.
        with transaction(self.life.conn):
            pin = None
            if written is not None:
                try:
                    pin = self.board.pin(at, written.kind, written.text)
                except BoardError as error:
                    log.info("Nothing pinned: %s", error)
            if pin is None:
                self.life.memory.add_feed(
                    at,
                    "did",
                    "stood at the noticeboard but could not think what to pin",
                )
                return
            text = f'pinned a {pin.kind} on the noticeboard: "{pin.text}"'
            self.life.memory.note(at, "did", text, place, PIN_MEMORY_STRENGTH)

    def take_down(self, at: datetime, place: str) -> None:
        """Take one thing down from the noticeboard."""
        if self.board is None:
            return
        with transaction(self.life.conn):
            self._took_down(self.board.take_down(at), at, place)

    def take_down_long_answered(self, at: datetime, now: datetime) -> None:
        """Take down every pin whose first answer it read PIN_UP_ONCE_ANSWERED ago or
        more (`now` is real time), if it has not taken it down itself: it has heard
        enough about it."""
        if self.board is None:
            return
        clock = self.life.clock
        due = [
            pin
            for pin in self.board.pinned()
            if pin.answered_at is not None
            and now - real_time(clock, pin.answered_at) >= PIN_UP_ONCE_ANSWERED
        ]
        if not due:
            return
        with transaction(self.life.conn):
            for pin in due:
                self._took_down(self.board.take_down(at, pin.id), at, self.life.place)

    def _took_down(self, pin: Pin | None, at: datetime, place: str) -> None:
        """What it makes of having taken `pin` down, if it took one."""
        if pin is None:
            return
        answered = ", answered" if pin.answered_at else ""
        text = f'took "{excerpt(pin.text)}" down from the noticeboard{answered}'
        self.life.memory.note(at, "did", text, place, PIN_MEMORY_STRENGTH)
