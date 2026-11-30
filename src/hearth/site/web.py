"""The local pages, served only to this machine, and what their forms do.

The pages read the database read-only, so watching never affects the resident. The
only things that write are the forms: the note page's (see api.note) leave a letter
in the mailbox, answer the resident's ask to learn a craft, or take a letter down
(see hiding); the Friends page's (see friends) revoke a friend's invite, or let a
note held for the owner through, or throw it away. Only fixed paths are served (the
Letters page, the Friends page, the stylesheet, and the app's, below), and no file is
ever opened from a name in a request. The language picker's address keeps a choice
of language in a cookie (see language) and sends the browser back to the page it was
on, only ever one of hearth's own. Every value is escaped. None of the pages made
here needs JavaScript, and none may run any.

The app (built from the project's app folder; see the README) shows the Town page,
the home page, and Details, Who it is, Its days, Memories and the note page
(APP_PAGES): its page is served at their addresses, with the files its build made,
by those names alone, read when hearth starts (see load_built_app), the data it asks
for (see api), the town's art and map among it, and what it asks hearth to do
(APP_ACTIONS), which answers in JSON, as any refusal at one of its addresses does.
Those pages may run the app's scripts, which may ask hearth itself for data; nothing
else, and nothing from anywhere else. While the app is not built, those addresses
say how to build it.

A second server, on another port, serves the public view, what anyone watching sees
(see PageContext.visitor): the same pages and Letters, but never the note page, the
Friends page, their data or any form, so nothing there writes.

The forms are protected even though only this machine can reach them, because any
website open in a browser here could otherwise send them requests. Each form carries a
secret token (the app's comes in the note page's data, which no other site can
read), a request must come from this page's own address, and every request's Host
must name this machine, which also stops a site that points its own name at it. The
app sends its forms as JSON, which no other site can send here without hearth's
leave, and hearth never gives it.
"""

import hmac
import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.mail.board import Board, Pin
from hearth.mail.letters import MAX_LETTER_CHARS, Letter, Letters
from hearth.mail.people import People, name_of
from hearth.site.api.days import days
from hearth.site.api.details import details
from hearth.site.api.frame import frame
from hearth.site.api.memories import memories
from hearth.site.api.note import NOTES_SHOWN, answer_craft, hide, leave_note, note
from hearth.site.api.shared import Action, Refused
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
)
from hearth.site.translated import Translated
from hearth.site.when import real_time_html
from hearth.site.words import Words
from hearth.town.clock import Clock, real_time

HOST = "127.0.0.1"
# How often the Letters page reloads itself, in seconds: it has no form to interrupt.
LETTERS_REFRESH = 30
# Room for the longest note however it is written: a character can take up to 4
# bytes in UTF-8, and a browser sends each byte of a form as 3 ("%E3"), so a note of
# Japanese takes far more bytes than one of English. Plus room for the rest of the
# form.
MAX_BODY_BYTES = MAX_LETTER_CHARS * 4 * 3 + 4 * 1024
# How much of an oversized request to read and discard so the sender sees the refusal.
MAX_DISCARD_BYTES = 1024 * 1024
# The most fields a form may send.
MAX_FIELDS = 5

# The owner's own pages and their data, never served in the public view (see
# PageContext.visitor).
OWNERS_PAGES = frozenset({"/note", "/friends", "/api/note"})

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

# The app's pages may also run the app's own scripts, and those may ask hearth itself
# for their data (the town's art, map and state among it); nothing else, and nothing
# from anywhere else.
APP_POLICY = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)

# Where the app's build puts it; the pages it shows; the data it asks for, by
# path; and the types of file its build makes that are served, each with its
# content type (any other is left out, see load_built_app).
APP_DIR = PROJECT_ROOT / "app" / "dist"
APP_PAGES = frozenset({"/", "/details", "/self", "/days", "/memories", "/note"})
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
    # The note page, with the question whether to take a letter down, if it asks.
    "/api/note": lambda context, query: note(
        context, hiding=query.get("hide", [""])[0]
    ),
}
# What the app asks hearth to do, by path, each with what it is, for the log, if
# it cannot be saved: the note page's forms.
APP_ACTIONS: Mapping[str, tuple[Action, str]] = {
    "/api/note": (leave_note, "save the note"),
    "/api/craft": (answer_craft, "save the answer"),
    "/api/hide": (hide, "take the letter down"),
}
# The Friends page's form, still sent as a form.
FRIENDS_FORM = "/friends"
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
    # usual one (the app's).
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
        elif url.path == "/town":
            # Where the Town page was before it became the home page.
            self._moved_to("/")
        elif url.path == PICKER_PATH:
            self._choose_language(parse_qs(url.query))
        elif url.path == "/api/town/art":
            self._send(context.art, "application/json")
        elif url.path == "/api/town/map":
            self._send(context.town_map, "application/json")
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
        if visitor or (path not in APP_ACTIONS and path != FRIENDS_FORM):
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        if self.headers.get("Origin") not in self._own_addresses("http://"):
            self._refuse(HTTPStatus.FORBIDDEN, "elsewhere")
            return
        fields = self._fields(raw, as_json=path in APP_ACTIONS)
        if fields is None:
            return
        token = fields.get("token", "")
        if not hmac.compare_digest(token.encode(), self.server.context.token.encode()):
            self._refuse(HTTPStatus.FORBIDDEN, "expired")
            return
        if path == FRIENDS_FORM:
            self._friends_form(fields)
            return
        act, what = APP_ACTIONS[path]
        try:
            done = act(self._context(), fields)
        except Refused as refused:
            self._send_json({"refused": refused.said}, refused.status)
            return
        except DATABASE_ERRORS:
            self._unavailable(what)
            return
        self._send_json(done)

    def _fields(self, raw: bytes, as_json: bool) -> dict[str, str] | None:
        """The fields a form sent, by name: the app's sent as a JSON object of text
        (`as_json`), the Friends page's as a form sends them, no more than
        MAX_FIELDS of them; or None, having refused what could not be read."""
        expected = (
            "application/json" if as_json else "application/x-www-form-urlencoded"
        )
        if not self.headers.get("Content-Type", "").startswith(expected):
            self._refuse(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return None
        body = raw.decode("utf-8", errors="replace")
        fields: object = None
        try:
            if as_json:
                fields = json.loads(body)
            else:
                sent = parse_qs(body, max_num_fields=MAX_FIELDS)
                fields = {name: values[0] for name, values in sent.items()}
        except ValueError:
            pass
        if not (
            isinstance(fields, dict)
            and len(fields) <= MAX_FIELDS
            and all(isinstance(value, str) for value in fields.values())
        ):
            self._refuse(HTTPStatus.BAD_REQUEST)
            return None
        return fields

    def _friends_form(self, fields: Mapping[str, str]) -> None:
        """Do what a form on the Friends page asks, its checks passed: revoke a
        friend's invite, or let a held note through, or throw it away, then send
        the browser back to the page, saying so."""
        action = fields.get("action", "")
        if action != "revoke" and action not in DECISIONS:
            self._refuse(HTTPStatus.BAD_REQUEST)
            return
        try:
            if action == "revoke":
                revoked = revoke_invite(self.server.context, fields.get("person", ""))
            else:
                decided = decide_note(
                    self.server.context, fields.get("letter", ""), action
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
        wording if it has a line for it, or else its English name. At one of the
        app's addresses (under /api/), it is said in JSON instead, as the app reads
        why hearth refused (see Refused). The server's own errors, for a request it
        could not read, come here too, in English. The status line keeps the
        status's own name: it must be plain ASCII, so the message, which may be
        Japanese, goes only on the page."""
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
            if urlsplit(getattr(self, "path", "")).path.startswith("/api/"):
                body = json.dumps({"refused": [message]}).encode("utf-8")
                content_type = "application/json"
            else:
                body = error_page(words, int(code), message).encode("utf-8")
                content_type = "text/html; charset=utf-8"
            self.send_header("Content-Type", content_type)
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

    def _send_json(self, data: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        """Send `data` as JSON: what hearth says to what the app asked it to do."""
        self._send(json.dumps(data).encode("utf-8"), "application/json", status=status)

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
