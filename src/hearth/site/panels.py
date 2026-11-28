"""The Town page's panels: what sits around the town, as small pieces of HTML.

The page's script asks for them every couple of seconds and swaps them in, so the
town itself is never reloaded. They are made here, in Python, as every page is,
escaped the same way, and read from the database read-only, so watching never
affects the resident.

- top: the town's day and time, and the weather;
- needs: how well its needs are met, and its mood, as gauges, in a row under the top;
- right: right now, its latest thought, what it is working on and wondering about,
  what it is holding, mail waiting and what is pinned on the noticeboard, the newest
  thing it noticed, and a link to its days; and under that, its earlier thoughts, as
  a running stream in a box of its own that scrolls;
- under: what it is doing, in words, and while something is under way, when it
  began, how long is left, and a bar for how far along it is.

Its cards are made here too, the same way: what a clickable thing on the town shows
when clicked (the mailbox, the noticeboard, the den's shelf and desk; see
town_cards).
"""

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from hearth.mail.board import Board
from hearth.mail.letters import KEEPER, Letters
from hearth.remembering.fixation import content_words
from hearth.remembering.memory import Memory
from hearth.remembering.thoughts import Thoughts
from hearth.resident.needs import Needs
from hearth.resident.threads import Threads
from hearth.site.pages import (
    PageContext,
    connect_read_only,
    diary_today,
    esc,
    holding_line,
    known_weather,
    need_gauges,
    thought_item,
    thought_stream,
    weather_line,
    where_words,
)
from hearth.state import load_state
from hearth.town.clock import (
    clock_text,
    day_number,
    part_of_day,
    real_clock,
    to_local,
    when_text,
)
from hearth.town.finds import Finds
from hearth.town.moves import Activity, Go
from hearth.town.weather import Weather
from hearth.town.world import WorldState
from hearth.words import count_of, minutes_text, one_line, shorten

# How many of the latest lines in the feed to look through for the newest thing it
# noticed.
NOTICED_FROM = 40


def town_panels(context: PageContext) -> dict[str, str]:
    """The Town page's four panels, as HTML: `top`, `needs`, `right` and `under`.
    Before the resident has a saved state, all but the top say it is waking up."""
    now = context.clock.now()
    conn = connect_read_only(context.database)
    try:
        world_state, needs = load_state(conn, context.town)
        top = _top(now, known_weather(conn, real_clock(context.clock).now()))
        if world_state is None or needs is None:
            waking = f"<p>{esc(context.resident.name)} is just waking up.</p>"
            return {"top": top, "needs": waking, "right": waking, "under": waking}
        return {
            "top": top,
            "needs": _needs(context, needs),
            "right": _right(context, conn),
            "under": _under(context, world_state, now),
        }
    finally:
        conn.close()


def _top(now: datetime, weather: Weather | None) -> str:
    """The town's day and time ("Day 3, 9:40 am, morning"), and the weather."""
    local = to_local(now)
    part = part_of_day(local)
    when = f"Day {day_number(now)}, {clock_text(local)}, {part}"
    return f'<p class="when">{esc(when)}</p>{weather_line(weather, part != "night")}'


def _needs(context: PageContext, needs: Needs) -> str:
    """How it is: how well its needs are met, and its mood."""
    label = esc(f"How well each of {context.resident.name}'s needs is met")
    return (
        f'<section class="gauges" aria-label="{label}">\n'
        f"{need_gauges(needs)}\n</section>"
    )


def _right(context: PageContext, conn: sqlite3.Connection) -> str:
    """Right now, and under it the thoughts before its latest (the latest is the
    first thing right now shows), in a box that scrolls."""
    return (
        f'<section class="right-now">\n{_right_now(context, conn)}\n</section>\n'
        '<section class="earlier">\n<h2>Earlier thoughts</h2>\n'
        f'<div class="scroll">\n{thought_stream(context, conn, after_latest=True)}\n'
        "</div>\n</section>"
    )


def _right_now(context: PageContext, conn: sqlite3.Connection) -> str:
    """Right now: its latest thought, its open projects and questions, what it is
    holding, the mailbox and the noticeboard, the newest thing it noticed, and a
    link to its days."""
    name = context.resident.name
    parts = ["<h2>Right now</h2>"]
    latest = Thoughts(conn).latest(1)
    if latest:
        parts.append(
            f'<ol class="thoughts">{thought_item(latest[0], context.town)}</ol>'
        )
    threads = Threads(conn).open_threads()
    parts.append(
        _titled("Working on", [t.text for t in threads if t.kind == "project"])
    )
    parts.append(
        _titled("Wondering", [t.text for t in threads if t.kind == "question"])
    )
    parts.append(holding_line(context, conn))
    if Letters(conn).unread():
        parts.append(
            '<p class="mail">The mailbox flag is up: there is mail waiting.</p>'
        )
    parts.append(
        _titled("On the noticeboard", [pin.text for pin in Board(conn).pinned()])
    )
    noticed = next(
        (
            entry
            for entry in reversed(Memory(conn).recent_feed(NOTICED_FROM))
            if entry.kind == "noticed"
        ),
        None,
    )
    if noticed is not None:
        parts.append(
            '<h3>Just noticed</h3>\n<p class="noticed">'
            f"<time>{to_local(noticed.at):%H:%M}</time> {esc(noticed.text)}</p>"
        )
    days = esc(f"{name}'s days and diary")
    parts.append(f'<p><a href="/days">{days}</a></p>')
    return "\n".join(part for part in parts if part)


def _under(context: PageContext, world_state: WorldState, now: datetime) -> str:
    """What it is doing, and where, in words; and while something is under way,
    when it began, how long is left (or until when, for what lasts until dawn), and
    a bar for how far along it is."""
    name = context.resident.name
    place = context.town.places.get(world_state.location)
    where = place.where if place is not None else "somewhere"
    underway = world_state.underway
    if underway is None:
        return f'<p class="doing">{esc(f"{name} is {where}.")}</p>'
    move = underway.move
    # Where it is goes without saying for a walk, and for what names the place
    # already ("looking around the garden").
    named = place is not None and content_words(place.name) & content_words(move.doing)
    if isinstance(move, Go) or named:
        text = f"{name} is {move.doing}."
    else:
        text = f"{name} is {move.doing}, {where}."
    if isinstance(move, Activity) and move.until_dawn:
        left = f"until {clock_text(to_local(underway.ends_at))}"
    else:
        left = f"{minutes_text((underway.ends_at - now).total_seconds() / 60)} to go"
    since = f"Since {clock_text(to_local(underway.started_at))}, {left}"
    span = (underway.ends_at - underway.started_at).total_seconds()
    gone = (now - underway.started_at).total_seconds()
    along = min(1.0, max(0.0, gone / span)) if span > 0 else 1.0
    return (
        f'<p class="doing">{esc(text)}</p>\n'
        f'<p class="along">{esc(since)}</p>\n'
        f'<progress max="1" value="{along:.2f}" aria-label="How far along">'
        f"{round(along * 100)}%</progress>"
    )


def _titled(title: str, items: Sequence[str]) -> str:
    """A short list under a heading, or nothing if there is nothing in it."""
    if not items:
        return ""
    listed = "\n".join(f"<li>{esc(item)}</li>" for item in items)
    return f"<h3>{esc(title)}</h3>\n<ul>\n{listed}\n</ul>"


# --- Cards ------------------------------------------------------------------------

# How many of the latest letters between them the mailbox's card shows, and how
# much of each.
LETTERS_SHOWN = 4
LETTER_WORDS = 20
LETTER_CHARS = 140


def town_cards(context: PageContext) -> dict[str, str]:
    """What the Town page's clickable things show (see CARDS in townmap), as HTML,
    by card: `mail` (how much is waiting in the mailbox, and the latest letters
    between the owner and the resident), `board` (what is pinned, each with a link
    to answer it), `finds` (what it has kept) and `diary` (today's diary)."""
    now = context.clock.now()
    conn = connect_read_only(context.database)
    try:
        return {
            "mail": _mail_card(context, conn, now),
            "board": _board_card(conn),
            "finds": _finds_card(context, conn, now),
            "diary": _diary_card(context, now),
        }
    finally:
        conn.close()


def _mail_card(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    name = context.resident.name
    letters = Letters(conn)
    waiting = letters.unread()
    parts = ["<h3>The mailbox</h3>"]
    if waiting:
        many = count_of(len(waiting), "letter", "letters")
        parts.append(f"<p>{esc(f'{many} waiting for {name}.')}</p>")
    else:
        parts.append("<p>Nothing waiting.</p>")
    lines = []
    # Each letter folded to who, when and its start, opening to the whole of it.
    for letter in reversed(letters.recent(KEEPER, LETTERS_SHOWN)):
        who = "from you" if letter.direction == "to resident" else f"from {name}"
        said = shorten(one_line(letter.text), LETTER_WORDS, LETTER_CHARS)
        lines.append(
            f'<li><details><summary><span class="status">{esc(who)}, '
            f"{esc(when_text(letter.at, now))}</span> {esc(said)}</summary>"
            f'<p class="letter">{esc(letter.text)}</p></details></li>'
        )
    if lines:
        parts.append("<ul>\n" + "\n".join(lines) + "\n</ul>")
    parts.append('<p><a href="/note">Leave a note</a></p>')
    return "\n".join(parts)


def _board_card(conn: sqlite3.Connection) -> str:
    pinned = Board(conn).pinned()
    if not pinned:
        return "<h3>The noticeboard</h3>\n<p>Nothing pinned.</p>"
    lines = []
    for pin in pinned:
        if pin.answered_at:
            after = ' <span class="status">answered</span>'
        else:
            after = f' <a href="/note?about={pin.id}">Answer this</a>'
        lines.append(
            f'<li><span class="kind kind-{esc(pin.kind)}">{esc(pin.kind)}</span> '
            f"{esc(pin.text)}{after}</li>"
        )
    return "<h3>The noticeboard</h3>\n<ul>\n" + "\n".join(lines) + "\n</ul>"


def _finds_card(context: PageContext, conn: sqlite3.Connection, now: datetime) -> str:
    kept = Finds(conn, ()).kept()
    if not kept:
        return "<h3>On the shelf</h3>\n<p>Nothing kept yet.</p>"
    lines = [
        f"<li>{esc(found.name + where_words(context.town, found.place, ', found '))}"
        f' <span class="status">{esc(when_text(found.at, now))}</span></li>'
        for found in reversed(kept)
    ]
    return "<h3>On the shelf</h3>\n<ul>\n" + "\n".join(lines) + "\n</ul>"


def _diary_card(context: PageContext, now: datetime) -> str:
    name = context.resident.name
    today = diary_today(context, now) or "<p>Nothing written today yet.</p>"
    days = esc(f"{name}'s days")
    return (
        f'<h3>Today\'s diary</h3>\n<div class="diary">\n{today}\n</div>\n'
        f'<p><a href="/days">{days}</a></p>'
    )
