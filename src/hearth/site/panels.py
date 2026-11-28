"""The Town page's panels: what sits around the town, as small pieces of HTML.

The page's script asks for them every couple of seconds and swaps them in, so the
town itself is never reloaded. They are made here, in Python, as every page is,
escaped the same way, and read from the database read-only, so watching never
affects the resident.

- top: the town's day and time, and the weather;
- left: how well its needs are met, and its mood, as gauges;
- right: right now, its latest thought, what it is working on and wondering about,
  what it is holding, mail waiting and what is pinned on the noticeboard, the newest
  thing it noticed, and a link to its days; and under that, its earlier thoughts, as
  a running stream in a box of its own that scrolls;
- under: what it is doing, in words.
"""

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.remembering.memory import Memory
from hearth.remembering.thoughts import Thoughts
from hearth.resident.needs import Needs
from hearth.resident.threads import Threads
from hearth.site.pages import (
    PageContext,
    connect_read_only,
    esc,
    holding_line,
    known_weather,
    need_gauges,
    thought_item,
    thought_stream,
    weather_line,
)
from hearth.state import load_state
from hearth.town.clock import clock_text, day_number, part_of_day, real_clock, to_local
from hearth.town.moves import Go
from hearth.town.weather import Weather
from hearth.town.world import WorldState

# How many of the latest lines in the feed to look through for the newest thing it
# noticed.
NOTICED_FROM = 40


def town_panels(context: PageContext) -> dict[str, str]:
    """The Town page's four panels, as HTML: `top`, `left`, `right` and `under`.
    Before the resident has a saved state, all but the top say it is waking up."""
    now = context.clock.now()
    conn = connect_read_only(context.database)
    try:
        world_state, needs = load_state(conn, context.town)
        top = _top(now, known_weather(conn, real_clock(context.clock).now()))
        if world_state is None or needs is None:
            waking = f"<p>{esc(context.resident.name)} is just waking up.</p>"
            return {"top": top, "left": waking, "right": waking, "under": waking}
        return {
            "top": top,
            "left": _left(context, needs),
            "right": _right(context, conn),
            "under": _under(context, world_state),
        }
    finally:
        conn.close()


def _top(now: datetime, weather: Weather | None) -> str:
    """The town's day and time ("Day 3, 9:40 am, morning"), and the weather."""
    local = to_local(now)
    part = part_of_day(local)
    when = f"Day {day_number(now)}, {clock_text(local)}, {part}"
    return f'<p class="when">{esc(when)}</p>{weather_line(weather, part != "night")}'


def _left(context: PageContext, needs: Needs) -> str:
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


def _under(context: PageContext, world_state: WorldState) -> str:
    """What it is doing, and where, in words."""
    name = context.resident.name
    place = context.town.places.get(world_state.location)
    where = place.where if place is not None else "somewhere"
    underway = world_state.underway
    if underway is None:
        text = f"{name} is {where}."
    elif isinstance(underway.move, Go):
        text = f"{name} is {underway.move.doing}."
    else:
        text = f"{name} is {underway.move.doing}, {where}."
    return f'<p class="doing">{esc(text)}</p>'


def _titled(title: str, items: Sequence[str]) -> str:
    """A short list under a heading, or nothing if there is nothing in it."""
    if not items:
        return ""
    listed = "\n".join(f"<li>{esc(item)}</li>" for item in items)
    return f"<h3>{esc(title)}</h3>\n<ul>\n{listed}\n</ul>"
