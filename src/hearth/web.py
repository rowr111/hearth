"""The local page: a view of the resident's world, served only to this machine.

It reads the database read-only and changes nothing, so watching never affects the
resident: showing a memory here does not count as recalling it. It serves exactly two
fixed things, the page and its stylesheet, and never opens a file named in a request.
Every value on the page is escaped. The page reloads itself every few seconds, so it
needs no JavaScript.
"""

import html
import json
import logging
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

from hearth.clock import Clock, to_local
from hearth.config import PROJECT_ROOT
from hearth.diary import Diary
from hearth.identity import Identity
from hearth.loop import load_state
from hearth.memory import LOOKBACK, strength_now, when_text
from hearth.storage import db_time, parse_db_time
from hearth.world import Town, World

HOST = "127.0.0.1"
WEB_DIR = PROJECT_ROOT / "web"
REFRESH_SECONDS = 2
FEED_LIMIT = 40
MEMORY_LIMIT = 10

# The page loads nothing but its own stylesheet: no scripts, no outside requests.
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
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
    stylesheet: bytes
    diary: Diary | None = None


def load_page_context(
    database: Path,
    town: Town,
    resident: Identity,
    clock: Clock,
    speed: float = 1.0,
    diary: Diary | None = None,
) -> PageContext:
    return PageContext(
        database=database,
        town=town,
        resident=resident,
        clock=clock,
        speed=speed,
        template=Template((WEB_DIR / "page.html").read_text(encoding="utf-8")),
        stylesheet=(WEB_DIR / "style.css").read_bytes(),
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
        updated=_e(f"{to_local(now):%H:%M:%S}"),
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
        path = urlsplit(self.path).path
        if path == "/":
            try:
                body = render_page(self.server.context).encode("utf-8")
            except sqlite3.Error:
                log.exception("Could not read the database for the page.")
                self.send_error(
                    HTTPStatus.SERVICE_UNAVAILABLE, "Try again in a moment."
                )
                return
            self._send(body, "text/html; charset=utf-8")
        elif path == "/style.css":
            self._send(self.server.context.stylesheet, "text/css; charset=utf-8")
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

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
