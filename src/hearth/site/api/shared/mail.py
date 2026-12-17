"""The mail as the pages show it: conversations, the forms to write a note,
the noticeboard's pins, and how well it knows a friend."""

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from hearth.mail.board import Board, Pin
from hearth.mail.friendship import Friendship, Friendships
from hearth.mail.letters import MAX_LETTER_CHARS, Letter, Letters
from hearth.mail.people import name_of
from hearth.site.api.shared.page import Data, Page, listed, real_moment_of, written
from hearth.site.context import PageContext
from hearth.site.when import real_month_name, real_when, real_year
from hearth.site.words import Words
from hearth.town.clock import real_clock, real_time, to_local, town_at

# Latest conversations a list shows; earlier ones go by year and month.
CONVERSATIONS_SHOWN = 10
# A conversation's latest letters shown; earlier ones are folded away.
LETTERS_UNFOLDED = 4
# How long, in real time, a friend's note counts toward their day's notes.
NOTES_COUNTED_FOR = timedelta(days=1)


@dataclass(frozen=True)
class Conversations:
    """Conversations as the note page and Letters list them: the reader's own, if
    `yours` names them (with their notes still waiting or discarded), and none of
    `besides`'s; `write` gives each person their form to write back."""

    page: Page
    yours: str | None = None
    besides: str | None = None
    write: Mapping[str, Data] = field(default_factory=dict)

    def shown(self, heading: str, nothing: str, month: str = "") -> Data:
        """The latest conversations, and earlier ones by year and month, with the
        one `month` names open."""
        letters, yours, besides = Letters(self.page.conn), self.yours, self.besides
        latest = letters.conversations(CONVERSATIONS_SHOWN, yours, besides, yours)
        earlier = letters.earlier_conversations(
            CONVERSATIONS_SHOWN, yours, besides, yours
        )

        def opened(chosen: list[int]) -> list[Data]:
            return self._items(letters.these_conversations(chosen, yours))

        return {
            **listed(heading, self._items(latest), nothing),
            "earlier": self._earlier(earlier, month, opened),
        }

    def _items(self, conversations: Sequence[Sequence[Letter]]) -> list[Data]:
        return [self._conversation(letters) for letters in conversations]

    def _earlier(
        self,
        earlier: Sequence[tuple[int, datetime]],
        month: str,
        opened: Callable[[list[int]], list[Data]],
    ) -> Data | None:
        """The conversations before the latest, by the real month of their latest
        letter, newest first; the newest year and `month` open, `opened` making
        that month's. None if there are none."""
        if not earlier:
            return None
        words, clock = self.page.words, self.page.context.clock
        # Each month's conversations, and a moment to name it by, newest first.
        months: dict[str, list[int]] = {}
        named_by: dict[str, datetime] = {}
        for conversation, latest in earlier:
            moment = real_time(clock, latest)
            key = f"{to_local(moment):%Y-%m}"
            months.setdefault(key, []).append(conversation)
            named_by.setdefault(key, moment)
        years: dict[str, list[str]] = {}
        for key in months:
            years.setdefault(key[:4], []).append(key)

        def counted(conversations: int) -> str:
            return words.say("conversations.count", count=conversations)

        return {
            "heading": words.say("conversations.archive"),
            "years": [
                {
                    "year": real_year(words, named_by[keys[0]]),
                    "count": counted(sum(len(months[key]) for key in keys)),
                    "open": index == 0 or month in keys,
                    "months": [
                        {
                            "month": key,
                            "name": real_month_name(words, named_by[key]),
                            "count": counted(len(months[key])),
                            "items": opened(months[key]) if key == month else None,
                        }
                        for key in keys
                    ],
                }
                for index, keys in enumerate(years.values())
            ],
        }

    def _conversation(self, letters: Sequence[Letter]) -> Data:
        """A conversation, from its letters, oldest first."""
        page = self.page
        words, name = page.words, page.names.name
        person = letters[0].person
        yours = person == self.yours
        if yours:
            heading = words.say("conversations.with_you", name=name)
        else:
            friend = name_of(person, page.known)
            heading = words.say("conversations.with", name=name, friend=friend)
        began = next(
            (letter.about_wish for letter in letters if letter.about_wish is not None),
            None,
        )
        pin = None if began is None else Board(page.conn).get(began)
        earlier, latest = letters[:-LETTERS_UNFOLDED], letters[-LETTERS_UNFOLDED:]

        def lines(shown: Sequence[Letter]) -> list[Data]:
            return [self._letter_line(letter, yours) for letter in shown]

        return {
            # Its first letter's id, which the noticeboard links to ("#conversation-3").
            "id": letters[0].conversation,
            "heading": heading,
            "answering": (
                None
                if pin is None
                else words.say("note.answering", pin=page.said.text(pin.text))
            ),
            "earlier": (
                {
                    "summary": words.say("conversations.earlier", count=len(earlier)),
                    "items": lines(earlier),
                }
                if earlier
                else None
            ),
            "items": lines(latest),
            "stands": self._stands(latest[-1]),
            "write": self.write.get(person),
        }

    def _letter_line(self, letter: Letter, yours: bool) -> Data:
        """A letter: who wrote it (by name, or as the reader), when, in real time,
        and what it says; a note only its writer sees says it waits or was
        discarded."""
        page = self.page
        words = page.words
        reply = letter.direction == "from resident"
        if reply:
            who = page.names.name
        elif yours:
            who = words.say("conversations.you")
        else:
            who = name_of(letter.person, page.known)
        waiting = letter.screening == "waiting"
        discarded = letter.screening == "discarded"
        return {
            "id": letter.id,
            "who": who,
            "at": real_moment_of(words, page.context.clock, letter.at),
            "reply": reply,
            "status": words.say("note.waiting") if waiting else None,
            "waiting": waiting,
            "discarded": discarded,
            "said": (
                {"text": words.say("note.discarded")}
                if discarded
                else written(page.said, letter.text)
            ),
        }

    def _stands(self, latest: Letter) -> str | None:
        """Where a conversation stands, if its latest letter is a note that passed:
        in the mailbox, read, or let rest; else None."""
        words, name = self.page.words, self.page.names.name
        if latest.direction == "from resident" or latest.screening != "passed":
            return None
        if latest.answered_at is not None:
            # Answered with no reply: let rest; a reply taken down says nothing.
            if latest.answered_by is None:
                return words.say("conversations.resting", name=name)
            return None
        if latest.read_at is not None:
            when = real_when(words, real_time(self.page.context.clock, latest.read_at))
            return words.say("conversations.read", name=name, when=when)
        return words.say("conversations.in_the_mailbox", name=name)


def write_back(
    words: Words, sender: str | None = None, again: str | None = None
) -> Data:
    """The form to write back in a conversation; `sender` lets the owner try a
    friend's on this machine, and `again` says when its writer may write again."""
    return {
        "from": sender,
        "label": words.say("conversations.write_back"),
        "send": words.say("note.send"),
        "max": MAX_LETTER_CHARS,
        "again": again,
    }


def pin_item(page: Page, pin: Pin, answered: set[int]) -> Data:
    """A pin on the noticeboard, and whether a note has answered it."""
    words = page.words
    return {
        "kind": pin.kind,
        "kindShown": words.say(f"cards.board.kinds.{pin.kind}"),
        "said": written(page.said, pin.text),
        "answered": words.say("cards.board.answered") if pin.id in answered else None,
    }


def about_choice(
    page: Page, pinned: list[Pin], answered: set[int], yours: Mapping[int, int]
) -> Data | None:
    """Which pin a note answers, if any are pinned. One the writer answered
    (`yours`) cannot be chosen: they go on in the conversation it began."""
    if not pinned:
        return None
    words = page.words
    marked, theirs = words.say("note.pin_answered"), words.say("note.pin_yours")
    choices = [
        {
            "value": "",
            "label": words.say("note.just_a_note"),
            "answered": None,
            "able": True,
        }
    ]
    for pin in pinned:
        answered_by = theirs if pin.id in yours else None
        if answered_by is None and pin.id in answered:
            answered_by = marked
        label = words.say(
            "note.pin_option",
            kind=words.say(f"cards.board.kinds.{pin.kind}"),
            text=page.said.text(pin.text),
        )
        choices.append(
            {
                "value": str(pin.id),
                "label": label,
                "answered": answered_by,
                "able": pin.id not in yours,
            }
        )
    return {"legend": words.say("note.about"), "choices": choices}


def note_form(
    page: Page,
    will_find: str,
    writer: str,
    sender: Data | None = None,
    again: str | None = None,
) -> Data:
    """The form to leave the resident a note, on the note page and Letters: whom
    it is from, the pin it answers, and when `writer` may write again, if not now."""
    words, letters = page.words, Letters(page.conn)
    return {
        "heading": words.say("note.title", name=page.names.name),
        "status": f"{will_find} {words.say('note.no_links')}",
        "from": sender,
        "about": about_choice(
            page,
            Board(page.conn).pinned(),
            letters.answered_pins(),
            letters.pin_conversations(writer),
        ),
        "label": words.say("note.your_note"),
        "send": words.say("note.send"),
        "max": MAX_LETTER_CHARS,
        "again": again,
    }


def notes_again(
    context: PageContext, conn: sqlite3.Connection, friend: str
) -> datetime | None:
    """When `friend` may leave a note again, as a real moment, once they have left
    a day's worth in the last NOTES_COUNTED_FOR; None if they may now."""
    clock, most = context.clock, context.friends.notes
    now = real_clock(clock).now()
    left = Letters(conn).notes_since(friend, town_at(clock, now - NOTES_COUNTED_FOR))
    if len(left) < most:
        return None
    again = real_time(clock, left[-most]) + NOTES_COUNTED_FOR
    # One just that long ago no longer counts.
    return again if again > now else None


def friendship_said(
    words: Words, name: str, friendship: Friendship | None, friend: str | None = None
) -> str | None:
    """How well the resident knows a friend, said to them, or to the owner of
    `friend`; None before any contact, or once it has faded."""
    level = None if friendship is None else friendship.level
    if level is None:
        return None
    if friend is None:
        return words.say(f"friendship.yours.{level}", name=name)
    return words.say(f"friendship.theirs.{level}", name=name, friend=friend)


def your_friendship(page: Page) -> str | None:
    """How well the resident knows the friend logged in, if their invite stands."""
    if page.friend is None:
        return None
    friendship = Friendships(page.conn, page.context.clock).of(page.friend.id)
    return friendship_said(page.words, page.names.name, friendship)
