"""The Town page's data, but for the town itself: the panels around it (the day
and weather, its needs, its newest thought and feed, and what it is doing), and
the cards its clickable things open. Before the resident has a saved state, all
the panels but the top say it is waking up.
"""

import sqlite3
from collections.abc import Sequence
from datetime import datetime
from functools import partial

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People, name_of
from hearth.making.cabinet import Cabinet, Folder, Kept
from hearth.making.works import MUSIC, PAINTING, Work, Works
from hearth.reading.books import Book, Shelf
from hearth.remembering.fixation import content_words
from hearth.remembering.lookups import Lookups
from hearth.remembering.thoughts import Thoughts
from hearth.resident.needs import Needs
from hearth.site.api.hollow import gift_form, hollow_card
from hearth.site.api.shared import (
    Data,
    collection,
    diary_today,
    feed_line,
    find_name,
    found_words,
    in_frames,
    known_weather,
    newest_feed,
    page,
    painted_work,
    pin_item,
    played_work,
    real_moment_of,
    thought,
    town_moment,
    tune_words,
    works_words,
    written,
    written_serial,
    written_work,
)
from hearth.site.context import PageContext
from hearth.site.paths import DAYS, DETAILS, LETTERS, note_page
from hearth.site.townmap import CARDS
from hearth.site.translated import Translated
from hearth.site.when import part_words, real_month
from hearth.site.words import Words
from hearth.state import load_state
from hearth.town.clock import (
    day_number,
    is_night,
    real_clock,
    real_time,
    years_here,
)
from hearth.town.mending import HalfMended, Mending, stage
from hearth.town.moves import Go
from hearth.town.weather import Weather
from hearth.town.world import WorldState
from hearth.words import shorten

# Feed lines the right panel shows.
FEED_SHOWN = 3
# Latest letters the mailbox shows, and how much of each.
LETTERS_SHOWN = 4
LETTER_WORDS = 20
LETTER_CHARS = 140
# Latest sittings at the old terminal shown.
LOOKUPS_SHOWN = 5
# Things mended lately the shelf of half-mended things shows.
MENDED_SHOWN = 5
# Newest notebook lines the bookshelf shows from each book.
NOTEBOOK_SHOWN = 10
# Where the weather comes from, credited wherever it is shown.
OPEN_METEO = "https://open-meteo.com/"
# The needs' gauges, in order: a full gauge means the need is well met. Mood has
# its own.
GAUGES = ("rest", "curiosity", "company", "expression", "quiet", "novelty")
# Browsers color a gauge red below GAUGE_LOW and green from GAUGE_HIGH up.
GAUGE_LOW = 0.3
GAUGE_HIGH = 0.7


def panels(context: PageContext) -> Data:
    """The Town page's panels, and when this was made."""
    return page(context, _panels)


def cards(context: PageContext) -> Data:
    """What the Town page's clickable things show, by card."""
    # Each of CARDS, in its order.
    return page(
        context,
        lambda context, conn, said, now: {
            "mail": _mail_card(context, conn, said),
            "board": _board_card(context, conn, said),
            "finds": _finds_card(context, conn, said),
            "diary": _diary_card(context, said, now),
            "terminal": _terminal_card(context, conn, said),
            "mending": _mending_card(context, conn, said),
            "writing": _writing_card(context, conn, said),
            "jukebox": _jukebox_card(context, conn, said),
            "books": _books_card(context, conn),
            "frame": _frame_card(context, conn, said),
            "storage": _storage_card(context, conn, said),
            "crate": _crate_card(context, conn, said),
            "hollow": hollow_card(context, conn, said),
        },
    )


# --- The panels -----------------------------------------------------------------


def _panels(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    world_state, needs = load_state(conn, context.town)
    weather = known_weather(conn, real_clock(context.clock).now())
    top, words = _top(context, now, weather), _words(context)
    if world_state is None or needs is None:
        waking = context.words.say("panels.waking", name=context.names.name)
        return {
            "words": words,
            "top": top,
            "waking": waking,
            "needs": None,
            "right": None,
            "under": None,
        }
    return {
        "words": words,
        "top": top,
        "waking": None,
        "needs": _needs(context, needs),
        "right": _right(context, conn, said, world_state),
        "under": _under(context, said, world_state, now),
    }


def _words(context: PageContext) -> Data:
    """What the town's own parts say: the drawing for whoever cannot see it, its
    buttons, and the names shown on hover (a card's title, or a place's name)."""
    words, names = context.words, context.names
    if names.town:
        canvas = words.say("town.canvas_town", name=names.name, town=names.town)
    else:
        canvas = words.say("town.canvas", name=names.name)
    return {
        "canvas": canvas,
        "inside": words.say("town.inside"),
        "outside": words.say("town.outside"),
        "showTown": words.say("town.show_town"),
        "showInside": words.say("town.show_inside"),
        "hints": {"show": words.say("town.hints_show")},
        "follow": words.say("town.follow", name=names.name),
        "names": {
            "cards": {card: words.say(f"cards.{card}.title") for card in CARDS},
            "places": {
                key: place.name[:1].upper() + place.name[1:]
                for key, place in context.town_words.places.items()
            },
        },
    }


def _top(context: PageContext, now: datetime, weather: Weather | None) -> Data:
    """The town's day and time ("Year 1, Day 3, 9:40 AM, morning"), the weather,
    and on its birthday, that it is."""
    words = context.words
    when = {"time": town_moment(words, now, context.clock)}
    daylight = not is_night(now)
    birthday = None
    if years := years_here(day_number(now)):
        name = context.names.name
        birthday = words.say("panels.birthday", count=years, name=name)
    return {
        "when": words.parts("panels.when", when=when, part=part_words(words, now)),
        "weather": weather_shown(words, weather, daylight),
        "birthday": birthday,
    }


def weather_shown(words: Words, weather: Weather | None, daylight: bool) -> Data | None:
    """The weather in a few words, while it is known, and its credit."""
    if weather is None:
        return None
    sky = "sunny" if weather.kind == "clear" and daylight else weather.kind
    parts = [
        words.say(f"weather.sky.{sky}"),
        words.say("weather.degrees", degrees=round(weather.temperature)),
    ]
    if weather.windiness is not None:
        parts.append(words.say(f"weather.wind.{weather.windiness}"))
    # Open-Meteo's data is CC BY 4.0, so it is credited wherever it is shown.
    source = {"link": {"href": OPEN_METEO, "text": "Open-Meteo"}}
    return {
        "brief": words.say("weather.separator").join(parts),
        "credit": words.parts("weather.credit", source=source),
    }


def _needs(context: PageContext, needs: Needs) -> Data:
    """Its needs and mood as gauges from 0 to 1, with where one counts low or high."""
    words = context.words
    gauges = [(words.say(f"gauges.{need}"), 1 - needs.levels[need]) for need in GAUGES]
    gauges.append((words.say("gauges.mood"), needs.mood))
    return {
        "label": words.say("panels.needs", name=context.names.name),
        "gauges": [
            {"label": label, "value": round(value, 2)} for label, value in gauges
        ],
        "low": GAUGE_LOW,
        "high": GAUGE_HIGH,
    }


def _right(
    context: PageContext,
    conn: sqlite3.Connection,
    said: Translated,
    world_state: WorldState,
) -> Data:
    """Its newest thought and feed lines, but what it is doing now (said under the
    town), each linked to Details; then where to leave a note, and the gift form."""
    words, name = context.words, context.names.name
    latest = Thoughts(conn).latest(1)
    underway = world_state.underway
    now = None if underway is None else f"started {underway.move.doing}"
    lines = newest_feed(conn, FEED_SHOWN, skip=now)
    return {
        "thinking": {
            "heading": words.say("details.thinking"),
            "thought": thought(context, said, latest[0]) if latest else None,
            "nothing": words.say("thoughts.nothing"),
            "more": {
                "href": f"{DETAILS}#thinking",
                "text": words.say("panels.all_thoughts", name=name),
            },
        },
        "lately": {
            "heading": words.say("panels.lately"),
            "lines": [feed_line(context, said, entry) for entry in lines],
            "nothing": words.say("details.nothing"),
            "more": {
                "href": f"{DETAILS}#feed",
                "text": words.say("panels.whole_feed", name=name),
            },
        },
        "note": {
            "href": note_page(context.visitor),
            "text": words.say("panels.leave_note", name=name),
        },
        "gift": gift_form(context, conn, said),
    }


def _under(
    context: PageContext, said: Translated, world_state: WorldState, now: datetime
) -> Data:
    """What it is doing, and where; while something is under way, when it began
    and ends (a time of day alone if today) and how far along it is, from 0 to 1."""
    words, name = context.words, context.names.name
    town_words = context.town_words
    place = context.town.places.get(world_state.location)
    where = town_words.where(world_state.location) or words.say("under.somewhere")
    underway = world_state.underway
    if underway is None:
        return {"doing": words.say("under.at", name=name, where=where), "along": None}
    move = underway.move
    doing = said.text(town_words.doing(move))
    # No "where" for a walk, or for what names the place ("looking around the
    # garden"), in any language.
    named = place is not None and content_words(place.name) & content_words(move.doing)
    if isinstance(move, Go) or named:
        text = words.say("under.doing", name=name, doing=doing)
    else:
        text = words.say("under.doing_at", name=name, doing=doing, where=where)
    today = day_number(now)
    start, end = (
        {
            "time": town_moment(
                words, moment, context.clock, time_only=day_number(moment) == today
            )
        }
        for moment in (underway.started_at, underway.ends_at)
    )
    span = (underway.ends_at - underway.started_at).total_seconds()
    gone = (now - underway.started_at).total_seconds()
    along = min(1.0, max(0.0, gone / span)) if span > 0 else 1.0
    return {
        "doing": text,
        "along": {
            "span": words.parts("under.span", start=start, end=end),
            "value": round(along, 2),
            "label": words.say("under.along"),
        },
    }


# --- The cards ------------------------------------------------------------------


def _mail_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """How much waits in the mailbox, the latest letters, and where to write or read
    them all."""
    words, name = context.words, context.names.name
    letters = Letters(conn)
    waiting = letters.how_many_unread()
    if waiting:
        many = words.say("cards.mail.waiting", count=waiting, name=name)
    else:
        many = words.say("cards.mail.nothing")
    known = People(conn).known(context.names.keeper)
    items = []
    # Each letter, folded to who, when and its start; only what everyone may see
    # (never a note not checked yet, or discarded).
    for letter in reversed(letters.latest(LETTERS_SHOWN)):
        friend = None if letter.person == KEEPER else name_of(letter.person, known)
        # A visitor sees the owner named, as anyone else is, not "you".
        if friend is None and context.visitor:
            friend = context.names.keeper
        if letter.direction == "to resident":
            who = (
                words.say("cards.mail.from_you")
                if friend is None
                else words.say("cards.mail.from_friend", friend=friend)
            )
        elif friend is None:
            who = words.say("cards.mail.from_resident", name=name)
        else:
            who = words.say("cards.mail.from_resident_to", name=name, friend=friend)
        # A letter crosses from the reader's world, so it is told in real time.
        sent = {"time": real_moment_of(words, context.clock, letter.at)}
        whole = written(said, letter.text)
        # Its start, shown only while the letter is folded.
        start = shorten(whole["text"], LETTER_WORDS, LETTER_CHARS)
        items.append(
            {
                "status": words.parts("cards.mail.status", who=who, when=sent),
                "start": {**whole, "text": start},
                "said": whole,
            }
        )
    # The owner leaves a note; a visitor reads the letters.
    if context.friend is not None or not context.visitor:
        # A friend leaves their notes on Letters.
        link = {
            "href": note_page(context.visitor),
            "text": words.say("cards.mail.leave_note"),
        }
    else:
        link = {"href": LETTERS, "text": words.say("cards.mail.read_letters")}
    return {
        "title": words.say("cards.mail.title"),
        "waiting": many,
        "letters": items,
        "link": link,
    }


def _board_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """What is pinned on the noticeboard; for the owner or a friend, each with a
    way to answer it, or to the conversation their answer began."""
    words, letters = context.words, Letters(conn)
    # Answered once anyone has sent a note about it, read yet or not.
    answered = letters.answered_pins()
    # Where a note is left: the owner's on the note page, a friend's on Letters.
    form = note_page(context.visitor)
    # Answering is by note, which a visitor cannot leave, but a friend can.
    writer = context.friend or (None if context.visitor else KEEPER)
    yours = {} if writer is None else letters.pin_conversations(writer)
    items = []
    for pin in Board(conn).pinned():
        answer = None
        if pin.id in yours:
            answer = {
                "href": f"{form}#conversation-{yours[pin.id]}",
                "text": words.say("cards.board.yours"),
            }
        elif writer is not None:
            answer = {
                "href": f"{form}?about={pin.id}",
                "text": words.say("cards.board.answer"),
            }
        items.append({**pin_item(words, said, pin, answered), "answer": answer})
    return {
        "title": words.say("cards.board.title"),
        "items": items,
        "nothing": words.say("cards.board.nothing"),
    }


def _finds_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """What is in its collection, latest in first, each with when."""
    words = context.words
    known = People(conn).known(context.names.keeper)
    return {
        "title": words.say("cards.finds.title"),
        "items": [
            {
                "text": found_words(context, thing.found, said, known, thing.mended),
                "at": town_moment(words, thing.at, context.clock),
            }
            for thing in collection(conn)
        ],
        "nothing": words.say("cards.finds.nothing"),
    }


def _diary_card(context: PageContext, said: Translated, now: datetime) -> Data:
    """Today's diary, with a link to its days."""
    words = context.words
    return {
        "title": words.say("cards.diary.title"),
        "items": diary_today(context, said, now),
        "nothing": words.say("cards.diary.nothing"),
        "link": {
            "href": DAYS,
            "text": words.say("cards.diary.days", name=context.names.name),
        },
    }


def _terminal_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """What it looked up lately at the old terminal, newest first, with what it
    found and the pages it read."""
    words = context.words
    items = []
    for lookup in Lookups(conn).recent(LOOKUPS_SHOWN):
        found = lookup.outcome == "found" and lookup.text is not None
        # The pages' titles, never their links; a page titled by its link is left
        # out.
        titles = [
            source.title for source in lookup.sources if source.title != source.url
        ]
        items.append(
            {
                "at": town_moment(words, lookup.at, context.clock),
                "topic": written(said, lookup.topic),
                "outcome": (
                    None if found else words.say(f"cards.terminal.{lookup.outcome}")
                ),
                "found": written(said, lookup.text) if found else None,
                "read": titles if found else [],
            }
        )
    return {
        "title": words.say("cards.terminal.title"),
        "items": items,
        "nothing": words.say("cards.terminal.nothing"),
        "readHeading": words.say("cards.terminal.read"),
    }


def _mending_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """The shelf of half-mended things, oldest first, and what it mended lately."""
    words, mending = context.words, Mending(conn)
    next_up = mending.next_up()
    mended = list(reversed(mending.mended()))[:MENDED_SHOWN]
    return {
        "title": words.say("cards.mending.title"),
        "items": [
            _half_mended(context, said, thing, thing == next_up)
            for thing in mending.shelf()
        ],
        "nothing": words.say("cards.mending.nothing"),
        "mendedHeading": words.say("cards.mending.mended"),
        "mended": [
            {
                "name": find_name(context, thing.found, said),
                "at": town_moment(
                    words, thing.mended_at or thing.shelved_at, context.clock
                ),
            }
            for thing in mended
        ],
    }


def _half_mended(
    context: PageContext, said: Translated, thing: HalfMended, next_up: bool
) -> Data:
    """Something on the shelf: what is wrong with it, how far along it is in words
    (never its number of goes), whether it is `next_up`, and its latest note."""
    words, found = context.words, thing.found
    name = find_name(context, found, said)
    along = words.say(f"cards.mending.along.{stage(thing)}")
    return {
        "said": (
            words.parts(
                "cards.mending.thing",
                name=name,
                wrong={"said": written(said, found.wrong)},
            )
            if found.wrong
            else [name]
        ),
        "along": words.say("cards.mending.next", along=along) if next_up else along,
        "note": written(said, thing.note) if thing.note else None,
    }


def _writing_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """The gallery's cabinet: the pieces not filed (`loose`), then its folders and
    the folders inside them, empty ones left out; and its archive, by month."""
    cabinet, words = Cabinet(conn), context.words
    filed: dict[int | None, list[Data]] = {}
    for kept in cabinet.in_cabinet():
        filed.setdefault(kept.folder, []).append(_kept(context, said, kept))
    folders = cabinet.folders()

    def folder(shown: Folder, inside: list[Data]) -> Data:
        return {
            "name": written(said, shown.name),
            "items": filed.get(shown.id, []),
            "folders": inside,
        }

    tops: list[Data] = []
    for top in (f for f in folders if f.inside is None):
        inside = [
            folder(f, []) for f in folders if f.inside == top.id and filed.get(f.id)
        ]
        if filed.get(top.id) or inside:
            tops.append(folder(top, inside))
    archived = cabinet.archived()
    return {
        "title": words.say("cards.writing.title"),
        "loose": {
            "name": words.say("cards.writing.loose"),
            "items": filed.get(None, []),
        },
        "folders": tops,
        "foldersLabel": words.say("cards.writing.folders"),
        "nothing": words.say("cards.writing.nothing"),
        "archive": _by_month(
            context,
            "archive",
            [(kept.parts[-1], _kept(context, said, kept)) for kept in archived],
        ),
        "archiveLink": words.say("cards.writing.archive", count=len(archived)),
        **works_words(words),
    }


def _kept(context: PageContext, said: Translated, kept: Kept) -> Data:
    """A piece on its own, or a serial whole, as the cabinet lists it."""
    if kept.serial is None:
        return written_work(context, said, kept.parts[0])
    return written_serial(context, said, kept.serial, kept.parts)


def _frame_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """The gallery's frames, left to right, each painting opening large."""
    words = context.words
    return {
        "title": words.say("cards.frame.title"),
        "frames": in_frames(Works(conn), partial(painted_work, context, said)),
        "nothing": words.say("cards.frame.nothing"),
        "close": words.say("works.close"),
    }


def _storage_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """The gallery's art storage: every painting not hanging, by month."""
    return _by_month(
        context,
        "storage",
        [
            (work, painted_work(context, said, work))
            for work in Works(conn).put_away(PAINTING)
        ],
    )


def _crate_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """The gallery's record crate: every tune not in the jukebox, by month."""
    works, words = Works(conn), context.words
    return {
        **_by_month(
            context,
            "crate",
            [
                (work, played_work(context, said, work, works.versions(work)))
                for work in works.put_away(MUSIC)
            ],
        ),
        **tune_words(words),
    }


def _by_month(
    context: PageContext, card: str, shown: Sequence[tuple[Work, Data]]
) -> Data:
    """What the gallery keeps put away, by the real month it was made in, newest
    first; this month open, the earlier ones by their links."""
    words = context.words
    this_month = real_month(words, real_clock(context.clock).now())
    months: dict[str, list[Data]] = {}
    for work, item in shown:
        month = real_month(words, real_time(context.clock, work.made_at))
        months.setdefault(month, []).append(item)
    return {
        "title": words.say(f"cards.{card}.title"),
        "months": [
            {
                "month": month,
                "link": words.say(f"cards.{card}.month", month=month, count=len(items)),
                "current": month == this_month,
                "items": items,
            }
            for month, items in months.items()
        ],
        "thisMonth": this_month,
        "nothing": words.say(f"cards.{card}.nothing"),
        "nothingThisMonth": words.say(f"cards.{card}.nothing_this_month"),
        "earlier": words.say(f"cards.{card}.earlier"),
        "close": words.say("works.close"),
        "back": words.say("works.back"),
    }


def _jukebox_card(
    context: PageContext, conn: sqlite3.Connection, said: Translated
) -> Data:
    """The gallery's jukebox, newest version first, so a reworked tune comes to the
    top. Its places are the resident's alone, to name the one it takes out."""
    works, words = Works(conn), context.words
    jukebox = sorted(
        works.shown(MUSIC).values(), key=lambda work: work.made_at, reverse=True
    )
    return {
        "title": words.say("cards.jukebox.title"),
        "items": [
            played_work(context, said, work, works.versions(work)) for work in jukebox
        ],
        "nothing": words.say("cards.jukebox.nothing"),
        **tune_words(words),
        "close": words.say("works.close"),
    }


def _books_card(context: PageContext, conn: sqlite3.Connection) -> Data:
    """The den's bookshelf: the book it is reading, those it finished, and its
    notebook by book, the latest open, each line marked with its book's language."""
    words, name = context.words, context.names.name
    reading, finished, notebook = None, [], []
    if context.books_folder is not None:
        shelf = Shelf(conn, context.books, context.books_folder)
        book = shelf.open_book()
        if book is not None:
            percent = round(100 * (shelf.how_far(book) or 0))
            reading = {
                **_named(context, book),
                "howFar": words.say("cards.books.how_far", percent=percent),
            }
        for book, standing in shelf.finished_books():
            times = standing.finished
            finished.append(
                {
                    **_named(context, book),
                    "times": (
                        words.say("cards.books.times", count=times)
                        if times > 1
                        else None
                    ),
                }
            )
        for n, copied_from in enumerate(shelf.notebook(NOTEBOOK_SHOWN)):
            lines = []
            for copied in copied_from.newest:
                line: dict[str, str] = {"text": copied.line}
                if copied.book.language != context.language:
                    line["lang"] = copied.book.language
                lines.append(
                    {
                        "said": line,
                        "when": town_moment(words, copied.at, context.clock),
                    }
                )
            notebook.append(
                {
                    "title": _named(context, copied_from.book)["title"],
                    "count": words.say("cards.books.lines", count=copied_from.count),
                    "open": n == 0,
                    "lines": lines,
                }
            )
    return {
        "title": words.say("cards.books.title"),
        "readingHeading": words.say("cards.books.reading"),
        "reading": reading,
        "nothingReading": words.say("cards.books.nothing_reading"),
        "finishedHeading": words.say("cards.books.finished"),
        "finished": finished,
        "nothingFinished": words.say("cards.books.nothing_finished"),
        "notebookHeading": words.say("cards.books.notebook", name=name),
        "notebook": notebook,
        "nothingCopied": words.say("cards.books.nothing_copied"),
        "close": words.say("cards.books.close"),
    }


def _named(context: PageContext, book: Book) -> Data:
    """A book's title and author, in the page's language if it names them."""
    named = context.book_words.get(book.key)
    title, author = (
        (book.title, book.author)
        if named is None
        else (
            named.title,
            named.author,
        )
    )
    return {"title": title, "by": context.words.say("cards.books.by", author=author)}
