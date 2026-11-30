"""The Town page's panels: what sits around the town, as small pieces of HTML.

The page's script asks for them every couple of seconds and swaps them in, so the
town itself is never reloaded. They are made here, in Python, as every page is,
escaped the same way, and read from the database read-only, so watching never
affects the resident.

- top: the town's day and time, and the weather;
- needs: how well its needs are met, and its mood, as gauges, in a row under the top;
- right: two boxes, its newest thought, and the newest few lines of its feed but
  for what it is doing now (the line under the town says that), each with a link to
  the whole of it on the Details page;
- under: what it is doing, in words, and while something is under way, when it
  began, how long is left, and a bar for how far along it is.

Its cards are made here too, the same way: what a clickable thing on the town shows
when clicked (the mailbox, the noticeboard, the den's shelf and desk, the workshop's
old terminal; see town_cards).
"""

import sqlite3
from datetime import datetime

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People, name_of
from hearth.remembering.fixation import content_words
from hearth.remembering.lookups import Lookups
from hearth.remembering.thoughts import Thoughts
from hearth.resident.needs import Needs
from hearth.site.pages import (
    PageContext,
    connect_read_only,
    diary_today,
    esc,
    feed_items,
    found_words,
    known_weather,
    need_gauges,
    thought_item,
    weather_line,
)
from hearth.site.translated import Translated
from hearth.site.when import part_words, real_time_html, town_time
from hearth.state import load_state
from hearth.town.clock import (
    day_number,
    part_of_day,
    real_clock,
    real_time,
    to_local,
    years_here,
)
from hearth.town.finds import Finds
from hearth.town.moves import Go
from hearth.town.weather import Weather
from hearth.town.world import WorldState
from hearth.words import one_line, shorten

# How many of the newest lines of its feed the Town page shows (see _right).
FEED_SHOWN = 3


def town_panels(context: PageContext) -> dict[str, str]:
    """The Town page's four panels, as HTML: `top`, `needs`, `right` and `under`.
    Before the resident has a saved state, all but the top say it is waking up."""
    now = context.clock.now()
    conn = connect_read_only(context.database)
    try:
        world_state, needs = load_state(conn, context.town)
        weather = known_weather(conn, real_clock(context.clock).now())
        top = _top(context, now, weather)
        if world_state is None or needs is None:
            waking = context.words.say("panels.waking", name=context.names.name)
            waking = f"<p>{esc(waking)}</p>"
            return {"top": top, "needs": waking, "right": waking, "under": waking}
        return {
            "top": top,
            "needs": _needs(context, needs),
            "right": _right(context, conn, world_state),
            "under": _under(
                context, Translated(conn, context.language), world_state, now
            ),
        }
    finally:
        conn.close()


def _top(context: PageContext, now: datetime, weather: Weather | None) -> str:
    """The town's day and time, with the part of the day ("Year 1, Day 3, 9:40 AM,
    morning"), and the weather; on the resident's birthday in the town, that it
    is."""
    words = context.words
    when = words.html(
        "panels.when",
        when=town_time(words, now, context.clock),
        part=esc(part_words(words, now)),
    )
    daylight = part_of_day(to_local(now)) != "night"
    top = f'<p class="when">{when}</p>{weather_line(words, weather, daylight)}'
    if years := years_here(day_number(now)):
        name = context.names.name
        birthday = words.say("panels.birthday", count=years, name=name)
        top += f'<p class="birthday">{esc(birthday)}</p>'
    return top


def _needs(context: PageContext, needs: Needs) -> str:
    """How it is: how well its needs are met, and its mood."""
    label = esc(context.words.say("panels.needs", name=context.names.name))
    return (
        f'<section class="gauges" aria-label="{label}">\n'
        f"{need_gauges(context.words, needs)}\n</section>"
    )


def _right(
    context: PageContext, conn: sqlite3.Connection, world_state: WorldState
) -> str:
    """Two boxes: its newest thought, and the newest few lines of its feed but for
    the start of what it is doing now (the line under the town says that), newest
    first; each with a link to the whole of it on the Details page."""
    words, said = context.words, Translated(conn, context.language)
    latest = Thoughts(conn).latest(1)
    if latest:
        thought = f'<ol class="thoughts">{thought_item(latest[0], context, said)}</ol>'
    else:
        thought = f"<p>{esc(words.say('thoughts.nothing'))}</p>"
    underway = world_state.underway
    now = None if underway is None else f"started {underway.move.doing}"
    lines = feed_items(context, conn, FEED_SHOWN, skip=now)
    feed = "\n".join(lines) or f"<li>{esc(words.say('details.nothing'))}</li>"
    name = context.names.name
    every_thought = esc(words.say("panels.all_thoughts", name=name))
    whole_feed = esc(words.say("panels.whole_feed", name=name))
    return (
        '<section class="thinking">\n'
        f"<h2>{esc(words.say('details.thinking'))}</h2>\n{thought}\n"
        f'<p class="more"><a href="/details#thinking">{every_thought}</a></p>\n'
        "</section>\n"
        '<section class="lately">\n'
        f"<h2>{esc(words.say('panels.lately'))}</h2>\n"
        f'<ol class="feed">\n{feed}\n</ol>\n'
        f'<p class="more"><a href="/details#feed">{whole_feed}</a></p>\n'
        "</section>"
    )


def _under(
    context: PageContext, said: Translated, world_state: WorldState, now: datetime
) -> str:
    """What it is doing, and where, in words; and while something is under way,
    when it began and when it ends, in town time (the end only as a time of day if
    it ends the day it began), and a bar for how far along it is. What it is doing
    is in the town's words, or, for what it named itself (practicing a craft of
    its own), as the translations have it (`said`)."""
    words, name = context.words, context.names.name
    town_words = context.town_words
    place = context.town.places.get(world_state.location)
    where = town_words.where(world_state.location) or words.say("under.somewhere")
    underway = world_state.underway
    if underway is None:
        return (
            f'<p class="doing">{esc(words.say("under.at", name=name, where=where))}</p>'
        )
    move = underway.move
    doing = said.text(town_words.doing(move))
    # Where it is goes without saying for a walk, and for what names the place
    # already ("looking around the garden"), as the town's own words tell, in any
    # language.
    named = place is not None and content_words(place.name) & content_words(move.doing)
    if isinstance(move, Go) or named:
        text = words.say("under.doing", name=name, doing=doing)
    else:
        text = words.say("under.doing_at", name=name, doing=doing, where=where)
    same_day = day_number(underway.started_at) == day_number(underway.ends_at)
    when = words.html(
        "under.span",
        start=town_time(words, underway.started_at, context.clock),
        end=town_time(words, underway.ends_at, context.clock, time_only=same_day),
    )
    span = (underway.ends_at - underway.started_at).total_seconds()
    gone = (now - underway.started_at).total_seconds()
    along = min(1.0, max(0.0, gone / span)) if span > 0 else 1.0
    return (
        f'<p class="doing">{esc(text)}</p>\n'
        f'<p class="along">{when}</p>\n'
        f'<progress max="1" value="{along:.2f}" '
        f'aria-label="{esc(words.say("under.along"))}">'
        f"{round(along * 100)}%</progress>"
    )


# --- Cards ------------------------------------------------------------------------

# How many of the latest letters between them the mailbox's card shows, and how
# much of each.
LETTERS_SHOWN = 4
LETTER_WORDS = 20
LETTER_CHARS = 140
# How many of its latest sittings at the old terminal its card shows.
LOOKUPS_SHOWN = 5


def town_cards(context: PageContext) -> dict[str, str]:
    """What the Town page's clickable things show (see CARDS in townmap), as HTML,
    by card: `mail` (how much is waiting in the mailbox, and the latest letters
    between the owner and the resident), `board` (what is pinned, each with a link
    to answer it), `finds` (what it has kept), `diary` (today's diary) and
    `terminal` (what it has looked up lately)."""
    now = context.clock.now()
    conn = connect_read_only(context.database)
    try:
        return {
            "mail": _mail_card(context, conn),
            "board": _board_card(context, conn),
            "finds": _finds_card(context, conn),
            "diary": _diary_card(context, conn, now),
            "terminal": _terminal_card(context, conn),
        }
    finally:
        conn.close()


def _mail_card(context: PageContext, conn: sqlite3.Connection) -> str:
    words, name = context.words, context.names.name
    said = Translated(conn, context.language)
    letters = Letters(conn)
    waiting = letters.unread()
    parts = [f"<h3>{esc(words.say('cards.mail.title'))}</h3>"]
    if waiting:
        many = words.say("cards.mail.waiting", count=len(waiting), name=name)
        parts.append(f"<p>{esc(many)}</p>")
    else:
        parts.append(f"<p>{esc(words.say('cards.mail.nothing'))}</p>")
    lines = []
    known = People(conn).known(context.names.keeper)
    # Each letter folded to who, when and its start, opening to the whole of it: the
    # owner's and every friend's, a friend's by their name, but only what everyone
    # may see (never a note held, or not checked yet).
    for letter in reversed(letters.latest(LETTERS_SHOWN, public=True)):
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
        sent = real_time_html(words, real_time(context.clock, letter.at))
        status = words.html("cards.mail.status", who=esc(who), when=sent)
        text, marked = said.text(letter.text), said.marking(letter.text)
        # Its start, shortened from what is shown, and marked as the whole is; it
        # shows only while the letter is folded (see .start in style.css).
        start = esc(shorten(one_line(text), LETTER_WORDS, LETTER_CHARS))
        lines.append(
            f'<li><details><summary><span class="status">{status}</span> '
            f'<span class="start"{marked}>{start}</span></summary>'
            f'<p class="letter"{marked}>{esc(text)}</p></details></li>'
        )
    if lines:
        parts.append("<ul>\n" + "\n".join(lines) + "\n</ul>")
    # The owner leaves a note; a visitor reads the letters.
    if context.visitor:
        letters_link = esc(words.say("cards.mail.read_letters"))
        parts.append(f'<p><a href="/letters">{letters_link}</a></p>')
    else:
        leave = esc(words.say("cards.mail.leave_note"))
        parts.append(f'<p><a href="/note">{leave}</a></p>')
    return "\n".join(parts)


def _board_card(context: PageContext, conn: sqlite3.Connection) -> str:
    words, said = context.words, Translated(conn, context.language)
    title = f"<h3>{esc(words.say('cards.board.title'))}</h3>"
    pinned = Board(conn).pinned()
    if not pinned:
        return f"{title}\n<p>{esc(words.say('cards.board.nothing'))}</p>"
    # Answered once the owner has sent a note about it, whether or not the
    # resident has read it yet.
    answered = Letters(conn).answered_pins()
    lines = []
    for pin in pinned:
        if pin.id in answered:
            after = (
                f' <span class="status">{esc(words.say("cards.board.answered"))}</span>'
            )
        elif context.visitor:
            # Answering is by note, which a visitor cannot leave.
            after = ""
        else:
            answer = esc(words.say("cards.board.answer"))
            after = f' <a href="/note?about={pin.id}">{answer}</a>'
        kind = esc(words.say(f"cards.board.kinds.{pin.kind}"))
        lines.append(
            f'<li><span class="kind kind-{esc(pin.kind)}">{kind}</span> '
            f"{said.block(pin.text)}{after}</li>"
        )
    return f"{title}\n<ul>\n" + "\n".join(lines) + "\n</ul>"


def _finds_card(context: PageContext, conn: sqlite3.Connection) -> str:
    words = context.words
    title = f"<h3>{esc(words.say('cards.finds.title'))}</h3>"
    kept = Finds(conn, ()).kept()
    if not kept:
        return f"{title}\n<p>{esc(words.say('cards.finds.nothing'))}</p>"
    said = Translated(conn, context.language)
    lines = [
        f"<li>{esc(found_words(context, found, said))}"
        f' <span class="status">{town_time(words, found.at, context.clock)}</span></li>'
        for found in reversed(kept)
    ]
    return f"{title}\n<ul>\n" + "\n".join(lines) + "\n</ul>"


def _diary_card(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    words = context.words
    nothing = f"<p>{esc(words.say('cards.diary.nothing'))}</p>"
    today = diary_today(context, now, Translated(conn, context.language)) or nothing
    days = esc(words.say("cards.diary.days", name=context.names.name))
    return (
        f"<h3>{esc(words.say('cards.diary.title'))}</h3>\n"
        f'<div class="diary">\n{today}\n</div>\n'
        f'<p><a href="/days">{days}</a></p>'
    )


def _terminal_card(context: PageContext, conn: sqlite3.Connection) -> str:
    words = context.words
    title = f"<h3>{esc(words.say('cards.terminal.title'))}</h3>"
    recent = Lookups(conn).recent(LOOKUPS_SHOWN)
    if not recent:
        return f"{title}\n<p>{esc(words.say('cards.terminal.nothing'))}</p>"
    said = Translated(conn, context.language)
    lines = []
    for lookup in recent:
        when = town_time(words, lookup.at, context.clock)
        topic = said.block(lookup.topic)
        head = f'<span class="status">{when}</span> {topic}'
        if lookup.outcome != "found" or lookup.text is None:
            how = esc(words.say(f"cards.terminal.{lookup.outcome}"))
            lines.append(f'<li>{head} <span class="status">{how}</span></li>')
            continue
        # Folded to when and what, opening to what it found and the titles of the
        # pages it read: never their links. A page with no title of its own has its
        # link for one, so it is left out.
        titles = [
            source.title for source in lookup.sources if source.title != source.url
        ]
        read = ""
        if titles:
            listed = "".join(f"<li>{esc(page)}</li>" for page in titles)
            read = (
                f'<p class="status">{esc(words.say("cards.terminal.read"))}</p>'
                f'<ul class="sources">{listed}</ul>'
            )
        lines.append(
            f"<li><details><summary>{head}</summary>"
            f'<p class="looked">{said.block(lookup.text)}</p>{read}</details></li>'
        )
    return f"{title}\n<ul>\n" + "\n".join(lines) + "\n</ul>"
