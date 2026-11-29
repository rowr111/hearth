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
    found_words,
    holding_line,
    known_weather,
    need_gauges,
    thought_item,
    thought_stream,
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
        weather = known_weather(conn, real_clock(context.clock).now())
        top = _top(context, now, weather)
        if world_state is None or needs is None:
            waking = context.words.say("panels.waking", name=context.names.name)
            waking = f"<p>{esc(waking)}</p>"
            return {"top": top, "needs": waking, "right": waking, "under": waking}
        return {
            "top": top,
            "needs": _needs(context, needs),
            "right": _right(context, conn),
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


def _right(context: PageContext, conn: sqlite3.Connection) -> str:
    """Right now, and under it the thoughts before its latest (the latest is the
    first thing right now shows), in a box that scrolls."""
    earlier = esc(context.words.say("panels.earlier"))
    return (
        f'<section class="right-now">\n{_right_now(context, conn)}\n</section>\n'
        f'<section class="earlier">\n<h2>{earlier}</h2>\n'
        f'<div class="scroll">\n{thought_stream(context, conn, after_latest=True)}\n'
        "</div>\n</section>"
    )


def _right_now(context: PageContext, conn: sqlite3.Connection) -> str:
    """Right now: its latest thought, its open projects and questions, what it is
    holding, the mailbox and the noticeboard, the newest thing it noticed, and a
    link to its days; all but the heading in a box that scrolls, so that on a wide
    window it fits beside the town (see style.css)."""
    words, said = context.words, Translated(conn, context.language)
    parts = [f"<h2>{esc(words.say('panels.right_now'))}</h2>"]
    latest = Thoughts(conn).latest(1)
    if latest:
        thought = thought_item(latest[0], context, said)
        parts.append(f'<ol class="thoughts">{thought}</ol>')
    threads = Threads(conn).open_threads()
    parts.append(
        _titled(
            words.say("panels.working_on"),
            [said.block(t.text) for t in threads if t.kind == "project"],
        )
    )
    parts.append(
        _titled(
            words.say("panels.wondering"),
            [said.block(t.text) for t in threads if t.kind == "question"],
        )
    )
    parts.append(holding_line(context, conn))
    if Letters(conn).unread():
        parts.append(f'<p class="mail">{esc(words.say("panels.mail_waiting"))}</p>')
    parts.append(
        _titled(
            words.say("panels.on_the_board"),
            [said.block(pin.text) for pin in Board(conn).pinned()],
        )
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
            f"<h3>{esc(words.say('panels.just_noticed'))}</h3>\n"
            '<p class="noticed">'
            f"{town_time(words, noticed.at, context.clock)} {said.block(noticed.text)}"
            "</p>"
        )
    days = esc(words.say("panels.days", name=context.names.name))
    parts.append(f'<p><a href="/days">{days}</a></p>')
    heading, rest = parts[0], [part for part in parts[1:] if part]
    return f'{heading}\n<div class="scroll">\n' + "\n".join(rest) + "\n</div>"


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


def _titled(title: str, items: Sequence[str]) -> str:
    """A short list under a heading, or nothing if there is nothing in it. The
    items are HTML already (escaped, see Translated.block)."""
    if not items:
        return ""
    listed = "\n".join(f"<li>{item}</li>" for item in items)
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
            "mail": _mail_card(context, conn),
            "board": _board_card(context, conn),
            "finds": _finds_card(context, conn),
            "diary": _diary_card(context, conn, now),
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
    # Each letter folded to who, when and its start, opening to the whole of it.
    for letter in reversed(letters.recent(KEEPER, LETTERS_SHOWN)):
        if letter.direction == "to resident":
            who = words.say("cards.mail.from_you")
        else:
            who = words.say("cards.mail.from_resident", name=name)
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
    leave = esc(words.say("cards.mail.leave_note"))
    parts.append(f'<p><a href="/note">{leave}</a></p>')
    return "\n".join(parts)


def _board_card(context: PageContext, conn: sqlite3.Connection) -> str:
    words, said = context.words, Translated(conn, context.language)
    title = f"<h3>{esc(words.say('cards.board.title'))}</h3>"
    pinned = Board(conn).pinned()
    if not pinned:
        return f"{title}\n<p>{esc(words.say('cards.board.nothing'))}</p>"
    lines = []
    for pin in pinned:
        if pin.answered_at:
            after = (
                f' <span class="status">{esc(words.say("cards.board.answered"))}</span>'
            )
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
