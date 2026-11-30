"""The local pages, served only to this machine, and the note form.

The pages themselves are made in pages, and read the database read-only, so watching
never affects the resident. The only things that write are the note page's forms,
and the Friends page's (see friends): one leaves a letter in the mailbox, one
answers the resident's ask to learn a craft, one takes a letter down (see hiding),
one revokes a friend's invite, and one lets a note held for the owner through, or
throws it away. Only fixed paths are served (the pages, the note page, the Letters
page, the Friends page, the stylesheet, and the Town page's scripts, art, map,
state, panels and cards; the Town page is the home page; and the app's, below), and
no file is ever opened from a name in a request. The language
picker's address keeps a choice of language in a cookie (see language) and sends
the browser back to the page it was on, only ever one of hearth's own.
Every value is escaped. Of the pages made here, none needs JavaScript but the Town
page, whose own scripts draw the town, keep its panels up to date and make its
sounds; only that page may run a script, and only its own.

The app (built from the project's app folder; see the README) shows Details, Who it
is, Its days and Memories (APP_PAGES): its page is served at their addresses, with
the files its build made, by those names alone, read when hearth starts (see
load_built_app), and the data it asks for (see api). Those pages may run the app's
scripts, which may ask hearth itself for data; nothing else, and nothing from
anywhere else. While the app is not built, those addresses say how to build it.

A second server, on another port, serves the public view, what anyone watching sees
(see PageContext.visitor): the same pages and Letters, but never the note page, the
Friends page or any form, so nothing there writes.

The forms are protected even though only this machine can reach them, because any
website open in a browser here could otherwise send them requests. Each form carries a
secret token, a request must come from this page's own address, and every request's
Host must name this machine, which also stops a site that points its own name at it.
"""

import hmac
import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.mail.board import Board, Pin
from hearth.mail.hiding import hide_letter
from hearth.mail.letters import (
    FRIEND_NOTES_A_DAY,
    MAX_LETTER_CHARS,
    Letter,
    LetterError,
    Letters,
)
from hearth.mail.people import KEEPER, People, Person, name_of
from hearth.resident.crafts import Craft, Crafts
from hearth.site.api.days import days
from hearth.site.api.details import details
from hearth.site.api.frame import frame
from hearth.site.api.memories import memories
from hearth.site.api.town import cards, panels
from hearth.site.api.town_state import town_state
from hearth.site.api.who_it_is import who_it_is
from hearth.site.friends import (
    DECISIONS,
    decide_note,
    render_friends_page,
    revoke_invite,
)
from hearth.site.language import (
    ENGLISH,
    LANGUAGES,
    PICKER_PATH,
    chosen,
    language_cookie,
)
from hearth.site.pages import (
    PageContext,
    connect_read_only,
    esc,
    in_layout,
    page_version,
    render_town_page,
)
from hearth.site.panels import town_cards, town_panels
from hearth.site.translated import Translated
from hearth.site.when import real_time_html, real_when
from hearth.site.words import Words
from hearth.town.clock import Clock, real_clock, real_time, town_at

HOST = "127.0.0.1"
NOTES_SHOWN = 10
# How often the Letters page reloads itself, in seconds: it has no form to interrupt.
LETTERS_REFRESH = 30
# Room for the longest note however it is written: a character can take up to 4
# bytes in UTF-8, and a browser sends each byte of a form as 3 ("%E3"), so a note of
# Japanese takes far more bytes than one of English. Plus room for the rest of the
# form.
MAX_BODY_BYTES = MAX_LETTER_CHARS * 4 * 3 + 4 * 1024
# How much of an oversized request to read and discard so the sender sees the refusal.
MAX_DISCARD_BYTES = 1024 * 1024

# The answers the owner can give an ask to learn a craft.
ANSWERS = {"yes": True, "no": False}

# The owner's own pages, never served in the public view (see PageContext.visitor).
OWNERS_PAGES = frozenset({"/note", "/friends"})

# What saving a note or an answer, or revoking an invite, can fail with for now: the
# database locked past its busy timeout, or not opening.
DATABASE_ERRORS = (sqlite3.Error, storage.StorageError)

# Pages load nothing but their own stylesheet: no scripts, no outside requests. Forms
# may only post back here, and no other site may show these pages inside its own.
# The referrer policy is "same-origin", not "no-referrer": under "no-referrer" a
# browser sends the note form's Origin as "null", and the origin check refuses it.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

# The Town page may also run its own script, and that script may ask hearth itself
# for the town's art, map and state; nothing else, and nothing from anywhere else.
TOWN_POLICY = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
# The app's pages need the same: the app's own scripts, asking hearth itself for
# their data.
APP_POLICY = TOWN_POLICY

# Where the app's build puts it; the pages it shows; the data it asks for, by
# path; and the types of file its build makes that are served, each with its
# content type (any other is left out, see load_built_app).
APP_DIR = PROJECT_ROOT / "app" / "dist"
APP_PAGES = frozenset({"/details", "/self", "/days", "/memories"})
APP_DATA: Mapping[str, Callable[[PageContext, Mapping[str, list[str]]], object]] = {
    "/api/frame": lambda context, _: frame(context),
    "/api/details": lambda context, _: details(context),
    "/api/self": lambda context, _: who_it_is(context),
    # Today's thoughts, when the page has them open.
    "/api/days": lambda context, query: days(
        context, thoughts=query.get("thoughts") == ["1"]
    ),
    "/api/memories": lambda context, _: memories(context),
    # The Town page: its panels, the town's state, and its cards.
    "/api/town": lambda context, _: panels(context),
    "/api/town/state": lambda context, _: town_state(context),
    "/api/town/cards": lambda context, _: cards(context),
}
APP_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}

# hearth's own pages, which the language picker may send a browser back to.
PAGE_PATHS = frozenset({"/", "/note", "/letters", "/friends", *APP_PAGES})

log = logging.getLogger(__name__)

# Every error page: what went wrong under a heading, and the error's number, small,
# with a link back to the town, in the reader's language, on one card as wide as the
# page. It loads nothing but the stylesheet.
ERROR_PAGE = """<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="format-detection" content="telephone=no, email=no, address=no">
<title>{title}</title>
<link rel="stylesheet" href="/style.css">
</head>
<body>
<main>
<section class="error">
<h1>{title}</h1>
<p>{message}</p>
<p class="status">{code}</p>
<p><a href="/">{home}</a></p>
</section>
</main>
</body>
</html>
"""
# The answers that carry no page.
NO_BODY = frozenset(
    {HTTPStatus.NO_CONTENT, HTTPStatus.RESET_CONTENT, HTTPStatus.NOT_MODIFIED}
)


def error_page(words: Words, code: int, message: str) -> str:
    """The error page in `words` for an error numbered `code`, saying `message`."""
    return ERROR_PAGE.format(
        lang=words.language,
        title=esc(words.say("errors.title")),
        message=esc(message),
        code=esc(words.say("errors.code", code=code)),
        home=esc(words.say("errors.home")),
    )


def render_note_page(
    context: PageContext,
    sent: bool = False,
    answered: bool = False,
    chosen_pin: str = "",
    chosen_sender: str = "",
    refused: str = "",
    draft: str = "",
    hiding: str = "",
    hidden: bool = False,
) -> str:
    """The note page. `chosen_pin` is the id of the pin a note is to answer, chosen
    already in its form (as the Town page's noticeboard card links to it), if it is
    still pinned. `chosen_sender` is the id of the friend the form is to write as,
    chosen already, if they may still write (see _sender_choice). `refused` is why
    a note just sent could not be left (a LetterError's reason), said above the
    form, which keeps what was written (`draft`). `hiding` is the id of a letter to
    ask whether to take down, if it is still shown, and `hidden` says one just
    was."""
    conn = connect_read_only(context.database)
    try:
        asking = Crafts(conn, context.town).waiting()
        letters = Letters(conn)
        notes = letters.latest(NOTES_SHOWN)
        to_hide = letters.get(int(hiding)) if hiding.isdecimal() else None
        people = People(conn)
        known = people.known(context.names.keeper)
        friends = [p for p in people.everyone() if p.revoked_at is None]
        written_out = _written_out(conn, context.clock, friends)
        board = Board(conn)
        pinned = board.pinned()
        about = {
            letter.about_wish: board.get(letter.about_wish)
            for letter in notes
            if letter.about_wish is not None
        }
        words, names = context.words, context.names
        said = Translated(conn, context.language)
        items = "\n".join(
            _note_item(words, said, letter, names.name, about, context.clock, known)
            for letter in reversed(notes)
        )
        # A friend's note is checked before it goes in the mailbox; the owner's is not.
        writer = next((f for f in friends if f.id == chosen_sender), None)
        if writer is None:
            just_sent = words.say("note.sent")
        else:
            just_sent = words.say("note.sent_friend", friend=writer.username)
        again = _midnights(context.clock)[1]
        why = ""
        if refused:
            why = _refusal(words, refused, name_of(chosen_sender, known), again)
        content = context.templates["note"].substitute(
            hide=(
                _hide_question(context, said, to_hide, known)
                if to_hide is not None
                else ""
            ),
            hidden=(
                f'<p class="sent">{esc(words.say("note.hidden"))}</p>' if hidden else ""
            ),
            h_note=esc(words.say("note.title", name=names.name)),
            will_find=esc(words.say("note.will_find", name=names.name)),
            no_links=esc(words.say("note.no_links")),
            refused=f'<p class="refused">{why}</p>' if why else "",
            sender=_sender_choice(
                words, names.keeper, friends, written_out, again, chosen_sender
            ),
            note_label=esc(words.say("note.your_note")),
            draft=esc(draft),
            send=esc(words.say("note.send")),
            h_between=esc(words.say("note.between", name=names.name)),
            token=esc(context.token),
            max=MAX_LETTER_CHARS,
            sent=f'<p class="sent">{esc(just_sent)}</p>' if sent else "",
            ask=_ask(context, said, asking, answered),
            about=_about_choice(
                words, said, pinned, letters.answered_pins(), chosen_pin
            ),
            notes=items or f"<li>{esc(words.say('note.no_notes'))}</li>",
        )
    finally:
        conn.close()
    # The note page never reloads itself, so nothing interrupts typing.
    return in_layout(context, "/note", content, refresh=None)


def render_letters_page(context: PageContext) -> str:
    """The Letters page, for anyone watching: every letter everyone may see (the
    notes that passed, or were let through, and the resident's replies), newest
    first, each with who wrote it, or whom it was to, and when, in real time. It
    says that writing needs an invite, and has no form."""
    conn = connect_read_only(context.database)
    try:
        letters = Letters(conn).latest(NOTES_SHOWN, public=True)
        known = People(conn).known(context.names.keeper)
        board = Board(conn)
        about = {
            letter.about_wish: board.get(letter.about_wish)
            for letter in letters
            if letter.about_wish is not None
        }
        words, names = context.words, context.names
        said = Translated(conn, context.language)
        items = "\n".join(
            _public_letter(words, said, letter, names.name, about, context.clock, known)
            for letter in reversed(letters)
        )
        content = context.templates["letters"].substitute(
            h_letters=esc(words.say("note.between", name=names.name)),
            about=esc(words.say("letters.about", name=names.name)),
            letters=items or f"<li>{esc(words.say('note.no_notes'))}</li>",
        )
    finally:
        conn.close()
    return in_layout(context, "/letters", content, refresh=LETTERS_REFRESH)


def _public_letter(
    words: Words,
    said: Translated,
    letter: Letter,
    name: str,
    about: dict[int, Pin | None],
    clock: Clock,
    known: Mapping[str, str],
) -> str:
    """A letter as anyone watching sees it: who wrote it, or whom the resident wrote
    back to, each by name (the owner too), when, and what it answered on the
    noticeboard, if anything."""
    at = real_time_html(words, real_time(clock, letter.at))
    who = name_of(letter.person, known)
    if letter.direction == "from resident":
        wrote = words.say("note.wrote_back_to", name=name, friend=who)
        return (
            f'<li class="reply">{at} <span class="status">{esc(wrote)}</span>'
            f'<p class="entry">{said.block(letter.text)}</p></li>'
        )
    pin = about.get(letter.about_wish) if letter.about_wish is not None else None
    answering = ""
    if pin is not None:
        answer = esc(words.say("note.answering", pin=said.text(pin.text)))
        answering = f'<p class="about">{answer}</p>'
    sent = esc(words.say("cards.mail.from_friend", friend=who))
    return (
        f'<li>{at} <span class="status">{sent}</span>'
        f'{answering}<p class="entry">{said.block(letter.text)}</p></li>'
    )


def _hide_question(
    context: PageContext, said: Translated, letter: Letter, known: Mapping[str, str]
) -> str:
    """The question whether to take a letter down, for good: what it is, what taking
    it down does (and, for a note the resident answered, that its reply goes too),
    with a form to do it and a way to keep it."""
    words, name = context.words, context.names.name
    if letter.direction == "from resident":
        title = words.say("note.hide_reply", name=name)
    elif letter.person == KEEPER:
        title = words.say("note.hide_yours")
    else:
        title = words.say("note.hide_from", friend=name_of(letter.person, known))
    said_more = [words.say("note.hide_text", name=name)]
    if letter.answered_by is not None:
        said_more.append(words.say("note.hide_reply_too", name=name))
    return (
        '<section class="confirm">\n'
        f"<h2>{esc(title)}</h2>\n"
        f'<p class="entry">{said.block(letter.text)}</p>\n'
        f"<p>{esc(' '.join(said_more))}</p>\n"
        '<form method="post" action="/hide">\n'
        f'<input type="hidden" name="token" value="{esc(context.token)}">\n'
        f'<input type="hidden" name="letter" value="{letter.id}">\n'
        '<div class="answer">'
        f'<button type="submit">{esc(words.say("note.hide_it"))}</button> '
        f'<a href="/note">{esc(words.say("note.keep"))}</a></div>\n'
        "</form>\n"
        "</section>"
    )


def hide_on_page(context: PageContext, letter_id: str) -> list[int]:
    """Take a letter down, for good, at the owner's word on the note page (see
    hiding). Returns the ids of the letters taken down, or none if there is no such
    letter shown."""
    if not letter_id.isdecimal():
        return []
    conn = storage.connect(context.database)
    try:
        return hide_letter(conn, int(letter_id), context.clock.now())
    finally:
        conn.close()


def _refusal(words: Words, reason: str, friend: str, again: datetime) -> str:
    """Why a note could not be left, as HTML: for a friend who has left today's
    notes, who, and the real moment they can write again (`again`)."""
    if reason == "daily_limit":
        return words.html(
            "errors.letter.daily_limit",
            friend=esc(friend),
            most=FRIEND_NOTES_A_DAY,
            when=real_time_html(words, again),
        )
    return esc(words.say(f"errors.letter.{reason}", max=MAX_LETTER_CHARS))


def _ask(
    context: PageContext, said: Translated, craft: Craft | None, answered: bool
) -> str:
    """The resident's ask to learn a craft, if one is waiting, with a form to answer
    it; and word that an answer was given, if one just was."""
    words, name = context.words, context.names.name
    parts = []
    if answered:
        given = esc(words.say("note.answer_given", name=name))
        parts.append(f'<p class="sent">{given}</p>')
    if craft is not None:
        where = context.town_words.where(craft.place)
        named = said.text(craft.name)
        if where:
            like = words.say("note.would_like_at", name=name, craft=named, where=where)
        else:
            like = words.say("note.would_like", name=name, craft=named)
        evidence = said.text(craft.evidence)
        from_its_day = words.say("note.from_its_day", evidence=evidence)
        parts += [
            f"<h2>{esc(words.say('note.asking', name=name))}</h2>",
            f"<p>{esc(like)}</p>",
            f'<p class="entry">{said.block(craft.reason)}</p>',
            f'<p class="evidence">{esc(from_its_day)}</p>',
            '<form method="post" action="/craft" class="answer">',
            f'<input type="hidden" name="token" value="{esc(context.token)}">',
            f'<input type="hidden" name="craft" value="{craft.id}">',
            (
                '<button type="submit" name="answer" value="yes">'
                f"{esc(words.say('note.yes'))}</button>"
            ),
            (
                '<button type="submit" name="answer" value="no">'
                f"{esc(words.say('note.not_now'))}</button>"
            ),
            "</form>",
        ]
    if not parts:
        return ""
    inner = "\n".join(parts)
    return f'<section class="ask">\n{inner}\n</section>'


def answer_craft(context: PageContext, craft: str, answer: str) -> Craft | None:
    """Give the Keeper's answer to the resident's ask to learn a craft. Returns the
    ask, answered, or None if the answer is not one on offer or that ask is no longer
    waiting."""
    if answer not in ANSWERS or not craft.isdecimal():
        return None
    conn = storage.connect(context.database)
    try:
        return Crafts(conn, context.town).answer(
            int(craft), ANSWERS[answer], context.clock.now()
        )
    finally:
        conn.close()


def _about_choice(
    words: Words,
    said: Translated,
    pinned: list[Pin],
    answered: set[int],
    chosen: str = "",
) -> str:
    """A choice of which pin on the noticeboard a note answers, if anything is
    pinned: each choice on a line of its own, its words wrapping however long they
    are, one already answered saying so (`answered`, the ids of those a note has
    been sent about, read yet or not), with the pin whose id is `chosen` already
    chosen, or else just a note."""
    if not pinned:
        return ""
    marked = f' <span class="status">{esc(words.say("note.pin_answered"))}</span>'
    choices = [("", esc(words.say("note.just_a_note")))] + [
        (
            str(pin.id),
            esc(
                words.say(
                    "note.pin_option",
                    kind=words.say(f"cards.board.kinds.{pin.kind}"),
                    text=said.text(pin.text),
                )
            )
            + (marked if pin.id in answered else ""),
        )
        for pin in pinned
    ]
    picked = chosen if chosen in {value for value, _ in choices} else ""
    buttons = "\n".join(
        f'<label><input type="radio" name="about" value="{value}"'
        f"{' checked' if value == picked else ''}> <span>{shown}</span></label>"
        for value, shown in choices
    )
    return (
        '<fieldset class="answering">\n'
        f"<legend>{esc(words.say('note.about'))}</legend>\n"
        f"{buttons}\n</fieldset>"
    )


def _sender_choice(
    words: Words,
    keeper: str,
    friends: list[Person],
    written_out: set[str],
    again: datetime,
    chosen: str = "",
) -> str:
    """A choice of whom a note is from, if any friend may write: the Keeper, or a
    friend whose invite is not revoked, so friends' notes can be tried on this
    machine. A friend who has left today's notes (`written_out`, by id) is shown but
    cannot be chosen, with when they can write again (`again`, a real moment). The
    friend whose id is `chosen` is already chosen, if they may write, or else the
    Keeper."""
    if not friends:
        return ""
    able = {friend.id for friend in friends} - written_out
    picked = chosen if chosen in able else KEEPER
    options = [_option(KEEPER, words.say("note.you", keeper=keeper), picked)]
    for friend in friends:
        if friend.id in written_out:
            shown = words.say(
                "note.written_out", friend=friend.username, when=real_when(words, again)
            )
            options.append(
                f'<option value="{esc(friend.id)}" disabled>{esc(shown)}</option>'
            )
        else:
            options.append(_option(friend.id, friend.username, picked))
    choices = "\n".join(options)
    return (
        f'<label for="from">{esc(words.say("note.from"))}</label>\n'
        f'<select id="from" name="from">\n{choices}\n</select>'
    )


def _option(value: str, shown: str, picked: str) -> str:
    chosen = " selected" if value == picked else ""
    return f'<option value="{esc(value)}"{chosen}>{esc(shown)}</option>'


def _midnights(clock: Clock) -> tuple[datetime, datetime]:
    """The real midnights, the owner's time, that began today and begin tomorrow:
    a friend's notes are counted between them."""
    today = real_clock(clock).now().astimezone().date()
    return (
        datetime.combine(today, time()).astimezone(),
        datetime.combine(today + timedelta(days=1), time()).astimezone(),
    )


def _written_out(
    conn: sqlite3.Connection, clock: Clock, friends: list[Person]
) -> set[str]:
    """The ids of the friends who have left FRIEND_NOTES_A_DAY notes today (letters
    keep the town's time, so midnight is counted from in the town's time)."""
    since = town_at(clock, _midnights(clock)[0])
    letters = Letters(conn)
    return {
        friend.id
        for friend in friends
        if letters.notes_since(friend.id, since) >= FRIEND_NOTES_A_DAY
    }


def leave_note(
    context: PageContext, text: str, about: str = "", sender: str = KEEPER
) -> Letter:
    """Leave a note in the mailbox from `sender` (the Keeper, or a friend by their
    id), answering a pin on the noticeboard if `about` names one. A friend's invite
    must not be revoked, and a friend may leave FRIEND_NOTES_A_DAY notes a real day,
    starting over at midnight, the owner's time. Raises LetterError if it cannot."""
    conn = storage.connect(context.database)
    try:
        if sender != KEEPER:
            _may_write(conn, context.clock, sender)
        about_wish = None
        if about:
            pinned = {str(pin.id): pin.id for pin in Board(conn).pinned()}
            if about not in pinned:
                raise LetterError(
                    "That is no longer on the noticeboard.", reason="unpinned"
                )
            about_wish = pinned[about]
        return Letters(conn).leave(sender, context.clock.now(), text, about_wish)
    finally:
        conn.close()


def _may_write(conn: sqlite3.Connection, clock: Clock, sender: str) -> None:
    """Raise LetterError unless the friend whose id is `sender` may leave a note now:
    their invite is not revoked, and they have left fewer than FRIEND_NOTES_A_DAY
    since midnight, the owner's real time (letters keep the town's time)."""
    friend = People(conn).get(sender)
    if friend is None or friend.revoked_at is not None:
        raise LetterError("No friend with that invite may write.", reason="no_friend")
    if _written_out(conn, clock, [friend]):
        raise LetterError(
            f"{friend.username} has left {FRIEND_NOTES_A_DAY} notes today.",
            reason="daily_limit",
        )


def _note_item(
    words: Words,
    said: Translated,
    letter: Letter,
    name: str,
    about: dict[int, Pin | None],
    clock: Clock,
    known: Mapping[str, str],
) -> str:
    """A note or reply, at the real time it was written, not the town's: the owner
    lives in real time; in the page's language as far as the translations go. A
    friend's note, or a reply to one, names them (`known`, everyone by internal
    key). Each has a link to take it down (see _hide_question)."""
    at = real_time_html(words, real_time(clock, letter.at))
    friend = None if letter.person == KEEPER else name_of(letter.person, known)
    hide = (
        f' <a class="hide" href="/note?hide={letter.id}">'
        f"{esc(words.say('note.hide'))}</a>"
    )
    if letter.direction == "from resident":
        if friend is None:
            wrote = words.say("note.wrote_back", name=name)
        else:
            wrote = words.say("note.wrote_back_to", name=name, friend=friend)
        return (
            f'<li class="reply">{at} '
            f'<span class="status">{esc(wrote)}</span>{hide}'
            f'<p class="entry">{said.block(letter.text)}</p></li>'
        )
    if letter.screening == "waiting":
        status = words.say("note.waiting")
    elif letter.screening == "held":
        status = words.say("note.held", why=letter.screened_why or "")
    elif letter.answered_at:
        status = words.say("note.answered")
    elif letter.read_at:
        read = real_when(words, real_time(clock, letter.read_at))
        status = words.say("note.read", when=read)
    else:
        status = words.say("note.in_the_mailbox")
    if friend is not None:
        status = words.say("note.from_friend", friend=friend, status=status)
    pin = about.get(letter.about_wish) if letter.about_wish is not None else None
    answering = ""
    if pin is not None:
        answer = esc(words.say("note.answering", pin=said.text(pin.text)))
        answering = f'<p class="about">{answer}</p>'
    return (
        f'<li>{at} <span class="status">{esc(status)}</span>{hide}'
        f'{answering}<p class="entry">{said.block(letter.text)}</p></li>'
    )


# --- Serving ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BuiltApp:
    """The app as its build made it: its page, served at each of APP_PAGES, and the
    files it loads, each by the path it is served at, with its content type; and a
    fingerprint of them all, which changes only when a build does (see
    page_version)."""

    page: bytes
    files: Mapping[str, tuple[bytes, str]]
    version: str = ""


def load_built_app(folder: Path = APP_DIR) -> BuiltApp | None:
    """The app as built into `folder`, read now, or None if it is not built. A file
    is served at its path in the folder, and only one of a type in APP_TYPES: any
    other is left out, and said so in the log, as is a link."""
    page = folder / "index.html"
    if not page.is_file():
        return None
    files = {}
    for path in sorted(folder.rglob("*")):
        if path == page or path.is_dir():
            continue
        served = "/" + path.relative_to(folder).as_posix()
        content_type = APP_TYPES.get(path.suffix)
        if path.is_symlink() or not path.is_file() or content_type is None:
            log.warning("The app's build has %s, which is not served.", served)
            continue
        files[served] = (path.read_bytes(), content_type)
    built = page.read_bytes()
    version = page_version(
        built, *(served.encode() + body for served, (body, _) in files.items())
    )
    return BuiltApp(built, files, version)


class PageServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self, context: PageContext, port: int, app: BuiltApp | None = None
    ) -> None:
        super().__init__((HOST, port), _Handler)
        # What it serves has one version, the app's build in it too, so an open
        # page loads itself again after a new build as after any other change.
        if app is not None:
            parts = (context.version.encode(), app.version.encode())
            context = replace(context, version=page_version(*parts))
        self.context = context
        self.app = app


class _Handler(BaseHTTPRequestHandler):
    server: PageServer
    server_version = "hearth"
    sys_version = ""
    # How long a request may take to arrive, in seconds: a client that promises more
    # than it sends would otherwise hold a thread for ever.
    timeout = 10
    # The content security policy of the response being sent, when it is not the
    # usual one (the Town page's).
    _policy: str | None = None

    def end_headers(self) -> None:
        """Every response carries the security headers, error pages too."""
        headers = dict(SECURITY_HEADERS)
        if self._policy is not None:
            headers["Content-Security-Policy"] = self._policy
        for header, value in headers.items():
            self.send_header(header, value)
        super().end_headers()

    def do_GET(self) -> None:
        if not self._host_ok():
            return
        url = urlsplit(self.path)
        context = self._context()
        app = self.server.app
        if context.visitor and url.path in OWNERS_PAGES:
            # The public view has no such page.
            self._refuse(HTTPStatus.NOT_FOUND)
        elif url.path in APP_PAGES:
            if app is None:
                self._refuse(HTTPStatus.SERVICE_UNAVAILABLE, "app_not_built")
            else:
                self._send(app.page, "text/html; charset=utf-8", APP_POLICY)
        elif url.path in APP_DATA:
            make, query = APP_DATA[url.path], parse_qs(url.query)
            self._send_fresh(
                lambda: json.dumps(make(context, query)),
                "application/json",
                "the app's data",
            )
        elif url.path == "/letters":
            self._send_fresh(
                lambda: render_letters_page(context),
                "text/html; charset=utf-8",
                "the page",
            )
        elif url.path == "/note":
            query = parse_qs(url.query)
            self._send_fresh(
                lambda: render_note_page(
                    context,
                    sent=query.get("sent") == ["1"],
                    answered=query.get("answered") == ["1"],
                    chosen_pin=query.get("about", [""])[0],
                    chosen_sender=query.get("from", [""])[0],
                    hiding=query.get("hide", [""])[0],
                    hidden=query.get("hidden") == ["1"],
                ),
                "text/html; charset=utf-8",
                "the page",
            )
        elif url.path == "/friends":
            query = parse_qs(url.query)
            self._send_fresh(
                lambda: render_friends_page(
                    context,
                    search=query.get("q", [""])[0],
                    revoking=query.get("revoke", [""])[0],
                    revoked=query.get("revoked", [""])[0],
                    decided=query.get("decided", [""])[0],
                ),
                "text/html; charset=utf-8",
                "the page",
            )
        elif url.path == "/style.css":
            self._send(context.stylesheet, "text/css; charset=utf-8")
        elif url.path == "/":
            self._send_fresh(
                lambda: render_town_page(context, town_panels(context)),
                "text/html; charset=utf-8",
                "the page",
                TOWN_POLICY,
            )
        elif url.path == "/town":
            # Where the Town page was before it became the home page.
            self._moved_to("/")
        elif url.path == PICKER_PATH:
            self._choose_language(parse_qs(url.query))
        elif url.path == "/town.js":
            self._send(context.script, "text/javascript; charset=utf-8")
        elif url.path == "/panels.js":
            self._send(context.panels_script, "text/javascript; charset=utf-8")
        elif url.path == "/sounds.js":
            self._send(context.sounds_script, "text/javascript; charset=utf-8")
        elif url.path in ("/town/art.json", "/api/town/art"):
            self._send(context.art, "application/json")
        elif url.path in ("/town/map.json", "/api/town/map"):
            self._send(context.town_map, "application/json")
        elif url.path == "/town/state.json":
            self._send_fresh(
                lambda: json.dumps(town_state(context)),
                "application/json",
                "the town's state",
            )
        elif url.path == "/town/panels.json":
            self._send_fresh(
                lambda: json.dumps(town_panels(context)),
                "application/json",
                "the town's panels",
            )
        elif url.path == "/town/cards.json":
            self._send_fresh(
                lambda: json.dumps(town_cards(context)),
                "application/json",
                "the town's cards",
            )
        elif app is not None and url.path in app.files:
            body, content_type = app.files[url.path]
            self._send(body, content_type)
        else:
            self._refuse(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        # Read the body before answering anything: closing a connection with unread
        # data aborts it on some systems, and the sender would never see the answer.
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.close_connection = True
            self._refuse(HTTPStatus.BAD_REQUEST)
            return
        if not 0 <= length <= MAX_BODY_BYTES:
            self._discard(length)
            self._refuse(HTTPStatus.CONTENT_TOO_LARGE, "far_too_long")
            return
        raw = self.rfile.read(length)

        if not self._host_ok():
            return
        path = urlsplit(self.path).path
        # The public view only reads: none of the forms is there.
        visitor = self.server.context.visitor
        if visitor or path not in ("/note", "/craft", "/friends", "/hide"):
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        if self.headers.get("Origin") not in self._own_addresses("http://"):
            self._refuse(HTTPStatus.FORBIDDEN, "elsewhere")
            return
        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("application/x-www-form-urlencoded"):
            self._refuse(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        body = raw.decode("utf-8", errors="replace")
        try:
            fields = parse_qs(body, max_num_fields=5)
        except ValueError:
            self._refuse(HTTPStatus.BAD_REQUEST)
            return
        token = fields.get("token", [""])[0]
        if not hmac.compare_digest(token.encode(), self.server.context.token.encode()):
            self._refuse(HTTPStatus.FORBIDDEN, "expired")
            return
        if path == "/craft":
            try:
                answered = answer_craft(
                    self.server.context,
                    fields.get("craft", [""])[0],
                    fields.get("answer", [""])[0],
                )
            except DATABASE_ERRORS:
                self._unavailable("save the answer")
                return
            if answered is None:
                self._refuse(HTTPStatus.CONFLICT, "ask_gone")
                return
            self._see_other("/note?answered=1")
            return
        if path == "/friends":
            self._friends_form(fields)
            return
        if path == "/hide":
            try:
                hidden = hide_on_page(
                    self.server.context, fields.get("letter", [""])[0]
                )
            except DATABASE_ERRORS:
                self._unavailable("take the letter down")
                return
            if not hidden:
                self._refuse(HTTPStatus.CONFLICT, "letter_gone")
                return
            self._see_other("/note?hidden=1")
            return
        sender = fields.get("from", [KEEPER])[0]
        note, about = fields.get("note", [""])[0], fields.get("about", [""])[0]
        try:
            leave_note(self.server.context, note, about, sender)
        except LetterError as error:
            reason = error.reason
            if reason is None:
                self._refuse(HTTPStatus.BAD_REQUEST)
                return
            # A friend who has written their notes for the day has asked too often.
            status = (
                HTTPStatus.TOO_MANY_REQUESTS
                if reason == "daily_limit"
                else HTTPStatus.BAD_REQUEST
            )
            # The note page again, saying why, with what was written still there.
            context = self._context()
            self._send_fresh(
                lambda: render_note_page(
                    context,
                    chosen_pin=about,
                    chosen_sender=sender,
                    refused=reason,
                    draft=note,
                ),
                "text/html; charset=utf-8",
                "the note page",
                status=status,
            )
            return
        except DATABASE_ERRORS:
            self._unavailable("save the note")
            return
        # Back to the note page, writing as the same friend, so another is easy.
        chosen = "" if sender == KEEPER else f"&from={quote(sender)}"
        self._see_other(f"/note?sent=1{chosen}")

    def _friends_form(self, fields: dict[str, list[str]]) -> None:
        """Do what a form on the Friends page asks, its checks passed: revoke a
        friend's invite, or let a held note through, or throw it away, then send
        the browser back to the page, saying so."""
        action = fields.get("action", [""])[0]
        if action != "revoke" and action not in DECISIONS:
            self._refuse(HTTPStatus.BAD_REQUEST)
            return
        try:
            if action == "revoke":
                revoked = revoke_invite(
                    self.server.context, fields.get("person", [""])[0]
                )
            else:
                decided = decide_note(
                    self.server.context, fields.get("letter", [""])[0], action
                )
        except DATABASE_ERRORS:
            self._unavailable("do what the Friends page asked")
            return
        if action == "revoke":
            if revoked is None:
                self._refuse(HTTPStatus.NOT_FOUND, "no_friend")
                return
            self._see_other(f"/friends?revoked={quote(revoked.id)}")
            return
        if decided is None:
            self._refuse(HTTPStatus.CONFLICT, "note_gone")
            return
        self._see_other(f"/friends?decided={action}")

    def _context(self) -> PageContext:
        """The server's context, in the language this request is to be answered in
        (see _language)."""
        return replace(self.server.context, language=self._language())

    def _language(self) -> str:
        """The language to answer this request in: the picker's choice, or else the
        browser's (see language); English for a request whose headers could not be
        read."""
        headers = getattr(self, "headers", None)
        if headers is None:
            return ENGLISH
        return chosen(headers.get("Cookie"), headers.get("Accept-Language"))

    def _refuse(
        self, status: HTTPStatus, key: str | None = None, **values: object
    ) -> None:
        """Answer that hearth cannot do what was asked, in the reader's language:
        with the wording at "errors.<key>", filled from `values`, or, without a
        key, with what the status itself says (see send_error)."""
        words = self.server.context.wording[self._language()]
        self.send_error(status, words.say(f"errors.{key}", **values) if key else None)

    def send_error(
        self, code: int, message: str | None = None, explain: str | None = None
    ) -> None:
        """Every error page is hearth's own (see error_page), in the reader's
        language: `message`, or, without one, what the status says, from the
        wording if it has a line for it, or else its English name. The server's own
        errors, for a request it could not read, come here too, in English. The
        status line keeps the status's own name: it must be plain ASCII, so the
        message, which may be Japanese, goes only on the page."""
        words = self.server.context.wording[self._language()]
        if message is None:
            key = f"errors.status.{int(code)}"
            message = (
                words.say(key)
                if key in words.entries
                else f"{HTTPStatus(code).phrase}."
            )
        self.log_error("code %d, message %s", code, message)
        self.send_response(code)
        self.send_header("Connection", "close")
        body = b""
        if code >= HTTPStatus.OK and code not in NO_BODY:
            body = error_page(words, int(code), message).encode("utf-8")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if getattr(self, "command", None) != "HEAD" and body:
            self.wfile.write(body)

    def _choose_language(self, query: dict[str, list[str]]) -> None:
        """Keep the language chosen on the picker (see language_cookie), and send
        the browser back to the page it was on, if that is one of hearth's own, or
        else to the Town page."""
        choice = query.get("to", [""])[0]
        if choice not in LANGUAGES:
            self._refuse(HTTPStatus.BAD_REQUEST, "no_language")
            return
        back = query.get("back", [""])[0]
        self._see_other(
            back if back in PAGE_PATHS else "/",
            language_cookie(choice, self.headers.get("Accept-Language")),
        )

    def _unavailable(self, what: str) -> None:
        """Answer that saving, or reading, failed for now (the database was locked or
        could not be opened), so the sender can try again; nothing was saved."""
        log.exception("Could not %s.", what)
        self._refuse(HTTPStatus.SERVICE_UNAVAILABLE, "try_again")

    def _send_fresh(
        self,
        make: Callable[[], str],
        content_type: str,
        what: str,
        policy: str | None = None,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        """Send what `make` makes from the database just now, or, if the database
        cannot be read for the moment, say to try again (see _unavailable). `what`
        says what it was, for the log ("the page"), and `policy` and `status` are as
        for _send."""
        try:
            body = make()
        except sqlite3.Error:
            self._unavailable(f"read the database for {what}")
            return
        self._send(body.encode("utf-8"), content_type, policy, status)

    def _moved_to(self, location: str) -> None:
        """Send the browser on to where a page lives now."""
        self.send_response(HTTPStatus.MOVED_PERMANENTLY)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _see_other(self, location: str, cookie: str | None = None) -> None:
        """Send the browser back to a page after a form, so reloading it does not
        send the form again, or after a choice on the language picker. `cookie`,
        if given, is a Set-Cookie header to send with it."""
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _discard(self, length: int) -> None:
        """Read and throw away an oversized body, up to a limit, then close."""
        remaining = min(max(length, 0), MAX_DISCARD_BYTES)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 64 * 1024))
            if not chunk:
                break
            remaining -= len(chunk)
        self.close_connection = True

    def _host_ok(self) -> bool:
        """Only answer requests addressed to this machine by its own name."""
        if self.headers.get("Host") in self._own_addresses(""):
            return True
        self._refuse(HTTPStatus.MISDIRECTED_REQUEST)
        return False

    def _own_addresses(self, scheme: str) -> set[str]:
        port = self.server.server_port
        return {f"{scheme}{HOST}:{port}", f"{scheme}localhost:{port}"}

    def _send(
        self,
        body: bytes,
        content_type: str,
        policy: str | None = None,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        """Send `body`, under the usual security headers, with `policy` in place of
        the usual content security policy if given, and `status` (a page that says
        why a form was refused is not an OK)."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._policy = policy
        try:
            self.end_headers()
        finally:
            self._policy = None
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        log.debug("page: " + format, *args)


def start_page_server(
    context: PageContext, port: int, app: BuiltApp | None = None
) -> PageServer:
    """Start serving the page in the background, with the `app`, if it is built.
    Call shutdown() to stop it."""
    server = PageServer(context, port, app)
    threading.Thread(target=server.serve_forever, name="page", daemon=True).start()
    return server
