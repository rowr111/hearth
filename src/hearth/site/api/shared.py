"""What every page's data is made with: the page itself, read from the database
with when it was made; a section that lists things; what was written, marked
English while it has no translation; a town moment with the real moment it was,
and a real moment; the label of the day a moment fell on; and what more than one
page shows: a thought (Details, Its days, the Town page), a line of the feed
(Details, the Town page), today's diary (Its days, the Town page's diary card),
something it wrote of its own, with the words of the popup it opens in (Its days,
the gallery's cabinet on the Town page), something it painted or made up at the
keyboard (Its days, and the gallery on the Town page for a painting) and the
conversations of letters, the ones before the latest by year and month (the note
page, Letters),
with what they are made of: the weather it last
heard, a find's name and where it was found, what is in its collection, what went
in latest first (the Town page's den shelf, Its days), a thought's choice in words, the
feed's newest lines, and each letter of a conversation. And what the
forms to leave a note share (the note page, and Letters for a friend): the choice
of what on the noticeboard a note answers, and when a friend who has left a day's
notes, counted over the last day, may write again. And how well the resident knows
a friend, in words (Letters and the willow's card for the friend, the Friends page
for the owner).

And what every action a page asks for shares (see web): what it is given, the ids
it is given read one way, and why it can be refused."""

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
from hearth.making.tunes import Tune, read_tune, timed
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

# How many of the newest lines of its feed a page shows, unless it says.
FEED_LIMIT = 40
# How many of the latest conversations each list of them on the note page and
# Letters shows; the ones before them go by year and month (see conversation_list).
CONVERSATIONS_SHOWN = 10
# How many of a conversation's latest letters show; the earlier ones are folded
# away.
LETTERS_UNFOLDED = 4
# How long a friend's notes count toward the notes they may leave in a day (see
# config's FriendLimits), in real time.
NOTES_COUNTED_FOR = timedelta(days=1)
# What an id looks like in a form or a page's question (see form_id): ASCII digits,
# with no leading zero, and few enough to be one of SQLite's integers.
FORM_ID = re.compile(r"[1-9][0-9]{0,17}")

type Data = dict[str, object]
type Making = Callable[[PageContext, sqlite3.Connection, Translated, datetime], Data]
# Something a page asks hearth to do, with the fields it sent, writing through the
# connection it is given: it answers with what to say, or raises Refused.
type Action = Callable[[PageContext, sqlite3.Connection, Mapping[str, str]], Data]


class Refused(Exception):
    """Why hearth will not do what a page asked: the status to answer with, and the
    reason, in the reader's language, as a sentence in parts (see Words.parts)."""

    def __init__(self, status: HTTPStatus, said: list[object]) -> None:
        super().__init__(status)
        self.status = status
        self.said = said

    def body(self) -> Data:
        """What the page is answered with: why, as the app reads it."""
        return {"refused": self.said}


def refusal(words: Words, status: HTTPStatus, key: str, **values: object) -> Refused:
    """A refusal saying the wording at "errors.<key>", filled from `values`."""
    return Refused(status, [words.say(f"errors.{key}", **values)])


def form_id(text: str) -> int | None:
    """The id a form or a page's question gave as `text`, if it is one (see
    FORM_ID): one way of writing each, so no two texts are the same id."""
    return int(text) if FORM_ID.fullmatch(text) else None


def status_words(words: Words, status: int) -> str:
    """What a status says, when there is nothing more to say: from the wording, if
    it has a line for it, or else its English name ("Not Found.")."""
    key = f"errors.status.{int(status)}"
    return words.say(key) if key in words.entries else f"{HTTPStatus(status).phrase}."


def page(context: PageContext, make: Making) -> Data:
    """A page made by `make` from the database, read-only, at the town's now, with
    when it was made."""
    with read_only(context.database) as conn:
        said = Translated(conn, context.language)
        made = make(context, conn, said, context.clock.now())
    return {"updated": updated(context), **made}


def updated(context: PageContext) -> str:
    """When this was made, in real time, not the town's, for a page's foot."""
    when = real_when(context.words, real_clock(context.clock).now(), seconds=True)
    return context.words.say("layout.updated", time=when)


def listed(heading: str, items: list[object], nothing: str) -> Data:
    """A section that lists things, under its heading, with what it says when there
    is nothing to list."""
    return {"heading": heading, "items": items, "nothing": nothing}


def written(said: Translated, source: str) -> dict[str, str]:
    """What the resident or the owner wrote, in the page's language as far as the
    translations go (`said`): marked English while it shows as it was written."""
    shown = {"text": said.text(source)}
    if said.as_written(source):
        shown["lang"] = ENGLISH
    return shown


def town_moment(
    words: Words, moment: datetime, clock: Clock, time_only: bool = False
) -> dict[str, str]:
    """A town moment in full (see town_when), or only its time of day if
    `time_only`, with the real moment it was, by the town's `clock`: for machines,
    and for the reader in its tooltip."""
    real = real_time(clock, moment)
    return {
        "shown": town_clock(words, moment) if time_only else town_when(words, moment),
        "datetime": to_local(real).isoformat(),
        "title": words.say("time.real", when=real_when(words, real)),
    }


def real_moment(words: Words, moment: datetime) -> dict[str, str]:
    """A real moment in full (see real_when), with the moment for machines: what
    crosses from the reader's world, as a letter does."""
    return {"shown": real_when(words, moment), "datetime": to_local(moment).isoformat()}


def real_moment_of(words: Words, clock: Clock, at: datetime) -> dict[str, str]:
    """A town moment as the real moment it was, by the town's `clock` (see
    real_moment): the reader lives in real time."""
    return real_moment(words, real_time(clock, at))


def thought(context: PageContext, said: Translated, chosen: Thought) -> Data:
    """A thought: when and where, what it considered, what it chose and why, and
    which of the minds that follow rules made it, if one did (see made_by_words and
    chose_words)."""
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
    """A line of its feed: its town time and kind, and what happened (see
    newest_feed)."""
    words = context.words
    return {
        "id": entry.id,
        "at": town_moment(words, entry.at, context.clock),
        "kind": entry.kind,
        "kindShown": words.say(f"details.kinds.{entry.kind}"),
        "what": written(said, entry.text),
    }


def diary_today(context: PageContext, said: Translated, now: datetime) -> list[object]:
    """Today's diary entries, newest first, each with its town time, and when it was
    really written, if the diary knows."""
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
    context: PageContext,
    said: Translated,
    serial: Serial | None,
    parts: Sequence[Work],
    shown: Work | None = None,
) -> Data:
    """Something it wrote of its own, as Its days and the gallery's cabinet list it,
    by title, each opening whole in a popup: a piece; a part of a serial (`shown`,
    one of its `parts`), by its own title, with which part it is; or, with nothing
    `shown`, the whole serial, by its title, with how many parts it has, opening at
    its first. Each with when it was written (for a whole serial, its newest part);
    a line under its title (`status`), worded in the page's language, with its form,
    which part it is or how many parts, and that time; and, to read it whole, its
    parts (every part of its serial, or the piece alone) and which of them it opens
    at."""
    words = context.words
    if serial is None or shown is not None:
        work = shown if shown is not None else parts[0]
        title, form, at = work.title, work.form, work.made_at
        detail = _part_of(words, said, work, serial)
        opens = [part.id for part in parts].index(work.id)
    else:
        title, form, at = serial.title, serial.form, parts[-1].made_at
        detail = words.say("works.parts", count=len(parts))
        opens = 0
    when = town_moment(words, at, context.clock)
    return {
        "title": written(said, title),
        "at": when,
        "status": _status_line(words, said, form, when, detail),
        "parts": [_work_part(words, said, part, serial) for part in parts],
        "shown": opens,
    }


def painted_work(context: PageContext, said: Translated, work: Work) -> Data:
    """Something it painted, listed by title, opening large in a popup: with when
    it was painted, the line under its title (`status`, its form and that time,
    worded in the page's language, as written_work's), and the address of its
    picture (see web's PAINTING), made from its number alone."""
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
    """Something it made up at the keyboard, listed by title with a button to play
    it: with when it was made up, the line under its title (`status`, its form, how
    many times it has been reworked, if it has, its sounds and how long it lasts,
    and that time, worded in the page's language, as written_work's), and what the
    player needs: the melody's sound and the under part's, how long it lasts, in
    seconds, and each note and chord timed (see making.tunes' timed). With its
    `earlier` versions (see making.works' versions), each as this makes it, to play
    in turn, and the words that say how many there are. Its `number` is the
    version's, so the Town page can find the tune put on from the gallery's bench
    (see town_state's jukebox)."""
    words = context.words
    tune, _ = read_tune(work.body)
    when = town_moment(words, work.made_at, context.clock)
    detail = _sounded(words, tune, work.reworked)
    return {
        "number": work.id,
        "title": written(said, work.title),
        "at": when,
        "status": _status_line(words, said, work.form, when, detail),
        "sound": tune.sound,
        "underSound": tune.under_sound or tune.sound,
        "seconds": round(tune.seconds, 3),
        "notes": [
            {
                "at": round(note.at, 3),
                "seconds": round(note.seconds, 3),
                "pitches": list(note.pitches),
                "under": note.under,
            }
            for note in timed(tune)
        ],
        "earlier": [played_work(context, said, version) for version in earlier],
        "earlierLabel": words.say("tunes.earlier", count=len(earlier))
        if earlier
        else None,
    }


def picture_address(number: int) -> str:
    """Where the picture of the painting `number` is served (see web's PAINTING)."""
    return f"/paintings/{number}{PICTURE_SUFFIX}"


def in_frames[T](works: Works, shown: Callable[[Work], T]) -> list[T | None]:
    """The gallery's frames, left to right: the painting hanging in each, as
    `shown` makes it, or None for an empty one."""
    hanging = works.shown(PAINTING)
    return [
        shown(hanging[frame]) if frame in hanging else None
        for frame in range(1, FRAMES + 1)
    ]


def works_words(words: Words) -> Data:
    """The words of the popup something it wrote opens in: the button that closes
    it, those that go to the part before and after, and the one back to the list it
    was chosen from, where there is one (the gallery's cabinet)."""
    return {
        key: words.say(f"works.{key}") for key in ("close", "before", "after", "back")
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
    """The line under the title of something it made, in parts (see Words.parts):
    its form, as it wrote it; any `detail` (which part of a serial it is, how many
    parts, or a tune's sounds and length); and when it was made (`when`, a town
    moment)."""
    form_said = {"said": written(said, form)}
    if detail is None:
        return words.parts("works.status", form=form_said, when={"time": when})
    return words.parts(
        "works.status_detail", form=form_said, detail=detail, when={"time": when}
    )


def _sounded(words: Words, tune: Tune, reworked: int = 0) -> str:
    """A tune's sounds and how long it lasts, in words: on the one, or over the
    other, where its under part has a sound of its own; after how many times it
    has been reworked, if it has."""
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


def _work_part(
    words: Words, said: Translated, work: Work, serial: Serial | None
) -> Data:
    """Something it wrote, whole: its title, which part of its serial it is, if it
    is one, and its text."""
    return {
        "title": written(said, work.title),
        "part": _part_of(words, said, work, serial),
        "said": written(said, work.body),
    }


def _part_of(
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
    """A list of conversations, as the note page and Letters show them: under
    `heading`, the latest (CONVERSATIONS_SHOWN) of those Letters.conversations gives
    with `person`, `besides` and `own`, or `nothing` if there are none (see listed);
    and the ones before them, by year and month (see _earlier), with the
    conversations of the month `month` names open. Each as conversation_items
    shows them, with `you` and `write`."""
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
    """The conversations before a list's latest (`earlier`, each by its first
    letter's id with when its latest letter was written: see
    Letters.earlier_conversations), by the real year and month its latest letter
    was written in, newest first: each year with how many it has, open if it is
    the newest or has the open month in it; and each month in it by name, with how
    many it has, by how the page's address names it ("2026-11"), and, if `month`
    names it, its conversations (`opened` makes them from their ids). None if there
    are none."""
    if not earlier:
        return None
    words = context.words
    # Each month's conversations, and a real moment in it, to name it by; newest
    # first, as `earlier` is.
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
    """Conversations (see Letters.conversations), as the note page and Letters
    show them: who each is between, the one with the person `you` names, if
    anyone, being the reader's own; what it began by answering on the noticeboard,
    if anything; its latest letters (see LETTERS_UNFOLDED), with the earlier ones
    folded away; where it stands (see _stands); and the form to write back in it,
    for the person whose it is, if `write` gives them one (by internal key: see
    write_back)."""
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
        # Its first letter's, which the noticeboard's link to it goes to, for the
        # person who began it by answering a pin ("#conversation-3").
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
    """A letter in a conversation: who wrote it, by name alone ("Juniper",
    "Mossy"), or the reader themselves if the conversation is `yours`; at the real
    time it was written, not the town's (the reader lives in real time); a reply of
    the resident's, or a note to it; whether it is a note waiting to be checked,
    saying so, or one discarded, as the person who wrote it alone sees them (see
    Letters.conversations); and what it says, in the page's language as far as the
    translations go, or for one discarded, whose text is gone, that it was not
    passed on."""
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
    """Where a conversation stands, by its latest letter, if that is a note to the
    resident that passed its check: in the mailbox, read (when, in real time), or
    let rest. None once the resident has written back, as its reply shows, or while
    the note is not checked yet, or if it was not passed on, as the note says so
    itself."""
    words, name = context.words, context.names.name
    if latest.direction == "from resident" or latest.screening != "passed":
        return None
    if latest.answered_at is not None:
        # Answered with no reply: let rest. One whose reply was taken down says
        # nothing.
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
    """The form to write back in a conversation: whom it is from, on this machine
    alone, where the owner can try a friend's (`sender`, their id; None for the one
    writing), and, once its writer cannot write again for now, when they can
    (`again`), to show in place of it."""
    return {
        "from": sender,
        "label": words.say("conversations.write_back"),
        "send": words.say("note.send"),
        "max": MAX_LETTER_CHARS,
        "again": again,
    }


def known_weather(conn: sqlite3.Connection, now: datetime) -> Weather | None:
    """The weather the resident last heard, if it still counts at `now` (real
    time): what it is told on the Details page, and what the Town page shows and
    draws."""
    return still_counts(weather_from_json(load_state_value(conn, "weather")), now)


@dataclass(frozen=True, slots=True)
class Collected:
    """Something in its collection (see collection): the find, when it went in, and
    whether it went in mended, from the shelf of half-mended things."""

    found: Found
    at: datetime
    mended: bool


def collection(conn: sqlite3.Connection) -> list[Collected]:
    """What is in its collection, what went in latest first: a find when it was
    kept, and something broken when it was mended."""
    mended = {thing.found.id for thing in Mending(conn).mended()}
    collected = [
        Collected(found, found.decided_at or found.at, found.id in mended)
        for found in reversed(Finds(conn, ()).kept())
    ]
    # Sorting keeps the order of equals, so of those that went in at once, the one
    # found latest first.
    return sorted(collected, key=lambda thing: thing.at, reverse=True)


def found_words(
    context: PageContext,
    found: Found,
    said: Translated,
    known: Mapping[str, str],
    mended: bool = False,
    table: str = "found",
) -> str:
    """Something it found, by its name, and where it found it, if that place is
    still in the town ("a marble, found in the garden"), in the town's words in
    the page's language (see find_name); and that it mended it, if it did ("an
    umbrella, found in the workshop and mended"). A gift says who gave it in place
    of where, from everyone it knows (`known`, see People.known), or that they did
    not say ("a brass bell, a gift from Mossy"). The pages' wording says it as its
    `table` does: "found", or the Days page's shorter "days"."""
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
    """A find's name in the page's language: a listed one's in the town's words,
    and one the model made up, or a gift, as the translations have it."""
    if found.made_up or found.gift is not None:
        return said.text(found.name)
    return context.town_words.find(found.name)


def made_by_words(words: Words, chosen: Thought) -> str | None:
    """Which of the minds that follow rules made a thought, as its label says
    ("autopilot"), or None for one a model made."""
    if chosen.by_model:
        return None
    return words.say(f"thoughts.made_by.{chosen.made_by}")


def chose_words(context: PageContext, said: Translated, chosen: Thought) -> str:
    """What a thought chose to do, in a sentence: "Chose to a, b, then c."."""
    # The town's own moves in its words; one it named itself (practicing a craft)
    # as the translations have it.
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
    """The newest `limit` lines of its feed, newest first, each with its id, town
    time, kind and text; but for the newest line that reads `skip`, if there is one
    among them (the Town page leaves out what it is doing now, said under the
    town)."""
    entries = Memory(conn).recent_feed(limit + 1)[::-1]
    if skip is not None:
        same = next((n for n, e in enumerate(entries) if e.text == skip), None)
        if same is not None:
            entries = entries[:same] + entries[same + 1 :]
    return entries[:limit]


def pin_item(words: Words, said: Translated, pin: Pin, answered: set[int]) -> Data:
    """A pin on the noticeboard as the pages show it: its kind, what it says, and
    that it was answered, once someone has sent a note about it (`answered`, the ids
    of those, read yet or not: see Letters.answered_pins)."""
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
    """A choice of which pin on the noticeboard a note answers, if anything is
    pinned, or else just a note (the first choice), one already answered saying so
    (`answered`, the ids of those a note has been sent about, read yet or not). One
    the writer answered themselves (`yours`, by the pin's id: see
    Letters.pin_conversations) says so, and cannot be chosen: they carry on in the
    conversation their answer began."""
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
    """The form to leave the resident a note, as the note page and the Letters
    page show it: what it says the note does (`will_find`, who finds it, before the
    words on links), whom it is from (`sender`, a choice, or None for only the one
    writing), which pin on the noticeboard it answers, if any (see about_choice:
    the pins `writer`, the one writing, by internal key, answered already cannot be
    chosen), and, once the writer cannot write again for now, when they can
    (`again`), to show in place of it."""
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
    """When the friend whose id is `friend` may leave a note again, as a real moment,
    if they have left as many as a friend may in a day (the context's) in the last
    NOTES_COUNTED_FOR, real time (letters keep the town's time, so it is counted
    back to in the town's time): once the oldest of those that count is that long
    ago. None if they may now. The same wherever they are, as friends may live in
    other time zones than the owner's."""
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
    """How well the resident (`name`) knows a friend (see friendship), in words: to
    the friend themselves, or to the owner, of the friend whose name is `friend`.
    None before any contact, or once all of it faded."""
    level = None if friendship is None else friendship.level
    if level is None:
        return None
    if friend is None:
        return words.say(f"friendship.yours.{level}", name=name)
    return words.say(f"friendship.theirs.{level}", name=name, friend=friend)


def your_friendship(context: PageContext, conn: sqlite3.Connection) -> str | None:
    """For a friend logged in at the front door (see PageContext.friend) whose
    invite stands, how well the resident knows them, as they are told it (see
    friendship_said); None for anyone else."""
    friend = context.friend
    if friend is None or People(conn).friend(friend) is None:
        return None
    friendship = Friendships(conn, context.clock).of(friend)
    return friendship_said(context.words, context.names.name, friendship)
