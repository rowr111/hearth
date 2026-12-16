"""The local pages, served only to this machine, and what their forms do.

Every page is the app's (built from the project's app folder; see
docs/tutorials/try-it-locally.md): the Town page, the home page, and Details, Who it
is, Its days, Memories, the note page, Friends, Letters and About (see paths). Its
page is served at their addresses, with the files its build made, by those names
alone, read when hearth starts (see load_built_app); and with them, the data it asks
for (see api), the town's art and map among it, and what it asks hearth to do
(APP_ACTIONS), which answers in JSON, as any refusal at one of its addresses does.
Those pages may run the app's scripts, which may ask hearth itself for data, and show
hearth's own pictures, which are the resident's paintings alone, each served by its
number (see PAINTING); nothing else, and nothing from anywhere else.
While the app is not built, those addresses say how to build it. The only page
hearth makes itself is its error page, which needs no JavaScript and may run none,
with the stylesheet it loads.

The data is read from the database read-only, so watching never affects the
resident. The only things that write are the forms: the note page's (see api.note)
leave a letter in the mailbox, answer the resident's ask to learn a craft, or take a
letter down (see hiding); the Friends page's (see api.friends) revoke a friend's
invite; and the Town page's gift popup (see api.hollow) leaves a gift in the old willow's hollow. The
same come in at the front door, and are done the same way (see frontdoor.queue). Only fixed paths
are served, and no file is ever opened from a name in a request: a painting's picture
is opened by a name made here from its number alone. The language
picker's address keeps a choice of language in a cookie (see language) and sends the
browser back to the page it was on, only ever one of hearth's own.

A second server, on another port, serves the public view, what anyone watching sees
(see PageContext.visitor): the same pages and Letters, but never the note page, the
Friends page, their data or any form, so nothing there writes. The front door is
sent the same, made the same way (see PUBLIC_DATA and frontdoor.sending).

The forms are protected even though only this machine can reach them, because any
website open in a browser here could otherwise send them requests. Each carries a
secret token (it comes in the data of the pages with forms, which no other site can
read), a request must come from this page's own address, and every request's Host
must name this machine, which also stops a site that points its own name at it. The
app sends its forms as JSON, which no other site can send here without hearth's
leave, and hearth never gives it.
"""

import hmac
import html
import json
import logging
import re
import sqlite3
import threading
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass, replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TypeIs
from urllib.parse import parse_qs, urlsplit

from hearth import storage
from hearth.config import HOST, PROJECT_ROOT
from hearth.languages import ENGLISH, LANGUAGES
from hearth.mail.letters import MAX_LETTER_CHARS
from hearth.making.paintings import PICTURE_SUFFIX, PICTURE_TYPE, picture_file
from hearth.site.api.about import about
from hearth.site.api.days import days
from hearth.site.api.details import details
from hearth.site.api.frame import frame, me
from hearth.site.api.friends import friends, invite, new_link, revoke
from hearth.site.api.hollow import leave_gift
from hearth.site.api.letters import letters
from hearth.site.api.memories import memories
from hearth.site.api.note import answer_craft, hide, leave_note, note
from hearth.site.api.shared import Action, Refused, status_words
from hearth.site.api.town import cards, panels
from hearth.site.api.town_state import town_state
from hearth.site.api.who_it_is import who_it_is
from hearth.site.context import PageContext, page_version
from hearth.site.language import PICKER_PATH, chosen, language_cookie
from hearth.site.paths import APP_PAGES, FRIENDS, NOTE, TOWN
from hearth.site.words import Words

# Room for the longest note however it is written: a character can take up to 4
# bytes in UTF-8, and up to 6 once sent as JSON (a control character such as U+0001
# is sent as "\u0001"), so a note can take far more bytes than it has characters.
# Plus room for the rest of the form.
MAX_BODY_BYTES = MAX_LETTER_CHARS * 6 + 4 * 1024
# How much of an oversized request to read and discard so the sender sees the refusal.
MAX_DISCARD_BYTES = 1024 * 1024
# The most fields a form may send.
MAX_FIELDS = 5
# How often, in seconds, a page server looks to see whether it has been told to stop,
# so shutdown() returns within a twentieth of a second, not up to half a second.
STOP_CHECK_SECONDS = 0.05

# The owner's own pages and their data, never served in the public view (see
# PageContext.visitor).
OWNERS_PAGES = frozenset({NOTE, FRIENDS, "/api/note", "/api/friends"})

# What saving a note or an answer, or revoking an invite, can fail with for now: the
# database locked past its busy timeout, or not opening.
DATABASE_ERRORS = (sqlite3.Error, storage.StorageError)

# What hearth makes itself (its error page, and its data) loads nothing but the
# stylesheet: no scripts, no outside requests. Forms may only post back here, and no
# other site may show hearth's pages inside its own. The referrer policy is
# "same-origin", not "no-referrer": under "no-referrer" a browser sends the Origin of
# what a page sends as "null", and the origin check refuses it.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

# The app's pages may also run the app's own scripts, and those may ask hearth itself
# for their data (the town's art, map and state among it), and show its pictures,
# which are the resident's paintings and nothing else (see PAINTING); nothing else, and
# nothing from anywhere else.
APP_POLICY = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "img-src 'self'; form-action 'self'; frame-ancestors 'none'"
)
# Where a painting's picture is served, by its number (see making.works).
PAINTING = re.compile(rf"/paintings/([1-9][0-9]{{0,9}}){re.escape(PICTURE_SUFFIX)}")

# Where the app's build puts it (the pages it shows are paths' APP_PAGES); the
# data it asks for, by path; and the types of file its build makes that are served,
# each with its content type (any other is left out, see load_built_app).
APP_DIR = PROJECT_ROOT / "app" / "dist"
APP_DATA: Mapping[str, Callable[[PageContext, Mapping[str, list[str]]], object]] = {
    "/api/frame": lambda context, _: frame(context),
    # Who is logged in, for the top right corner: at the front door, the door says.
    "/api/me": lambda context, _: me(context),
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
    # The note page, with the question whether to take a letter down, if it asks,
    # and the month of earlier conversations it has open, if any.
    "/api/note": lambda context, query: note(
        context, hiding=query.get("hide", [""])[0], month=query.get("month", [""])[0]
    ),
    # The Friends page, with its search, and the question whether to revoke an
    # invite, if it asks.
    "/api/friends": lambda context, query: friends(
        context,
        search=query.get("q", [""])[0],
        revoking=query.get("revoke", [""])[0],
    ),
    # Letters, with the month of earlier conversations it has open, if any.
    "/api/letters": lambda context, query: letters(
        context, month=query.get("month", [""])[0]
    ),
    "/api/about": lambda context, _: about(context),
}


def _made_at(asked: str) -> Callable[[PageContext], object]:
    """How the app's data asked for at `asked`, a path with its query, if any, is
    made (see APP_DATA), for data made before it is asked for."""
    url = urlsplit(asked)
    make, query = APP_DATA[url.path], parse_qs(url.query)
    return lambda context: make(context, query)


# The public view's data, as the front door is sent it to serve (see
# frontdoor.sending), by the path and query the app asks for it at: what APP_DATA
# makes there in the public view.
PUBLIC_DATA: Mapping[str, Callable[[PageContext], object]] = {
    asked: _made_at(asked)
    for asked in (
        "/api/frame",
        "/api/details",
        "/api/self",
        "/api/days",
        "/api/days?thoughts=1",
        "/api/memories",
        "/api/town",
        "/api/town/state",
        "/api/town/cards",
        "/api/letters",
        "/api/about",
    )
}
# The owner's view's data, as the front door is sent it while the owner is watching
# (see frontdoor.sending): every page's, as the owner's own page makes it, and the
# note page's and the Friends page's, without a search or a question (those the
# front door asks hearth for, see frontdoor.queue).
OWNER_DATA: Mapping[str, Callable[[PageContext], object]] = {
    **PUBLIC_DATA,
    **{asked: _made_at(asked) for asked in ("/api/note", "/api/friends")},
}
# A friend's view's data, as the front door is sent it while they are watching (see
# frontdoor.sending): what of the public view is theirs alone (see
# PageContext.friend), Letters with their form and their notes not yet shown to
# everyone, the town's cards with a way to answer the noticeboard, and the Town
# page's panels with the form to leave a gift; the rest they see as anyone does.
FRIEND_DATA: Mapping[str, Callable[[PageContext], object]] = {
    asked: PUBLIC_DATA[asked]
    for asked in ("/api/town", "/api/town/cards", "/api/letters")
}
# The data the app asks for with a month of earlier letters open
# ("/api/letters?month=2026-11"), of these paths, in any view that has them: as the
# front door is sent it only while someone is looking at it (see frontdoor.sending,
# and the front door's MONTH_PATHS, the same as these).
MONTH_PATHS = frozenset({"/api/letters", "/api/note"})
MONTH_ASKED = re.compile(r"(/api/[a-z]+)\?month=[0-9]{4}-(?:0[1-9]|1[0-2])")


def month_data(
    asked: str, data: Mapping[str, Callable[[PageContext], object]]
) -> Callable[[PageContext], object] | None:
    """How the data asked for at `asked` is made, if it is one of MONTH_PATHS with a
    month of earlier letters open, in a view whose data is `data` (PUBLIC_DATA,
    OWNER_DATA or FRIEND_DATA) and has that path; else None."""
    found = MONTH_ASKED.fullmatch(asked)
    if found is None or found[1] not in MONTH_PATHS or found[1] not in data:
        return None
    return _made_at(asked)


# What the app asks hearth to do, by path, each with what it is, for the log, if
# it cannot be saved: the note page's forms, the Friends page's, and the Town page's
# gift popup's.
APP_ACTIONS: Mapping[str, tuple[Action, str]] = {
    "/api/note": (leave_note, "save the note"),
    "/api/craft": (answer_craft, "save the answer"),
    "/api/hide": (hide, "take the letter down"),
    "/api/revoke": (revoke, "revoke the invite"),
    "/api/gift": (leave_gift, "leave the gift"),
}
# Which of the app's actions a friend may ask at the front door (as its FRIEND_KINDS
# says): leave a note, or a gift in the willow's hollow; and which may come from
# someone the front door does not name (see frontdoor.queue): a gift a friend left
# anonymously, whose giver the front door keeps to itself.
FRIEND_ACTIONS = frozenset({"/api/note", "/api/gift"})
ANONYMOUS_ACTIONS = frozenset({"/api/gift"})
# What the owner asks hearth to do at the front door alone, which makes the links
# (see frontdoor.queue): an invite for someone new, and a new link for a friend who
# lost theirs. Never asked at home, where a link would be no use.
DOOR_ACTIONS: Mapping[str, tuple[Action, str]] = {
    "/api/invite": (invite, "make the invite"),
    "/api/link": (new_link, "make a new link"),
}
APP_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}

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
<p><a href="{town}">{home}</a></p>
</section>
</main>
</body>
</html>
"""
# The answers that carry no page.
NO_BODY = frozenset(
    {HTTPStatus.NO_CONTENT, HTTPStatus.RESET_CONTENT, HTTPStatus.NOT_MODIFIED}
)


def is_form(fields: object) -> TypeIs[dict[str, str]]:
    """Whether `fields` are what one of the app's forms could send: text by name, no
    more than MAX_FIELDS of them."""
    return (
        isinstance(fields, dict)
        and len(fields) <= MAX_FIELDS
        and all(
            isinstance(name, str) and isinstance(value, str)
            for name, value in fields.items()
        )
    )


def esc(text: str) -> str:
    """Text made safe to put in the error page."""
    return html.escape(text, quote=True)


def error_page(words: Words, code: int, message: str) -> str:
    """The error page in `words` for an error numbered `code`, saying `message`."""
    return ERROR_PAGE.format(
        lang=words.language,
        title=esc(words.say("errors.title")),
        message=esc(message),
        code=esc(words.say("errors.code", code=code)),
        home=esc(words.say("errors.home")),
        town=TOWN,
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


def served_version(context: PageContext, app: BuiltApp | None) -> str:
    """The version of what is served from `context` with the `app`, if it is built:
    the context's, with the app's build in it (see page_version)."""
    if app is None:
        return context.version
    return page_version(context.version.encode(), app.version.encode())


class PageServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self, context: PageContext, port: int, app: BuiltApp | None = None
    ) -> None:
        super().__init__((HOST, port), _Handler)
        # What it serves has one version, the app's build in it too, so an open
        # page loads itself again after a new build as after any other change.
        self.context = replace(context, version=served_version(context, app))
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
        elif url.path == "/style.css":
            self._send(context.stylesheet, "text/css; charset=utf-8")
        elif url.path == "/town":
            # Where the Town page was before it became the home page.
            self._moved_to(TOWN)
        elif url.path == PICKER_PATH:
            self._choose_language(parse_qs(url.query))
        elif url.path == "/api/town/art":
            self._send(context.art, "application/json")
        elif url.path == "/api/town/map":
            self._send(context.town_map, "application/json")
        elif painting := PAINTING.fullmatch(url.path):
            self._send_painting(context, int(painting[1]))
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
        if visitor or path not in APP_ACTIONS:
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        if self.headers.get("Origin") not in self._own_addresses("http://"):
            self._refuse(HTTPStatus.FORBIDDEN, "elsewhere")
            return
        fields = self._fields(raw)
        if fields is None:
            return
        token = fields.get("token", "")
        if not hmac.compare_digest(token.encode(), self.server.context.token.encode()):
            self._refuse(HTTPStatus.FORBIDDEN, "expired")
            return
        act, what = APP_ACTIONS[path]
        try:
            with closing(storage.connect(self.server.context.database)) as conn:
                done = act(self._context(), conn, fields)
        except Refused as refused:
            self._send_json(refused.body(), refused.status)
            return
        except DATABASE_ERRORS:
            self._unavailable(what)
            return
        self._send_json(done)

    def _fields(self, raw: bytes) -> dict[str, str] | None:
        """The fields a form sent, by name, as the app sends them: a JSON object of
        text, no more than MAX_FIELDS of them; or None, having refused what could
        not be read."""
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            self._refuse(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return None
        fields: object = None
        try:
            fields = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            pass
        if not is_form(fields):
            self._refuse(HTTPStatus.BAD_REQUEST)
            return None
        return fields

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
            message = status_words(words, code)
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
            back if back in APP_PAGES else TOWN,
            language_cookie(choice, self.headers.get("Accept-Language")),
        )

    def _unavailable(self, what: str) -> None:
        """Answer that saving, or reading, failed for now (the database was locked or
        could not be opened), so the sender can try again; nothing was saved."""
        log.exception("Could not %s.", what)
        self._refuse(HTTPStatus.SERVICE_UNAVAILABLE, "try_again")

    def _send_fresh(
        self, make: Callable[[], str], content_type: str, what: str
    ) -> None:
        """Send what `make` makes from the database just now, or, if the database
        cannot be read for the moment, say to try again (see _unavailable). `what`
        says what it was, for the log ("the app's data")."""
        try:
            body = make()
        except sqlite3.Error:
            self._unavailable(f"read the database for {what}")
            return
        self._send(body.encode("utf-8"), content_type)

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
        """Send the browser back to a page after a choice on the language picker.
        `cookie`, if given, is a Set-Cookie header to send with it."""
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

    def _send_painting(self, context: PageContext, number: int) -> None:
        """The picture of the painting `number`, as it was kept, or not found. The
        file's name is made here from the number alone."""
        if context.paintings_folder is None:
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        try:
            picture = picture_file(context.paintings_folder, number).read_bytes()
        except OSError:
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        self._send(picture, PICTURE_TYPE)

    def _send(
        self,
        body: bytes,
        content_type: str,
        policy: str | None = None,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        """Send `body`, under the usual security headers, with `policy` in place of
        the usual content security policy if given, and `status` (what says why a
        form was refused is not an OK)."""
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
    threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": STOP_CHECK_SECONDS},
        name="page",
        daemon=True,
    ).start()
    return server
