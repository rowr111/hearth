"""The Town page's data, but for the town itself: the panels around it, and the
cards its clickable things open."""

from collections.abc import Sequence
from functools import partial

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, name_of
from hearth.making.cabinet import Cabinet, Folder, Kept
from hearth.making.works import FRAMES, MUSIC, PAINTING, Work, Works
from hearth.reading.books import Book, Shelf
from hearth.remembering.fixation import content_words
from hearth.remembering.lookups import Lookups
from hearth.remembering.thoughts import Thoughts
from hearth.resident.needs import Needs
from hearth.site.api.hollow import gift_form, hollow_card
from hearth.site.api.shared.feed import diary_today, feed_line, newest_feed, thought
from hearth.site.api.shared.finds import collection, find_name, found_words
from hearth.site.api.shared.mail import pin_item
from hearth.site.api.shared.page import Data, Page, page_data, real_moment_of, written
from hearth.site.api.shared.works import (
    in_frames,
    painted_work,
    played_work,
    tune_words,
    works_words,
    written_serial,
    written_work,
)
from hearth.site.context import PageContext
from hearth.site.paths import DAYS, DETAILS, LETTERS, note_page
from hearth.site.townmap import CARDS
from hearth.site.when import part_words, real_month
from hearth.site.words import Words
from hearth.state import known_weather, load_state
from hearth.town.clock import (
    day_number,
    is_night,
    years_here,
)
from hearth.town.mending import HalfMended, Mending, next_up_on, stage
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
# Open-Meteo's data is CC BY 4.0, so it is credited wherever it is shown.
OPEN_METEO = "https://open-meteo.com/"
# The needs' gauges, in order; full means well met. Mood has its own.
GAUGES = ("rest", "curiosity", "company", "expression", "quiet", "novelty")
# Browsers color a gauge red below GAUGE_LOW and green from GAUGE_HIGH up.
GAUGE_LOW = 0.3
GAUGE_HIGH = 0.7


def panels(context: PageContext) -> Data:
    """The Town page's panels, and when this was made."""
    return page_data(context, _panels)


def cards(context: PageContext) -> Data:
    """What the Town page's clickable things show, by card."""
    return page_data(context, _cards)


def _cards(page: Page) -> Data:
    # Each of CARDS, in its order.
    return {
        "mail": _mail_card(page),
        "board": _board_card(page),
        "finds": _finds_card(page),
        "diary": _diary_card(page),
        "terminal": _terminal_card(page),
        "mending": _mending_card(page),
        "writing": _writing_card(page),
        "jukebox": _jukebox_card(page),
        "books": _books_card(page),
        "frame": _frame_card(page),
        "storage": _storage_card(page),
        "crate": _crate_card(page),
        "hollow": hollow_card(page),
    }


# --- The panels -----------------------------------------------------------------


def _panels(page: Page) -> Data:
    context, conn = page.context, page.conn
    world_state, needs = load_state(conn, context.town)
    weather = known_weather(conn, context.clock.real.now())
    top, words = _top(page, weather), _words(context)
    if world_state is None or needs is None:
        waking = page.words.say("panels.waking", name=page.names.name)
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
        "right": _right(page, world_state),
        "under": _under(page, world_state),
    }


def _words(context: PageContext) -> Data:
    """What the town's own parts say: its heading and the drawing for whoever cannot
    see it, its buttons, and the names of its things (a card's title, a place's
    name, or a gallery frame's number)."""
    words, names = context.words, context.names
    if names.town:
        heading = names.town
        canvas = words.say("town.canvas_town", name=names.name, town=names.town)
    else:
        heading = words.say("town.heading", name=names.name)
        canvas = words.say("town.canvas", name=names.name)
    return {
        "heading": heading,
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
            "frames": [
                words.say("town.frame", number=number)
                for number in range(1, FRAMES + 1)
            ],
        },
    }


def _top(page: Page, weather: Weather | None) -> Data:
    """The town's day and time ("Year 1, Day 3, 9:40 AM, morning"), the weather,
    and on its birthday, that it is."""
    words, now = page.words, page.now
    when = {"time": page.moment(now)}
    daylight = not is_night(now)
    birthday = None
    if years := years_here(day_number(now)):
        name = page.names.name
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
    sky = "sunny" if weather.sunny(daylight) else weather.kind
    parts = [
        words.say(f"weather.sky.{sky}"),
        words.say("weather.degrees", degrees=round(weather.temperature)),
    ]
    if weather.windiness is not None:
        parts.append(words.say(f"weather.wind.{weather.windiness}"))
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


def _right(page: Page, world_state: WorldState) -> Data:
    """Its newest thought and feed lines, but what it is doing now (said under the
    town), each linked to Details; then where to leave a note, and the gift form."""
    words, name = page.words, page.names.name
    latest = Thoughts(page.conn).latest(1)
    underway = world_state.underway
    now = None if underway is None else f"started {underway.move.doing}"
    lines = newest_feed(page.conn, FEED_SHOWN, skip=now)
    return {
        "thinking": {
            "heading": words.say("details.thinking"),
            "thought": thought(page, latest[0]) if latest else None,
            "nothing": words.say("thoughts.nothing"),
            "more": {
                "href": f"{DETAILS}#thinking",
                "text": words.say("panels.all_thoughts", name=name),
            },
        },
        "lately": {
            "heading": words.say("panels.lately"),
            "lines": [feed_line(page, entry) for entry in lines],
            "nothing": words.say("details.nothing"),
            "more": {
                "href": f"{DETAILS}#feed",
                "text": words.say("panels.whole_feed", name=name),
            },
        },
        "note": {
            "href": note_page(page.viewer.owner),
            "text": words.say("panels.leave_note", name=name),
        },
        "gift": gift_form(page),
    }


def _under(page: Page, world_state: WorldState) -> Data:
    """What it is doing, and where; while something is under way, when it began
    and ends (a time of day alone if today) and how far along it is, from 0 to 1."""
    words, name, now = page.words, page.names.name, page.now
    town_words = page.context.town_words
    place = page.context.town.places.get(world_state.location)
    where = town_words.where(world_state.location) or words.say("under.somewhere")
    underway = world_state.underway
    if underway is None:
        return {"doing": words.say("under.at", name=name, where=where), "along": None}
    move = underway.move
    doing = page.said.text(town_words.doing(move))
    # No "where" for a walk, or for what names the place ("looking around the
    # garden"), in any language.
    named = place is not None and content_words(place.name) & content_words(move.doing)
    if isinstance(move, Go) or named:
        text = words.say("under.doing", name=name, doing=doing)
    else:
        text = words.say("under.doing_at", name=name, doing=doing, where=where)
    today = day_number(now)
    start, end = (
        {"time": page.moment(moment, time_only=day_number(moment) == today)}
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


def _mail_card(page: Page) -> Data:
    """How much waits in the mailbox, the latest letters, and where to write or read
    them all."""
    context, words, name = page.context, page.words, page.names.name
    letters = Letters(page.conn)
    waiting = letters.how_many_unread()
    if waiting:
        many = words.say("cards.mail.waiting", count=waiting, name=name)
    else:
        many = words.say("cards.mail.nothing")
    items = []
    # Each letter, folded to who, when and its start: only what everyone may see.
    for letter in reversed(letters.latest(LETTERS_SHOWN)):
        friend = None if letter.person == KEEPER else name_of(letter.person, page.known)
        # Anyone but the owner sees the owner named, not "you".
        if friend is None and not page.viewer.owner:
            friend = page.names.keeper
        if not letter.from_resident:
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
        whole = written(page.said, letter.text)
        start = shorten(whole["text"], LETTER_WORDS, LETTER_CHARS)
        items.append(
            {
                "status": words.parts("cards.mail.status", who=who, when=sent),
                "start": {**whole, "text": start},
                "said": whole,
            }
        )
    # The owner or a friend leaves a note; anyone else reads the letters.
    if page.viewer.person is not None:
        link = {
            "href": note_page(page.viewer.owner),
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


def _board_card(page: Page) -> Data:
    """What is pinned on the noticeboard; for the owner or a friend, each with a
    way to answer it, or to the conversation their answer began."""
    words, letters = page.words, Letters(page.conn)
    # Answered once anyone has sent a note about it, read yet or not.
    answered = letters.answered_pins()
    form = note_page(page.viewer.owner)
    # Only the owner or a friend can answer, by a note.
    writer = page.viewer.person
    yours = {} if writer is None else letters.pin_conversations(writer)
    items = []
    for pin in Board(page.conn).pinned():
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
        items.append({**pin_item(page, pin, answered), "answer": answer})
    return {
        "title": words.say("cards.board.title"),
        "items": items,
        "nothing": words.say("cards.board.nothing"),
    }


def _finds_card(page: Page) -> Data:
    """What is in its collection, latest in first, each with when."""
    words = page.words
    return {
        "title": words.say("cards.finds.title"),
        "items": [
            {
                "text": found_words(page, thing.found, thing.mended),
                "at": page.moment(thing.at),
            }
            for thing in collection(page)
        ],
        "nothing": words.say("cards.finds.nothing"),
    }


def _diary_card(page: Page) -> Data:
    """Today's diary, with a link to its days."""
    words = page.words
    return {
        "title": words.say("cards.diary.title"),
        "items": diary_today(page),
        "nothing": words.say("cards.diary.nothing"),
        "link": {
            "href": DAYS,
            "text": words.say("cards.diary.days", name=page.names.name),
        },
    }


def _terminal_card(page: Page) -> Data:
    """What it looked up lately at the old terminal, newest first, with what it
    found and the pages it read."""
    words, said = page.words, page.said
    items = []
    for lookup in Lookups(page.conn).recent(LOOKUPS_SHOWN):
        found = lookup.outcome == "found" and lookup.text is not None
        # Titles only, never links: a page titled by its link is left out, and a
        # title two pages share is listed once.
        titles = list(
            dict.fromkeys(
                source.title for source in lookup.sources if source.title != source.url
            )
        )
        items.append(
            {
                "at": page.moment(lookup.at),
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


def _mending_card(page: Page) -> Data:
    """The shelf of half-mended things, oldest first, and what it mended lately."""
    words, shelf = page.words, Mending(page.conn).shelf()
    next_up = next_up_on(shelf)
    mended = list(reversed(page.mended))[:MENDED_SHOWN]
    return {
        "title": words.say("cards.mending.title"),
        "items": [_half_mended(page, thing, thing == next_up) for thing in shelf],
        "nothing": words.say("cards.mending.nothing"),
        "mendedHeading": words.say("cards.mending.mended"),
        "mended": [
            {
                "name": find_name(page, thing.found),
                "at": page.moment(thing.mended_at or thing.shelved_at),
            }
            for thing in mended
        ],
    }


def _half_mended(page: Page, thing: HalfMended, next_up: bool) -> Data:
    """Something on the shelf: what is wrong with it, how far along it is in words
    (never its number of goes), whether it is `next_up`, and its latest note."""
    words, said, found = page.words, page.said, thing.found
    name = find_name(page, found)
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


def _writing_card(page: Page) -> Data:
    """The gallery's cabinet: the pieces not filed (`loose`), then its folders and
    the folders inside them, empty ones left out; and its archive, by month."""
    cabinet, words = Cabinet(page.conn), page.words
    filed: dict[int | None, list[Data]] = {}
    for kept in cabinet.in_cabinet():
        filed.setdefault(kept.folder, []).append(_kept(page, kept))
    folders = cabinet.folders()

    def folder(shown: Folder, inside: list[Data]) -> Data:
        return {
            "id": shown.id,
            "name": written(page.said, shown.name),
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
            page.context,
            "archive",
            [(kept.parts[-1], _kept(page, kept)) for kept in archived],
        ),
        "archiveLink": words.say("cards.writing.archive", count=len(archived)),
        **works_words(words),
    }


def _kept(page: Page, kept: Kept) -> Data:
    """A piece on its own, or a serial whole, as the cabinet lists it."""
    if kept.serial is None:
        return written_work(page, kept.parts[0])
    return written_serial(page, kept.serial, kept.parts)


def _frame_card(page: Page) -> Data:
    """The gallery's frames, left to right, each painting opening large."""
    words = page.words
    return {
        "title": words.say("cards.frame.title"),
        "frames": in_frames(Works(page.conn), partial(painted_work, page)),
        "nothing": words.say("cards.frame.nothing"),
        "close": words.say("works.close"),
    }


def _storage_card(page: Page) -> Data:
    """The gallery's art storage: every painting not hanging, by month."""
    return _by_month(
        page.context,
        "storage",
        [
            (work, painted_work(page, work))
            for work in Works(page.conn).put_away(PAINTING)
        ],
    )


def _crate_card(page: Page) -> Data:
    """The gallery's record crate: every tune not in the jukebox, by month."""
    works = Works(page.conn)
    return {
        **_by_month(
            page.context,
            "crate",
            [
                (work, played_work(page, work, works.versions(work)))
                for work in works.put_away(MUSIC)
            ],
        ),
        **tune_words(page.words),
    }


def _by_month(
    context: PageContext, card: str, shown: Sequence[tuple[Work, Data]]
) -> Data:
    """What the gallery keeps put away, by the real month it was made in, newest
    first; this month open, the earlier ones by their links."""
    words = context.words
    this_month = real_month(words, context.clock.real.now())
    months: dict[str, list[Data]] = {}
    for work, item in shown:
        month = real_month(words, context.clock.real_of(work.made_at))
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


def _jukebox_card(page: Page) -> Data:
    """The gallery's jukebox, newest version first, so a reworked tune comes to the
    top (its places are the resident's alone)."""
    works, words = Works(page.conn), page.words
    jukebox = sorted(
        works.shown(MUSIC).values(), key=lambda work: work.made_at, reverse=True
    )
    return {
        "title": words.say("cards.jukebox.title"),
        "items": [played_work(page, work, works.versions(work)) for work in jukebox],
        "nothing": words.say("cards.jukebox.nothing"),
        **tune_words(words),
        "close": words.say("works.close"),
    }


def _books_card(page: Page) -> Data:
    """The den's bookshelf: the book it is reading, those it finished, and its
    notebook by book, the latest open, each line marked with its book's language."""
    context, words, name = page.context, page.words, page.names.name
    reading, finished, notebook = None, [], []
    if context.books_folder is not None:
        shelf = Shelf(page.conn, context.books, context.books_folder)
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
                lines.append({"said": line, "when": page.moment(copied.at)})
            notebook.append(
                {
                    "key": copied_from.book.key,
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
    """A book's key, and its title and author, in the page's language if it names
    them."""
    named = context.book_words.get(book.key)
    title, author = (
        (book.title, book.author)
        if named is None
        else (
            named.title,
            named.author,
        )
    )
    return {
        "key": book.key,
        "title": title,
        "by": context.words.say("cards.books.by", author=author),
    }
