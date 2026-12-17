"""The local pages, served only to this machine, and what their forms do.

Every page is the app's, served with its build's files, its data (read-only, so
watching never affects the resident), a painting's picture or a tune's notes by
number, and what it asks hearth to do. Only fixed paths are served; no file is
opened from a name in a request. Until the app is built, its pages say how to
build it.

A second server serves the public view: the same pages, without the owner's pages,
their data or any form. The front door is sent the same.

Though only this machine can reach the forms, any website open here could send
them requests: so each carries a secret token, must come from this page's own
address and name this machine as its Host, and is sent as JSON, which no other site
can send here.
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
from hearth.making.works import Works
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
from hearth.site.api.tunes import tune_notes
from hearth.site.api.who_it_is import who_it_is
from hearth.site.api.writing import writing
from hearth.site.context import PageContext, page_version, read_only
from hearth.site.language import PICKER_PATH, chosen, language_cookie
from hearth.site.paths import APP_PAGES, FRIENDS, NOTE, TOWN
from hearth.site.words import Words

# Room for the longest note: a character can take up to 6 bytes as JSON ("\u0001"),
# plus the rest of the form.
MAX_BODY_BYTES = MAX_LETTER_CHARS * 6 + 4 * 1024
# How much of an oversized request is read, so the sender sees the refusal.
MAX_DISCARD_BYTES = 1024 * 1024
# The most fields a form may send.
MAX_FIELDS = 5
# How often a page server checks whether to stop, in seconds.
STOP_CHECK_SECONDS = 0.05

# The owner's own pages and their data, never served in the public view.
OWNERS_PAGES = frozenset({NOTE, FRIENDS, "/api/note", "/api/friends"})

# What a form can fail with for now: the database locked, or not opening.
DATABASE_ERRORS = (sqlite3.Error, storage.StorageError)

# What hearth makes itself loads nothing but the stylesheet. "same-origin", not
# "no-referrer": under that a browser sends the Origin as "null", which the origin
# check refuses.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

# The app's pages may also run its scripts, ask hearth for data and show pictures,
# all from here alone.
APP_POLICY = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "img-src 'self'; form-action 'self'; frame-ancestors 'none'"
)
# Where a painting's picture is served, by its number, and a tune's notes.
PAINTING = re.compile(rf"/paintings/([1-9][0-9]{{0,9}}){re.escape(PICTURE_SUFFIX)}")
TUNE = re.compile(r"/tunes/([1-9][0-9]{0,9})\.json")

# Where the app's build is; the data it asks for, by path; and the types of its
# files that are served.
APP_DIR = PROJECT_ROOT / "app" / "dist"
APP_DATA: Mapping[str, Callable[[PageContext, Mapping[str, list[str]]], object]] = {
    "/api/frame": lambda context, _: frame(context),
    # Who is logged in; at the front door, the door says.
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
    # A piece of its writing, whole, by its number, when it is opened.
    "/api/writing": lambda context, query: writing(context, query.get("work", [""])[0]),
    # The note page, with any question it asks and the month it has open.
    "/api/note": lambda context, query: note(
        context, hiding=query.get("hide", [""])[0], month=query.get("month", [""])[0]
    ),
    # The Friends page, with its search and any question it asks.
    "/api/friends": lambda context, query: friends(
        context,
        search=query.get("q", [""])[0],
        revoking=query.get("revoke", [""])[0],
    ),
    # Letters, with the month it has open.
    "/api/letters": lambda context, query: letters(
        context, month=query.get("month", [""])[0]
    ),
    "/api/about": lambda context, _: about(context),
}


def _made_at(asked: str) -> Callable[[PageContext], object]:
    """How the app's data asked for at `asked`, a path with its query, if any, is
    made, for data made before it is asked for."""
    url = urlsplit(asked)
    make, query = APP_DATA[url.path], parse_qs(url.query)
    return lambda context: make(context, query)


# Each view's data, as the front door is sent it: the public view's; the owner's,
# while watching (without a search or a question, which the front door asks hearth
# for); and a friend's, while watching, what of the public view is theirs alone.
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
OWNER_DATA: Mapping[str, Callable[[PageContext], object]] = {
    **PUBLIC_DATA,
    **{asked: _made_at(asked) for asked in ("/api/note", "/api/friends")},
}
FRIEND_DATA: Mapping[str, Callable[[PageContext], object]] = {
    asked: PUBLIC_DATA[asked]
    for asked in ("/api/town", "/api/town/cards", "/api/letters")
}


@dataclass(frozen=True)
class AskedData:
    """Data asked for with something open: the page a view must have for it, the
    question it is asked with, and what may answer it."""

    page: str
    question: str
    answers: re.Pattern[str]


MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
WORK_NUMBER = re.compile(r"[1-9][0-9]{0,9}")
# By path ("/api/letters?month=2026-11", "/api/writing?work=12"). The front door
# is sent it only while someone looks at it (its ASKED_DATA match these).
ASKED_DATA: Mapping[str, AskedData] = {
    "/api/letters": AskedData("/api/letters", "month", MONTH),
    "/api/note": AskedData("/api/note", "month", MONTH),
    "/api/writing": AskedData("/api/town/cards", "work", WORK_NUMBER),
}


def asked_data(
    asked: str, data: Mapping[str, Callable[[PageContext], object]]
) -> Callable[[PageContext], object] | None:
    """How the data `asked` is made, if it is one of ASKED_DATA's and `data` (a
    view's) has its page; else None."""
    path, _, query = asked.partition("?")
    question, _, answer = query.partition("=")
    found = ASKED_DATA.get(path)
    if (
        found is None
        or found.page not in data
        or question != found.question
        or found.answers.fullmatch(answer) is None
    ):
        return None
    return _made_at(asked)


# What the app asks hearth to do, by path, each with what it is for the log.
APP_ACTIONS: Mapping[str, tuple[Action, str]] = {
    "/api/note": (leave_note, "save the note"),
    "/api/craft": (answer_craft, "save the answer"),
    "/api/hide": (hide, "take the letter down"),
    "/api/revoke": (revoke, "revoke the invite"),
    "/api/gift": (leave_gift, "leave the gift"),
}
# What a friend may ask at the front door (as its FRIEND_KINDS), and what may come
# unnamed: a gift left anonymously.
FRIEND_ACTIONS = frozenset({"/api/note", "/api/gift"})
ANONYMOUS_ACTIONS = frozenset({"/api/gift"})
# What the owner asks at the front door alone, which makes links.
DOOR_ACTIONS: Mapping[str, tuple[Action, str]] = {
    "/api/invite": (invite, "make the invite"),
    "/api/link": (new_link, "make a new link"),
}
APP_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}

log = logging.getLogger(__name__)

# Every error page: what went wrong, its number, and a link back to the town.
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
    """Whether `fields` could be a form: MAX_FIELDS texts by name at most."""
    return (
        isinstance(fields, dict)
        and len(fields) <= MAX_FIELDS
        and all(
            isinstance(name, str) and isinstance(value, str)
            for name, value in fields.items()
        )
    )


def as_json(data: object) -> str:
    """`data` as JSON, each character as itself, so Japanese takes half the room; a
    lone surrogate, which UTF-8 cannot hold, as "?"."""
    text = json.dumps(data, ensure_ascii=False)
    return text.encode("utf-8", "replace").decode("utf-8")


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
    """The app as built: its page, its files by path with their types, and a
    fingerprint that changes only with a build."""

    page: bytes
    files: Mapping[str, tuple[bytes, str]]
    version: str = ""


def load_built_app(folder: Path = APP_DIR) -> BuiltApp | None:
    """The app built into `folder`, or None if it is not built. Only files of
    APP_TYPES are served; any other, or a link, is left out and logged."""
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


def served(context: PageContext, app: BuiltApp | None) -> PageContext:
    """The context as its pages are served: its version with the app's build in it."""
    if app is None:
        return context
    assets = context.assets
    version = page_version(assets.version.encode(), app.version.encode())
    return replace(context, assets=replace(assets, version=version))


class PageServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self, context: PageContext, port: int, app: BuiltApp | None = None
    ) -> None:
        super().__init__((HOST, port), _Handler)
        # One version, the build in it, so an open page reloads after a new build.
        self.context = served(context, app)
        self.app = app


class _Handler(BaseHTTPRequestHandler):
    server: PageServer
    server_version = "hearth"
    sys_version = ""
    # How long a request may take to arrive, so none holds a thread for ever.
    timeout = 10
    # The response's content security policy, when not the usual one.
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
                lambda: as_json(make(context, query)),
                "application/json",
                "the app's data",
            )
        elif url.path == "/style.css":
            self._send(context.assets.stylesheet, "text/css; charset=utf-8")
        elif url.path == "/town":
            # Where the Town page was before it became the home page.
            self._moved_to(TOWN)
        elif url.path == PICKER_PATH:
            self._choose_language(parse_qs(url.query))
        elif url.path == "/api/town/art":
            self._send(context.assets.art, "application/json")
        elif url.path == "/api/town/map":
            self._send(context.assets.town_map, "application/json")
        elif painting := PAINTING.fullmatch(url.path):
            self._send_painting(context, int(painting[1]))
        elif tune := TUNE.fullmatch(url.path):
            self._send_tune(context, int(tune[1]))
        elif app is not None and url.path in app.files:
            body, content_type = app.files[url.path]
            self._send(body, content_type)
        else:
            self._refuse(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        # Read the body first: closing with unread data can abort the connection, and
        # the sender would never see the answer.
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
        """The fields a form sent as JSON, or None, having refused it."""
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
        """The server's context, in this request's language."""
        return replace(self.server.context, language=self._language())

    def _language(self) -> str:
        """The picker's language, or else the browser's; English if the headers
        could not be read."""
        headers = getattr(self, "headers", None)
        if headers is None:
            return ENGLISH
        return chosen(headers.get("Cookie"), headers.get("Accept-Language"))

    def _refuse(
        self, status: HTTPStatus, key: str | None = None, **values: object
    ) -> None:
        """Refuse with the wording at "errors.<key>", or else what the status says."""
        words = self.server.context.assets.wording[self._language()]
        self.send_error(status, words.say(f"errors.{key}", **values) if key else None)

    def send_error(
        self, code: int, message: str | None = None, explain: str | None = None
    ) -> None:
        """Every error is hearth's own page, in the reader's language, or JSON under
        /api/. The status line keeps its English name, as it must be ASCII."""
        words = self.server.context.assets.wording[self._language()]
        if message is None:
            message = status_words(words, code)
        self.log_error("code %d, message %s", code, message)
        self.send_response(code)
        self.send_header("Connection", "close")
        body = b""
        if code >= HTTPStatus.OK and code not in NO_BODY:
            if urlsplit(getattr(self, "path", "")).path.startswith("/api/"):
                body = as_json({"refused": [message]}).encode("utf-8")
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
        """Keep the picker's choice, and send the browser back to hearth's page it
        was on, or else the Town page."""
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
        """Answer that the database failed for now, so the sender can try again."""
        log.exception("Could not %s.", what)
        self._refuse(HTTPStatus.SERVICE_UNAVAILABLE, "try_again")

    def _send_fresh(
        self, make: Callable[[], str], content_type: str, what: str
    ) -> None:
        """Send what `make` makes, or say to try again if the database cannot be
        read; `what` names it for the log."""
        try:
            body = make()
        except sqlite3.Error:
            self._unavailable(f"read the database for {what}")
            return
        self._send(body.encode("utf-8"), content_type)

    def _send_json(self, data: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        """Send `data` as JSON: what hearth says to what the app asked it to do."""
        self._send(as_json(data).encode("utf-8"), "application/json", status=status)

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
        """The picture of the painting `number`, or not found."""
        if context.paintings_folder is None:
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        try:
            picture = picture_file(context.paintings_folder, number).read_bytes()
        except OSError:
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        self._send(picture, PICTURE_TYPE)

    def _send_tune(self, context: PageContext, number: int) -> None:
        """The notes of the tune `number`, as the player plays them, or not found."""
        try:
            with read_only(context) as conn:
                notes = tune_notes(Works(conn), number)
        except sqlite3.Error:
            self._unavailable("read the database for a tune")
            return
        if notes is None:
            self._refuse(HTTPStatus.NOT_FOUND)
            return
        self._send(as_json(notes).encode("utf-8"), "application/json")

    def _send(
        self,
        body: bytes,
        content_type: str,
        policy: str | None = None,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        """Send `body`, with `policy` as its content security policy if given."""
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
    """Serve the pages in the background. Call shutdown() to stop."""
    server = PageServer(context, port, app)
    threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": STOP_CHECK_SECONDS},
        name="page",
        daemon=True,
    ).start()
    return server
