"""What every page's data is made with, and what more than one page shows; and
what every action a page asks for shares: its ids, and why it can be refused."""

import functools
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Concatenate

from hearth.languages import ENGLISH
from hearth.mail.board import Board, Pin
from hearth.mail.friendship import Friendship, Friendships
from hearth.mail.letters import MAX_LETTER_CHARS, Letter, Letters
from hearth.mail.people import People, Person, name_of
from hearth.making.paintings import PICTURE_SUFFIX
from hearth.making.tunes import Tune, read_tune
from hearth.making.works import FRAMES, PAINTING, Serial, Work, Works
from hearth.remembering.memory import FeedEntry, Memory
from hearth.remembering.thoughts import Thought
from hearth.resident.identity import Names
from hearth.site.context import PageContext, Viewer, read_only
from hearth.site.translated import Translated
from hearth.site.when import (
    real_month_name,
    real_when,
    real_year,
    town_clock,
    town_when,
)
from hearth.site.words import Words
from hearth.storage import load_state_value
from hearth.town.clock import (
    Clock,
    real_clock,
    real_time,
    reflection_day,
    to_local,
    town_at,
)
from hearth.town.finds import Finds, Found
from hearth.town.mending import Mending
from hearth.town.weather import Weather, still_counts, weather_from_json

# Feed lines a page shows, unless it says.
FEED_LIMIT = 40
# Latest conversations a list shows; earlier ones go by year and month.
CONVERSATIONS_SHOWN = 10
# A conversation's latest letters shown; earlier ones are folded away.
LETTERS_UNFOLDED = 4
# How long, in real time, a friend's note counts toward their day's notes.
NOTES_COUNTED_FOR = timedelta(days=1)
# An id in a form or question: digits, no leading zero, within SQLite's integers.
FORM_ID = re.compile(r"[1-9][0-9]{0,17}")
# Tunes kept read, so each tune's text is read once; a kept text never changes.
TUNES_KEPT_READ = 1024

type Data = dict[str, object]
# What a page asks hearth to do, from the fields it sent: what to say, or Refused.
type Action = Callable[[PageContext, sqlite3.Connection, Mapping[str, str]], Data]


class Refused(Exception):
    """Why hearth will not do what a page asked, with the status to answer."""

    def __init__(self, status: HTTPStatus, said: list[object]) -> None:
        super().__init__(status)
        self.status = status
        self.said = said

    def body(self) -> Data:
        """What the page is answered with."""
        return {"refused": self.said}


def refusal(words: Words, status: HTTPStatus, key: str, **values: object) -> Refused:
    """A refusal saying the wording at "errors.<key>", filled from `values`."""
    return Refused(status, [words.say(f"errors.{key}", **values)])


def form_id(text: str) -> int | None:
    """The id `text` gives, if it is one, written only one way."""
    return int(text) if FORM_ID.fullmatch(text) else None


def status_words(words: Words, status: int) -> str:
    """What a status says: from the wording, or else its English name."""
    key = f"errors.status.{int(status)}"
    return words.say(key) if key in words.entries else f"{HTTPStatus(status).phrase}."


@dataclass(frozen=True)
class Page:
    """What a page is made from: the request's context, the database read-only,
    what was written in the page's language, and the town's now."""

    context: PageContext
    conn: sqlite3.Connection
    said: Translated
    now: datetime

    @property
    def words(self) -> Words:
        return self.context.words

    @property
    def names(self) -> Names:
        return self.context.names

    @property
    def viewer(self) -> Viewer:
        return self.context.viewer

    @functools.cached_property
    def friend(self) -> Person | None:
        """The friend logged in at the front door, if their invite stands."""
        friend = self.viewer.friend
        return None if friend is None else People(self.conn).friend(friend)

    @functools.cached_property
    def known(self) -> dict[str, str]:
        """Everyone it knows, by id, by the names the page gives them."""
        return People(self.conn).known(self.names.keeper)

    def moment(self, at: datetime, time_only: bool = False) -> dict[str, str]:
        """A town moment, as town_moment shows it."""
        return town_moment(self.words, at, self.context.clock, time_only)


def page_data[**P](
    context: PageContext,
    make: Callable[Concatenate[Page, P], Data],
    *args: P.args,
    **kwargs: P.kwargs,
) -> Data:
    """The data `make` makes from the page as it is now, with when."""
    with read_only(context) as conn:
        said = Translated(conn, context.language)
        made = make(Page(context, conn, said, context.clock.now()), *args, **kwargs)
    return {"updated": updated(context), **made}


def updated(context: PageContext) -> str:
    """When this was made, in real time, for a page's foot."""
    when = real_when(context.words, real_clock(context.clock).now(), seconds=True)
    return context.words.say("layout.updated", time=when)


def forms(context: PageContext) -> Data:
    """What a page's forms are sent with (see web), whether they are signed on the
    device (the owner's, at the front door), and what one says when hearth cannot
    be reached."""
    return {
        "token": context.token,
        "signs": context.viewer.owner and context.viewer.door,
        "trouble": context.words.say("errors.try_again"),
    }


def listed(heading: str, items: list[object], nothing: str) -> Data:
    """A section that lists things, with what it says when there are none."""
    return {"heading": heading, "items": items, "nothing": nothing}


def written(said: Translated, source: str) -> dict[str, str]:
    """What the resident or the owner wrote, as far as it is translated: marked
    English while it shows as written."""
    shown = {"text": said.text(source)}
    if said.as_written(source):
        shown["lang"] = ENGLISH
    return shown


def town_moment(
    words: Words, moment: datetime, clock: Clock, time_only: bool = False
) -> dict[str, str]:
    """A town moment in full, or its time of day alone, with the real moment it
    was, for machines and the reader's tooltip."""
    real = real_time(clock, moment)
    return {
        "shown": town_clock(words, moment) if time_only else town_when(words, moment),
        "datetime": to_local(real).isoformat(),
        "title": words.say("time.real", when=real_when(words, real)),
    }


def real_moment(words: Words, moment: datetime) -> dict[str, str]:
    """A real moment, as shown and for machines."""
    return {"shown": real_when(words, moment), "datetime": to_local(moment).isoformat()}


def real_moment_of(words: Words, clock: Clock, at: datetime) -> dict[str, str]:
    """A town moment as the real moment it was: the reader lives in real time."""
    return real_moment(words, real_time(clock, at))


def thought(page: Page, chosen: Thought) -> Data:
    """A thought, as the pages show it."""
    return {
        "at": page.moment(chosen.at),
        "madeBy": made_by_words(page.words, chosen),
        "where": page.context.town_words.where(chosen.place) or None,
        "considered": written(page.said, chosen.consider),
        "chose": chose_words(page, chosen),
        "because": written(page.said, chosen.because),
    }


def feed_line(page: Page, entry: FeedEntry) -> Data:
    """A line of its feed."""
    return {
        "id": entry.id,
        "at": page.moment(entry.at),
        "kind": entry.kind,
        "kindShown": page.words.say(f"details.kinds.{entry.kind}"),
        "what": written(page.said, entry.text),
    }


def diary_today(page: Page) -> list[object]:
    """Today's diary entries, newest first, with when each was really written."""
    diary, words = page.context.diary, page.words
    if diary is None:
        return []
    return [
        {
            "at": page.moment(entry.at),
            "written": (
                None
                if entry.written is None
                else words.say("days.written", when=real_when(words, entry.written))
            ),
            "said": written(page.said, entry.text),
        }
        for entry in reversed(diary.entries_on(reflection_day(page.now)))
    ]


def written_work(page: Page, work: Work, serial: Serial | None = None) -> Data:
    """Something it wrote, as a list shows it, with which part of `serial` it is;
    its text is asked for by number when opened."""
    detail = part_of(page, work, serial)
    return _written(page, work.id, work.title, work.form, work.made_at, detail)


def written_serial(page: Page, serial: Serial, parts: Sequence[Work]) -> Data:
    """A serial whole, placed by its newest part, opening at its first."""
    detail = page.words.say("works.parts", count=len(parts))
    first, newest = parts[0], parts[-1]
    return _written(page, first.id, serial.title, serial.form, newest.made_at, detail)


def _written(
    page: Page,
    number: int,
    title: str,
    form: str,
    at: datetime,
    detail: str | None,
) -> Data:
    """Something it wrote, as a list shows it."""
    when = page.moment(at)
    return {
        "number": number,
        "title": written(page.said, title),
        "at": when,
        "status": _status_line(page, form, when, detail),
    }


def painted_work(page: Page, work: Work) -> Data:
    """Something it painted, listed by title, its picture opening large."""
    when = page.moment(work.made_at)
    return {
        "title": written(page.said, work.title),
        "at": when,
        "status": _status_line(page, work.form, when),
        "picture": picture_address(work.id),
    }


def played_work(page: Page, work: Work, earlier: Sequence[Work] = ()) -> Data:
    """Something it made up, with a button to play it and its `earlier` versions;
    its notes are asked for by number when played."""
    words = page.words
    when = page.moment(work.made_at)
    detail = _sounded(words, read_tune_once(work.body), work.reworked)
    return {
        "number": work.id,
        "title": written(page.said, work.title),
        "at": when,
        "status": _status_line(page, work.form, when, detail),
        "earlier": [played_work(page, version) for version in earlier],
        "earlierLabel": words.say("tunes.earlier", count=len(earlier))
        if earlier
        else None,
    }


def picture_address(number: int) -> str:
    """Where the picture of the painting `number` is served."""
    return f"/paintings/{number}{PICTURE_SUFFIX}"


def in_frames[T](works: Works, shown: Callable[[Work], T]) -> list[T | None]:
    """The gallery's frames, left to right, each painting as `shown` makes it."""
    hanging = works.shown(PAINTING)
    return [
        shown(hanging[frame]) if frame in hanging else None
        for frame in range(1, FRAMES + 1)
    ]


def works_words(words: Words) -> Data:
    """The words of the popup something it wrote opens in."""
    return {
        key: words.say(f"works.{key}")
        for key in ("opening", "close", "before", "after", "back")
    }


def tune_words(words: Words) -> dict[str, str]:
    """The words of the button a tune plays from: to play it, and to stop it."""
    return {"play": words.say("tunes.play"), "stop": words.say("tunes.stop")}


def _status_line(
    page: Page, form: str, when: dict[str, str], detail: str | None = None
) -> list[object]:
    """The line under the title of something it made, in parts: its form, any
    `detail`, and when."""
    form_said = {"said": written(page.said, form)}
    if detail is None:
        return page.words.parts("works.status", form=form_said, when={"time": when})
    return page.words.parts(
        "works.status_detail", form=form_said, detail=detail, when={"time": when}
    )


def _sounded(words: Words, tune: Tune, reworked: int = 0) -> str:
    """A tune's sounds and length in words, after how many times it was reworked."""
    sound = words.say(f"tunes.sounds.{tune.sound}")
    length = words.say("tunes.length", count=max(1, round(tune.seconds)))
    if tune.under and tune.under_sound not in (None, tune.sound):
        under = words.say(f"tunes.sounds.{tune.under_sound}")
        sounded = words.say("tunes.on_over", sound=sound, under=under, length=length)
    else:
        sounded = words.say("tunes.on", sound=sound, length=length)
    if not reworked:
        return sounded
    return words.say(
        "tunes.reworked_and",
        reworked=words.say("tunes.reworked", count=reworked),
        sounded=sounded,
    )


@functools.lru_cache(maxsize=TUNES_KEPT_READ)
def read_tune_once(body: str) -> Tune:
    """A tune's text, read once; the tune it gives is shared, and never changes."""
    return read_tune(body)[0]


def part_of(page: Page, work: Work, serial: Serial | None) -> str | None:
    """Which part of its serial `work` is, in words, if it is one."""
    if serial is None or work.part is None:
        return None
    title = page.said.text(serial.title)
    return page.words.say("works.part", part=work.part, serial=title)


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


def known_weather(conn: sqlite3.Connection, now: datetime) -> Weather | None:
    """The weather it last heard, if it still counts at `now` (real time)."""
    return still_counts(weather_from_json(load_state_value(conn, "weather")), now)


@dataclass(frozen=True, slots=True)
class Collected:
    """Something in its collection, and whether it went in mended."""

    found: Found
    at: datetime
    mended: bool


def collection(conn: sqlite3.Connection) -> list[Collected]:
    """What is in its collection, latest in first."""
    mended = {thing.found.id for thing in Mending(conn).mended()}
    collected = [
        Collected(found, found.decided_at or found.at, found.id in mended)
        for found in reversed(Finds(conn, ()).kept())
    ]
    # A stable sort: of those that went in at once, the latest found first.
    return sorted(collected, key=lambda thing: thing.at, reverse=True)


def found_words(
    page: Page, found: Found, mended: bool = False, table: str = "found"
) -> str:
    """Something it found, by name, with where (or, for a gift, who gave it) and
    whether it mended it, as `table`'s wording says ("a marble, found in the
    garden")."""
    name, where = find_name(page, found), page.context.town_words.where(found.place)
    words = page.words
    if found.gift is not None:
        if found.given_by is None:
            giver = words.say("found.anonymous")
        else:
            giver = name_of(found.given_by, page.known)
        key = f"{table}.gift_mended" if mended else f"{table}.gift"
        return words.say(key, name=name, giver=giver)
    if mended:
        if where:
            return words.say(f"{table}.mended_at", name=name, where=where)
        return words.say(f"{table}.mended", name=name)
    return words.say(f"{table}.at", name=name, where=where) if where else name


def find_name(page: Page, found: Found) -> str:
    """A find's name in the page's language."""
    if found.made_up or found.gift is not None:
        return page.said.text(found.name)
    return page.context.town_words.find(found.name)


def made_by_words(words: Words, chosen: Thought) -> str | None:
    """Which rule-following mind made a thought ("autopilot"), or None for a model."""
    if chosen.by_model:
        return None
    return words.say(f"thoughts.made_by.{chosen.made_by}")


def chose_words(page: Page, chosen: Thought) -> str:
    """What a thought chose to do, in a sentence: "Chose to a, b, then c."."""
    town_words, words = page.context.town_words, page.words
    # The town's moves in its words; one it named itself, as translated.
    moves = [page.said.text(town_words.move(move)) for move in chosen.moves]
    return words.say("thoughts.chose", moves=_listed(words, moves))


def _listed(words: Words, moves: Sequence[str]) -> str:
    """The moves it chose, listed in the page's language: "a, b, then c"."""
    if len(moves) <= 1:
        return "".join(moves)
    between = words.say("thoughts.separator")
    return between.join(moves[:-1]) + words.say("thoughts.then") + moves[-1]


def newest_feed(
    conn: sqlite3.Connection, limit: int = FEED_LIMIT, skip: str | None = None
) -> list[FeedEntry]:
    """The newest `limit` lines of its feed, but the newest reading `skip` (the
    Town page says what it is doing under the town)."""
    entries = Memory(conn).recent_feed(limit + 1)[::-1]
    if skip is not None:
        same = next((n for n, e in enumerate(entries) if e.text == skip), None)
        if same is not None:
            entries = entries[:same] + entries[same + 1 :]
    return entries[:limit]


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
    """The form to leave the resident a note, on the note page and Letters: who
    finds it, whom it is from (`sender`), the pin it answers, and when `writer`
    may write again (`again`), if not now."""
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
