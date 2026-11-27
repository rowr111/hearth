"""The local page: a view of the resident's world, served only to this machine.

The main page reads the database read-only, so watching never affects the resident:
showing a memory here does not count as recalling it. The one thing that writes is the
note form, which leaves a letter in the mailbox. Only fixed paths are served (the main
page, the note page and the stylesheet), and no file is ever opened from a name in a
request. Every value is escaped. No page needs JavaScript: the main page reloads
itself every few seconds.

The note form is protected even though only this machine can reach it, because any
website open in a browser here could otherwise send it requests. Each form carries a
secret token, a request must come from this page's own address, and every request's
Host must name this machine, which also stops a site that points its own name at it.
"""

import hmac
import html
import json
import logging
import secrets
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import parse_qs, urlsplit

from hearth import storage
from hearth.board import Board, Pin
from hearth.clock import Clock, to_local
from hearth.config import PROJECT_ROOT
from hearth.diary import Diary
from hearth.identity import Identity
from hearth.letters import KEEPER, MAX_LETTER_CHARS, Letter, LetterError, Letters
from hearth.loop import load_state
from hearth.memory import LOOKBACK, strength_now, when_text
from hearth.storage import db_time, parse_db_time
from hearth.world import Town, World

HOST = "127.0.0.1"
WEB_DIR = PROJECT_ROOT / "web"
REFRESH_SECONDS = 2
FEED_LIMIT = 40
MEMORY_LIMIT = 10
NOTES_SHOWN = 10
# Room for the longest note however it is written: a character can take up to 4
# bytes in UTF-8, and a browser sends each byte of a form as 3 ("%E3"), so a note of
# Japanese takes far more bytes than one of English. Plus room for the rest of the
# form.
MAX_BODY_BYTES = MAX_LETTER_CHARS * 4 * 3 + 4 * 1024
# How much of an oversized request to read and discard so the sender sees the refusal.
MAX_DISCARD_BYTES = 1024 * 1024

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

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PageContext:
    database: Path
    town: Town
    resident: Identity
    clock: Clock
    speed: float
    template: Template
    note_template: Template
    stylesheet: bytes
    token: str
    diary: Diary | None = None


def load_page_context(
    database: Path,
    town: Town,
    resident: Identity,
    clock: Clock,
    speed: float = 1.0,
    diary: Diary | None = None,
) -> PageContext:
    """Everything the pages need. The note form's secret token is new each run."""
    return PageContext(
        database=database,
        town=town,
        resident=resident,
        clock=clock,
        speed=speed,
        template=Template((WEB_DIR / "page.html").read_text(encoding="utf-8")),
        note_template=Template((WEB_DIR / "note.html").read_text(encoding="utf-8")),
        stylesheet=(WEB_DIR / "style.css").read_bytes(),
        token=secrets.token_urlsafe(32),
        diary=diary,
    )


def render_page(context: PageContext) -> str:
    conn = _connect_read_only(context.database)
    try:
        return _render(context, conn)
    finally:
        conn.close()


def _render(context: PageContext, conn: sqlite3.Connection) -> str:
    now = context.clock.now()
    name = context.resident.name
    world_state, needs = load_state(conn, context.town)

    if world_state is None or needs is None:
        observation = f"{name} is just waking up."
        feelings = ""
    else:
        world = World(context.town, context.clock, world_state, context.speed)
        observation = world.observe().render()
        feelings = needs.describe()

    return context.template.substitute(
        name=_e(name),
        species=_e(context.resident.species),
        refresh=REFRESH_SECONDS,
        observation=_e(observation),
        feelings=_e(feelings),
        thought=_thought(conn),
        feed=_feed(conn) or "<li>Nothing yet.</li>",
        memories=_memories(conn, now) or "<li>No memories yet.</li>",
        diary=_diary(context, now) or "<p>Nothing written today yet.</p>",
        board=_board(conn) or "<li>Nothing pinned yet.</li>",
        updated=_e(f"{to_local(now):%H:%M:%S}"),
    )


def _board(conn: sqlite3.Connection) -> str:
    return "\n".join(
        f'<li><span class="kind kind-{_e(pin.kind)}">{_e(pin.kind)}</span> '
        f"{_e(pin.text)}"
        f"{' <span class="status">answered</span>' if pin.answered_at else ''}</li>"
        for pin in Board(conn).pinned()
    )


def _diary(context: PageContext, now: datetime) -> str:
    if context.diary is None:
        return ""
    entries = context.diary.entries_on(to_local(now).date())
    return "\n".join(
        f'<article><time>{entry.at:%H:%M}</time><p class="entry">{_e(entry.text)}</p>'
        "</article>"
        for entry in reversed(entries)
    )


def _thought(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM state WHERE name = 'decision'").fetchone()
    if row is None:
        return "<p>Nothing yet.</p>"
    decision = json.loads(row["value"])
    at = to_local(parse_db_time(decision["at"]))
    return (
        f"<p><time>{at:%H:%M}</time> {_e(decision['consider'])}</p>"
        f"<p>{_e(decision['because'])}</p>"
    )


def _feed(conn: sqlite3.Connection) -> str:
    rows = conn.execute(
        "SELECT at, kind, text FROM feed ORDER BY id DESC LIMIT ?", (FEED_LIMIT,)
    ).fetchall()
    items = []
    for row in rows:
        at = to_local(parse_db_time(row["at"]))
        kind = _e(row["kind"])
        items.append(
            f'<li><time>{at:%H:%M}</time> <span class="kind kind-{kind}">{kind}</span> '
            f"{_e(row['text'])}</li>"
        )
    return "\n".join(items)


def _memories(conn: sqlite3.Connection, now: datetime) -> str:
    rows = conn.execute(
        "SELECT at, text, strength, touched_at FROM memories WHERE touched_at >= ?",
        (db_time(now - LOOKBACK),),
    ).fetchall()
    current = sorted(
        (
            (strength_now(row["strength"], parse_db_time(row["touched_at"]), now), row)
            for row in rows
        ),
        key=lambda pair: pair[0],
        reverse=True,
    )[:MEMORY_LIMIT]
    return "\n".join(
        f'<li><span class="strength">{strength:.2f}</span> '
        f"{_e(when_text(parse_db_time(row['at']), now))}: {_e(row['text'])}</li>"
        for strength, row in current
    )


def render_note_page(context: PageContext, sent: bool = False) -> str:
    conn = _connect_read_only(context.database)
    try:
        notes = Letters(conn).recent(KEEPER, NOTES_SHOWN)
        board = Board(conn)
        pinned = board.pinned()
        about = {
            letter.about_wish: board.get(letter.about_wish)
            for letter in notes
            if letter.about_wish is not None
        }
    finally:
        conn.close()
    name = context.resident.name
    items = "\n".join(_note_item(letter, name, about) for letter in reversed(notes))
    return context.note_template.substitute(
        name=_e(context.resident.name),
        keeper=_e(context.resident.keeper),
        token=_e(context.token),
        max=MAX_LETTER_CHARS,
        sent='<p class="sent">Your note is in the mailbox.</p>' if sent else "",
        about=_about_choice(pinned),
        notes=items or "<li>No notes yet.</li>",
    )


def _about_choice(pinned: list[Pin]) -> str:
    """A choice of which pin on the noticeboard a note answers, if anything is pinned."""
    if not pinned:
        return ""
    options = "\n".join(
        f'<option value="{pin.id}">({_e(pin.kind)}) {_e(pin.text)}</option>'
        for pin in pinned
    )
    return (
        '<label for="about">Answering something on the noticeboard?</label>\n'
        '<select id="about" name="about">\n'
        '<option value="">No, just a note</option>\n'
        f"{options}\n</select>"
    )


def leave_note(context: PageContext, text: str, about: str = "") -> Letter:
    """Leave a note from the Keeper in the mailbox, answering a pin on the noticeboard
    if `about` names one. Raises LetterError if it cannot."""
    conn = storage.connect(context.database)
    try:
        about_wish = None
        if about:
            pinned = {str(pin.id): pin.id for pin in Board(conn).pinned()}
            if about not in pinned:
                raise LetterError("That is no longer on the noticeboard.")
            about_wish = pinned[about]
        return Letters(conn).leave(KEEPER, context.clock.now(), text, about_wish)
    finally:
        conn.close()


def _note_item(letter: Letter, name: str, about: dict[int, Pin | None]) -> str:
    at = to_local(letter.at)
    if letter.direction == "from resident":
        return (
            f'<li class="reply"><time>{at:%a %H:%M}</time> '
            f'<span class="status">{_e(name)} wrote back</span>'
            f'<p class="entry">{_e(letter.text)}</p></li>'
        )
    if letter.answered_at:
        status = "answered"
    elif letter.read_at:
        status = f"read {to_local(letter.read_at):%a %H:%M}"
    else:
        status = "in the mailbox"
    pin = about.get(letter.about_wish) if letter.about_wish is not None else None
    answering = (
        f'<p class="about">Answering: {_e(pin.text)}</p>' if pin is not None else ""
    )
    return (
        f'<li><time>{at:%a %H:%M}</time> <span class="status">{_e(status)}</span>'
        f'{answering}<p class="entry">{_e(letter.text)}</p></li>'
    )


def _connect_read_only(database: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _e(text: str) -> str:
    return html.escape(text, quote=True)


# --- Serving ----------------------------------------------------------------------


class PageServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, context: PageContext, port: int) -> None:
        super().__init__((HOST, port), _Handler)
        self.context = context


class _Handler(BaseHTTPRequestHandler):
    server: PageServer
    server_version = "hearth"
    sys_version = ""

    def do_GET(self) -> None:
        if not self._host_ok():
            return
        url = urlsplit(self.path)
        context = self.server.context
        if url.path in ("/", "/note"):
            try:
                if url.path == "/":
                    page = render_page(context)
                else:
                    page = render_note_page(context, sent=url.query == "sent=1")
            except sqlite3.Error:
                log.exception("Could not read the database for the page.")
                self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Try again in a moment")
                return
            self._send(page.encode("utf-8"), "text/html; charset=utf-8")
        elif url.path == "/style.css":
            self._send(context.stylesheet, "text/css; charset=utf-8")
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        # Read the body before answering anything: closing a connection with unread
        # data aborts it on some systems, and the sender would never see the answer.
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.close_connection = True
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        if not 0 <= length <= MAX_BODY_BYTES:
            self._discard(length)
            self.send_error(HTTPStatus.CONTENT_TOO_LARGE, "That note is far too long")
            return
        raw = self.rfile.read(length)

        if not self._host_ok():
            return
        if urlsplit(self.path).path != "/note":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if self.headers.get("Origin") not in self._own_addresses("http://"):
            self.send_error(
                HTTPStatus.FORBIDDEN, "Notes can only be left from the hearth page"
            )
            return
        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("application/x-www-form-urlencoded"):
            self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        body = raw.decode("utf-8", errors="replace")
        try:
            fields = parse_qs(body, max_num_fields=5)
        except ValueError:
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        token = fields.get("token", [""])[0]
        if not hmac.compare_digest(token.encode(), self.server.context.token.encode()):
            self.send_error(
                HTTPStatus.FORBIDDEN,
                "This form has expired. Reload the note page and try again",
            )
            return
        try:
            leave_note(
                self.server.context,
                fields.get("note", [""])[0],
                fields.get("about", [""])[0],
            )
        except LetterError as error:
            self.send_error(HTTPStatus.BAD_REQUEST, str(error).rstrip("."))
            return
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", "/note?sent=1")
        self.send_header("Content-Length", "0")
        for header, value in SECURITY_HEADERS.items():
            self.send_header(header, value)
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
        self.send_error(HTTPStatus.MISDIRECTED_REQUEST)
        return False

    def _own_addresses(self, scheme: str) -> set[str]:
        port = self.server.server_port
        return {f"{scheme}{HOST}:{port}", f"{scheme}localhost:{port}"}

    def _send(self, body: bytes, content_type: str) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for header, value in SECURITY_HEADERS.items():
            self.send_header(header, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        log.debug("page: " + format, *args)


def start_page_server(context: PageContext, port: int) -> PageServer:
    """Start serving the page in the background. Call shutdown() to stop it."""
    server = PageServer(context, port)
    threading.Thread(target=server.serve_forever, name="page", daemon=True).start()
    return server
