"""What every page's data is made with, and what more than one page shows; and
what every action a page asks for shares: its ids, and why it can be refused."""

import functools
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from http import HTTPStatus

from hearth.languages import ENGLISH
from hearth.mail.board import Board, Pin
from hearth.mail.friendship import Friendship, Friendships
from hearth.mail.letters import MAX_LETTER_CHARS, Letter, Letters
from hearth.mail.people import People, name_of
from hearth.making.paintings import PICTURE_SUFFIX
from hearth.making.tunes import Tune, read_tune
from hearth.making.works import FRAMES, PAINTING, Serial, Work, Works
from hearth.remembering.memory import FeedEntry, Memory
from hearth.remembering.thoughts import Thought
from hearth.site.context import PageContext, read_only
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
type Making = Callable[[PageContext, sqlite3.Connection, Translated, datetime], Data]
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


def page(context: PageContext, make: Making) -> Data:
    """A page made by `make` from the database at the town's now, with when."""
    with read_only(context) as conn:
        said = Translated(conn, context.language)
        made = make(context, conn, said, context.clock.now())
    return {"updated": updated(context), **made}


def updated(context: PageContext) -> str:
    """When this was made, in real time, for a page's foot."""
    when = real_when(context.words, real_clock(context.clock).now(), seconds=True)
    return context.words.say("layout.updated", time=when)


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


def thought(context: PageContext, said: Translated, chosen: Thought) -> Data:
    """A thought, as the pages show it."""
    words = context.words
    return {
        "at": town_moment(words, chosen.at, context.clock),
        "madeBy": made_by_words(words, chosen),
        "where": context.town_words.where(chosen.place) or None,
        "considered": written(said, chosen.consider),
        "chose": chose_words(context, said, chosen),
        "because": written(said, chosen.because),
    }


def feed_line(context: PageContext, said: Translated, entry: FeedEntry) -> Data:
    """A line of its feed."""
    words = context.words
    return {
        "id": entry.id,
        "at": town_moment(words, entry.at, context.clock),
        "kind": entry.kind,
        "kindShown": words.say(f"details.kinds.{entry.kind}"),
        "what": written(said, entry.text),
    }


def diary_today(context: PageContext, said: Translated, now: datetime) -> list[object]:
    """Today's diary entries, newest first, with when each was really written."""
    if context.diary is None:
        return []
    words = context.words
    return [
        {
            "at": town_moment(words, entry.at, context.clock),
            "written": (
                None
                if entry.written is None
                else words.say("days.written", when=real_when(words, entry.written))
            ),
            "said": written(said, entry.text),
        }
        for entry in reversed(context.diary.entries_on(reflection_day(now)))
    ]


def written_work(
    context: PageContext, said: Translated, work: Work, serial: Serial | None = None
) -> Data:
    """Something it wrote, as Its days and the cabinet list it, with which part of
    `serial` it is; its text is asked for by number when opened."""
    detail = part_of(context.words, said, work, serial)
    return _written(context, said, work.id, work.title, work.form, work.made_at, detail)


def written_serial(
    context: PageContext, said: Translated, serial: Serial, parts: Sequence[Work]
) -> Data:
    """A serial whole, as the cabinet lists it: placed by its newest part, opening
    at its first."""
    detail = context.words.say("works.parts", count=len(parts))
    first, newest = parts[0], parts[-1]
    return _written(
        context, said, first.id, serial.title, serial.form, newest.made_at, detail
    )


def _written(
    context: PageContext,
    said: Translated,
    number: int,
    title: str,
    form: str,
    at: datetime,
    detail: str | None,
) -> Data:
    """Something it wrote, as a list shows it."""
    when = town_moment(context.words, at, context.clock)
    return {
        "number": number,
        "title": written(said, title),
        "at": when,
        "status": _status_line(context.words, said, form, when, detail),
    }


def painted_work(context: PageContext, said: Translated, work: Work) -> Data:
    """Something it painted, listed by title, its picture opening large."""
    when = town_moment(context.words, work.made_at, context.clock)
    return {
        "title": written(said, work.title),
        "at": when,
        "status": _status_line(context.words, said, work.form, when),
        "picture": picture_address(work.id),
    }


def played_work(
    context: PageContext,
    said: Translated,
    work: Work,
    earlier: Sequence[Work] = (),
) -> Data:
    """Something it made up, listed by title with a button to play it, and its
    `earlier` versions; its notes are asked for by its number when played."""
    words = context.words
    when = town_moment(words, work.made_at, context.clock)
    detail = _sounded(words, read_tune_once(work.body), work.reworked)
    return {
        "number": work.id,
        "title": written(said, work.title),
        "at": when,
        "status": _status_line(words, said, work.form, when, detail),
        "earlier": [played_work(context, said, version) for version in earlier],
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
    words: Words,
    said: Translated,
    form: str,
    when: dict[str, str],
    detail: str | None = None,
) -> list[object]:
    """The line under the title of something it made, in parts: its form, any
    `detail`, and when."""
    form_said = {"said": written(said, form)}
    if detail is None:
        return words.parts("works.status", form=form_said, when={"time": when})
    return words.parts(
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


def part_of(
    words: Words, said: Translated, work: Work, serial: Serial | None
) -> str | None:
    """Which part of its serial `work` is, in words, if it is one."""
    if serial is None or work.part is None:
        return None
    return words.say("works.part", part=work.part, serial=said.text(serial.title))


def conversation_list(
    context: PageContext,
    conn: sqlite3.Connection,
    said: Translated,
    heading: str,
    nothing: str,
    *,
    month: str = "",
    person: str | None = None,
    besides: str | None = None,
    own: str | None = None,
    you: str | None = None,
    write: Mapping[str, Data] | None = None,
) -> Data:
    """A list of conversations, as the note page and Letters show them: the
    latest, and earlier ones by year and month, with the one `month` names open."""
    letters = Letters(conn)
    latest = letters.conversations(CONVERSATIONS_SHOWN, person, besides, own)
    earlier = letters.earlier_conversations(CONVERSATIONS_SHOWN, person, besides, own)

    def items(conversations: Sequence[Sequence[Letter]]) -> list[Data]:
        return conversation_items(context, conn, said, conversations, you, write)

    def opened(chosen: list[int]) -> list[Data]:
        return items(letters.these_conversations(chosen, own))

    return {
        **listed(heading, items(latest), nothing),
        "earlier": _earlier(context, earlier, month, opened),
    }


def _earlier(
    context: PageContext,
    earlier: Sequence[tuple[int, datetime]],
    month: str,
    opened: Callable[[list[int]], list[Data]],
) -> Data | None:
    """The conversations before a list's latest, by the real year and month of
    their latest letter, newest first; the newest year and `month`'s are open, and
    `opened` makes that month's conversations. None if there are none."""
    if not earlier:
        return None
    words = context.words
    # Each month's conversations, and a moment to name it by, newest first.
    months: dict[str, list[int]] = {}
    named_by: dict[str, datetime] = {}
    for conversation, latest in earlier:
        moment = real_time(context.clock, latest)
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


def conversation_items(
    context: PageContext,
    conn: sqlite3.Connection,
    said: Translated,
    conversations: Sequence[Sequence[Letter]],
    you: str | None = None,
    write: Mapping[str, Data] | None = None,
) -> list[Data]:
    """Conversations, as the note page and Letters show them; the one with `you`
    is the reader's own, and `write` gives each person their form to write back."""
    known = People(conn).known(context.names.keeper)
    board, write = Board(conn), write or {}
    return [
        _conversation(context, said, letters, board, known, you, write)
        for letters in conversations
    ]


def _conversation(
    context: PageContext,
    said: Translated,
    letters: Sequence[Letter],
    board: Board,
    known: Mapping[str, str],
    you: str | None,
    write: Mapping[str, Data],
) -> Data:
    """A conversation, as conversation_items says, from its letters, oldest first."""
    words, name = context.words, context.names.name
    person = letters[0].person
    yours = person == you
    if yours:
        heading = words.say("conversations.with_you", name=name)
    else:
        friend = name_of(person, known)
        heading = words.say("conversations.with", name=name, friend=friend)
    began = next(
        (letter.about_wish for letter in letters if letter.about_wish is not None),
        None,
    )
    pin = None if began is None else board.get(began)
    earlier, latest = letters[:-LETTERS_UNFOLDED], letters[-LETTERS_UNFOLDED:]

    def lines(shown: Sequence[Letter]) -> list[Data]:
        return [_letter_line(context, said, letter, yours, known) for letter in shown]

    return {
        # Its first letter's id, which the noticeboard links to ("#conversation-3").
        "id": letters[0].conversation,
        "heading": heading,
        "answering": (
            None
            if pin is None
            else words.say("note.answering", pin=said.text(pin.text))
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
        "stands": _stands(context, latest[-1]),
        "write": write.get(person),
    }


def _letter_line(
    context: PageContext,
    said: Translated,
    letter: Letter,
    yours: bool,
    known: Mapping[str, str],
) -> Data:
    """A letter in a conversation: who wrote it, by name or as the reader, when,
    in real time, and what it says; a note waiting or discarded says so, as only
    its writer sees those."""
    words = context.words
    reply = letter.direction == "from resident"
    if reply:
        who = context.names.name
    elif yours:
        who = words.say("conversations.you")
    else:
        who = name_of(letter.person, known)
    waiting = letter.screening == "waiting"
    discarded = letter.screening == "discarded"
    return {
        "id": letter.id,
        "who": who,
        "at": real_moment_of(words, context.clock, letter.at),
        "reply": reply,
        "status": words.say("note.waiting") if waiting else None,
        "waiting": waiting,
        "discarded": discarded,
        "said": (
            {"text": words.say("note.discarded")}
            if discarded
            else written(said, letter.text)
        ),
    }


def _stands(context: PageContext, latest: Letter) -> str | None:
    """Where a conversation stands, if its latest letter is a note that passed:
    in the mailbox, read, or let rest. None otherwise, as the letter says itself."""
    words, name = context.words, context.names.name
    if latest.direction == "from resident" or latest.screening != "passed":
        return None
    if latest.answered_at is not None:
        # Answered with no reply: let rest; a reply taken down says nothing.
        if latest.answered_by is None:
            return words.say("conversations.resting", name=name)
        return None
    if latest.read_at is not None:
        when = real_when(words, real_time(context.clock, latest.read_at))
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
    context: PageContext,
    found: Found,
    said: Translated,
    known: Mapping[str, str],
    mended: bool = False,
    table: str = "found",
) -> str:
    """Something it found, by name, with where (or, for a gift, who gave it) and
    whether it mended it, as `table`'s wording says ("a marble, found in the
    garden")."""
    name, where = find_name(context, found, said), context.town_words.where(found.place)
    words = context.words
    if found.gift is not None:
        if found.given_by is None:
            giver = words.say("found.anonymous")
        else:
            giver = name_of(found.given_by, known)
        key = f"{table}.gift_mended" if mended else f"{table}.gift"
        return words.say(key, name=name, giver=giver)
    if mended:
        if where:
            return words.say(f"{table}.mended_at", name=name, where=where)
        return words.say(f"{table}.mended", name=name)
    return words.say(f"{table}.at", name=name, where=where) if where else name


def find_name(context: PageContext, found: Found, said: Translated) -> str:
    """A find's name in the page's language."""
    if found.made_up or found.gift is not None:
        return said.text(found.name)
    return context.town_words.find(found.name)


def made_by_words(words: Words, chosen: Thought) -> str | None:
    """Which rule-following mind made a thought ("autopilot"), or None for a model."""
    if chosen.by_model:
        return None
    return words.say(f"thoughts.made_by.{chosen.made_by}")


def chose_words(context: PageContext, said: Translated, chosen: Thought) -> str:
    """What a thought chose to do, in a sentence: "Chose to a, b, then c."."""
    # The town's moves in its words; one it named itself, as translated.
    moves = [said.text(context.town_words.move(move)) for move in chosen.moves]
    return context.words.say("thoughts.chose", moves=_listed(context.words, moves))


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


def pin_item(words: Words, said: Translated, pin: Pin, answered: set[int]) -> Data:
    """A pin on the noticeboard, and whether a note has answered it."""
    return {
        "kind": pin.kind,
        "kindShown": words.say(f"cards.board.kinds.{pin.kind}"),
        "said": written(said, pin.text),
        "answered": words.say("cards.board.answered") if pin.id in answered else None,
    }


def about_choice(
    words: Words,
    said: Translated,
    pinned: list[Pin],
    answered: set[int],
    yours: Mapping[int, int],
) -> Data | None:
    """Which pin a note answers, if any are pinned. One the writer answered
    (`yours`) cannot be chosen: they go on in the conversation it began."""
    if not pinned:
        return None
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
            text=said.text(pin.text),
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
    context: PageContext,
    conn: sqlite3.Connection,
    said: Translated,
    will_find: str,
    writer: str,
    sender: Data | None = None,
    again: str | None = None,
) -> Data:
    """The form to leave the resident a note, on the note page and Letters: who
    finds it, whom it is from (`sender`), the pin it answers, and when `writer`
    may write again (`again`), if not now."""
    words, letters = context.words, Letters(conn)
    return {
        "heading": words.say("note.title", name=context.names.name),
        "status": f"{will_find} {words.say('note.no_links')}",
        "from": sender,
        "about": about_choice(
            words,
            said,
            Board(conn).pinned(),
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


def your_friendship(context: PageContext, conn: sqlite3.Connection) -> str | None:
    """How well the resident knows the friend logged in, if their invite stands."""
    friend = context.friend
    if friend is None or People(conn).friend(friend) is None:
        return None
    friendship = Friendships(conn, context.clock).of(friend)
    return friendship_said(context.words, context.names.name, friendship)
