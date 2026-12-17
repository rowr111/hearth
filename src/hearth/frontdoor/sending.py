"""Sending the front door what it serves, made here, so browsers never reach this
machine.

The shell (the app, stylesheet, art and map) goes whenever the front door has
another version. The data goes in rounds, the town's state every second and the
rest every other: only what changed, or what has not gone for RESEND_AFTER. After
any failure everything goes again. Paintings' pictures and tunes' notes go once
each, before the data that names them.

Then hearth takes its turn at the front door's queue: it brings its answers and the
revoked friends, and is given what came in, who is watching and what is wanted.
Each one watching has their view sent beside the public view while they are there.

Every request is signed (HMAC-SHA256 over its time, path and body, each time later
than the last), packed into letters and digits alone, so a host's web firewall
finds nothing in it to turn away, and sent over one connection kept open.
"""

import base64
import gzip
import hashlib
import hmac
import http.client
import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from functools import partial
from urllib.parse import urlsplit

from hearth import storage
from hearth.frontdoor.queue import ITEM_ID, Answers, do_item
from hearth.languages import LANGUAGES
from hearth.mail.people import KEEPER, SOMEONE, People
from hearth.making.paintings import picture_file
from hearth.making.works import MUSIC, PAINTING, Kind, Works
from hearth.site.api.tunes import tune_notes
from hearth.site.context import PageContext, Viewer, open_read_only
from hearth.site.web import (
    FRIEND_DATA,
    OWNER_DATA,
    PUBLIC_DATA,
    BuiltApp,
    as_json,
    asked_data,
    served,
)
from hearth.toml_files import is_whole
from hearth.town.clock import real_clock

# Where the front door takes what hearth sends.
SHELL_PATH = "/from-hearth/shell"
DATA_PATH = "/from-hearth/data"
QUEUE_PATH = "/from-hearth/queue"
# Paintings go one to a push, as one can be big; tunes together, as each is small.
# HELD is what the front door calls each kind, saying which it has.
PAINTING_PATH = "/from-hearth/painting"
MOST_PAINTINGS_A_ROUND = 3
TUNES_PATH = "/from-hearth/tunes"
MOST_TUNES_A_ROUND = 20
HELD: dict[Kind, str] = {PAINTING: "paintings", MUSIC: "tunes"}
# The most turns at the queue in a round.
MOST_TURNS = 5
# As the front door has them: the most items a turn gives (a turn giving more is
# not taken); the public view's name; and the most wanted in one view.
MOST_ITEMS = 20
ANYONE = ""
MOST_WANTED = 6
# Where the front door's own words are in the wording.
DOOR_WORDS = "door."
# The town's state goes every round, the rest every REST_EVERY.
TOWN_STATE = "/api/town/state"
# Data the same in every language and every view, so made once a round.
SAME_FOR_EVERYONE = frozenset({TOWN_STATE})
ROUND_SECONDS = 1.0
REST_EVERY = 2
# Unchanged data goes again after this, so no page's "Updated" is over a minute old.
RESEND_AFTER = 55.0
# How long to wait for the front door, in seconds, and the most of its answer read.
TIMEOUT = 10.0
MAX_ANSWER_BYTES = 1024 * 1024
# What a kept connection raises at its next use once the front door has closed it.
CLOSED_MEANWHILE = (
    http.client.RemoteDisconnected,
    ConnectionResetError,
    ConnectionAbortedError,
    BrokenPipeError,
)
# The most a request holds, well under the front door's 4 MB even once packed; a
# turn's answers take half, the rest going at the turns after.
MOST_PUSH_BYTES = 5 * 1024 * 1024 // 2
# A packed request goes as a form, which a host's web firewall lets by.
PACKED_TYPE = "application/x-www-form-urlencoded"

log = logging.getLogger(__name__)

# Sends a body to a path with headers: the answer's status and body. Raises OSError
# or http.client.HTTPException if the front door cannot be reached.
type Post = Callable[[str, bytes, Mapping[str, str]], tuple[int, bytes]]
# Data by language and path: as sent, and as compared.
type Made = dict[tuple[str, str], tuple[str, str]]
# Data the same for everyone, by path: as sent, and as compared.
type Once = dict[str, tuple[str, str]]
# What was last sent, by language and path: as compared, and when.
type Sent = dict[tuple[str, str], tuple[str, float]]
# A view's data, by path.
type ViewData = Mapping[str, Callable[[PageContext], object]]


class NotTaken(Exception):
    """The front door did not take what it was sent: it could not be reached, or it
    refused it."""


class Sender:
    """Sends the front door at `address` what it serves, signed with `secret`, and
    does what came in at the door as the owner's page would. `clock` tells when to
    send again what has not changed. Call start() to begin and stop() to stop; one
    used without start() is closed with close()."""

    def __init__(
        self,
        address: str,
        secret: str,
        context: PageContext,
        app: BuiltApp,
        post: Post | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        context = served(context, app)
        # Anyone's view and the owner's, without hearth's own page's form token: the
        # front door checks its own forms. The owner's also does what came in.
        anyone = Viewer.at_front_door(SOMEONE)
        self._context = replace(context, viewer=anyone, token="")
        owner = Viewer.at_front_door(KEEPER)
        self._owner = replace(context, viewer=owner, token="")
        self._version = context.assets.version
        self._shell = as_json(shell(self._context, app)).encode("utf-8")
        self._secret = secret.encode("utf-8")
        self._connection = Connection(address)
        self._post = post or self._connection.post
        self._clock = clock
        # Its own connections to the database, opened at their first use and kept:
        # one to do what comes in, and one the pages read through.
        self._conn: sqlite3.Connection | None = None
        self._reader: sqlite3.Connection | None = None
        # What was last sent of the public view and of each view watched, and who
        # has just come, so all of their view goes next round.
        self._sent: Sent = {}
        self._sent_views: dict[str, Sent] = {}
        self._came: set[str] = set()
        # Who was watching at the last turn; replaced whole, as another thread reads
        # it.
        self._watching: frozenset[str] = frozenset()
        # What was wanted at the last turn, by whose view it is in.
        self._wanted: dict[str, ViewData] = {}
        # The shell the front door has (None if not known), and the paintings and
        # tunes it has, by kind (a kind not known is left out).
        self._front_door_shell: str | None = None
        self._front_door_works: dict[Kind, set[int]] = {}
        self._rounds = 0
        self._signed_at = 0
        # Why the front door last refused, while it still does.
        self._failing: str | None = None
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Send a round every ROUND_SECONDS, in the background, until stopped."""
        self._thread = threading.Thread(
            target=self._keep_sending, name="front door", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop sending, once the round under way, if any, is done."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(timeout=2 * TIMEOUT + ROUND_SECONDS)

    def close(self) -> None:
        """Close its connections to the database and the front door, from the thread
        that sent; once started, that thread does it as it stops."""
        for conn in (self._conn, self._reader):
            if conn is not None:
                conn.close()
        self._conn = self._reader = None
        self._connection.close()

    def watching(self) -> frozenset[str]:
        """Who was watching at the last turn: the owner and friends, by id. Safe to
        ask from another thread."""
        return self._watching

    def send_round(self) -> None:
        """One round: the shell if due, the paintings and tunes, the data due, then
        hearth's turn at the queue."""
        everything = self._rounds % REST_EVERY == 0
        self._rounds += 1
        once: Once = {}
        try:
            made = self._make(
                self._context,
                self._data_for(ANYONE),
                everything or ANYONE in self._came,
                once,
            )
            views = {
                person: self._make(
                    *self._view_of(person), everything or person in self._came, once
                )
                for person in self._sent_views
            }
            self._came.clear()
        except sqlite3.Error:
            log.exception("Could not read the database for the front door.")
            return
        try:
            if self._front_door_shell != self._version:
                said = self._push(SHELL_PATH, self._shell)
                self._front_door_shell = _shell_of(said)
                self._front_door_works = _held_of(said)
            if everything:
                self._send_works()
            due = self._due(made, self._sent)
            views_due = {
                person: view_due
                for person, view in views.items()
                if (view_due := self._due(view, self._sent_views[person]))
            }
            if due or views_due:
                for body in _pushes(due, views_due):
                    self._front_door_shell = _shell_of(self._push(DATA_PATH, body))
                sent_at = self._clock()
                for kept, sending in (
                    (self._sent, due),
                    *((self._sent_views[p], v) for p, v in views_due.items()),
                ):
                    for key, (_, compared) in sending.items():
                        kept[key] = (compared, sent_at)
            self._take_turns()
        except NotTaken as why:
            self._lost(str(why))
            return
        except sqlite3.Error, storage.StorageError:
            log.exception("Could not do what came in at the front door just now.")
            return
        if self._failing is not None:
            log.info("The front door takes what it is sent again.")
            self._failing = None

    def _keep_sending(self) -> None:
        """Send a round every ROUND_SECONDS until stopped."""
        next_round = time.monotonic()
        try:
            while not self._stopping.is_set():
                try:
                    self.send_round()
                # One round that went wrong must not stop sending for good.
                except Exception:
                    log.exception("A round of sending the front door failed.")
                next_round = max(next_round + ROUND_SECONDS, time.monotonic())
                self._stopping.wait(next_round - time.monotonic())
        finally:
            self.close()

    def _database(self) -> sqlite3.Connection:
        """Its own connection to the database, opened at its first use."""
        if self._conn is None:
            self._conn = storage.connect(self._owner.database)
        return self._conn

    def _read_only(self) -> sqlite3.Connection:
        """The read-only connection the pages read through, opened at its first
        use."""
        if self._reader is None:
            self._reader = open_read_only(self._owner.database)
        return self._reader

    def _view_of(self, person: str) -> tuple[PageContext, ViewData]:
        """The view of `person`, watching: the context it is made from, and its
        data."""
        if person == KEEPER:
            return self._owner, self._data_for(person)
        friend = replace(self._context, viewer=Viewer.at_front_door(person))
        return friend, self._data_for(person)

    def _data_for(self, who: str) -> ViewData:
        """The data of the view of `who`, with what is wanted in it."""
        return {**_data_of(who), **self._wanted.get(who, {})}

    def _make(
        self, context: PageContext, data: ViewData, everything: bool, once: Once
    ) -> Made:
        """`data` made in every language (only the town's state, unless
        `everything`): as sent, and as compared. What is the same for everyone is
        taken from `once`, or made and kept there."""
        paths: Iterable[str] = (
            data if everything else [path for path in (TOWN_STATE,) if path in data]
        )
        context = replace(context, reader=self._read_only())
        made: Made = {}
        for language in LANGUAGES:
            context_in = replace(context, language=language)
            for path in paths:
                if path in once:
                    made[language, path] = once[path]
                    continue
                said = data[path](context_in)
                made[language, path] = (as_json(said), compared(said))
                if path in SAME_FOR_EVERYONE:
                    once[path] = made[language, path]
        return made

    def _due(self, made: Made, sent_before: Sent) -> Made:
        """What of `made` is new, changed, or due again after RESEND_AFTER."""
        now = self._clock()
        due: Made = {}
        for key, (text, said) in made.items():
            sent = sent_before.get(key)
            if sent is None or sent[0] != said or now - sent[1] >= RESEND_AFTER:
                due[key] = (text, said)
        return due

    def _send_works(self) -> None:
        """Send the paintings and tunes the front door does not have yet, oldest
        first, a round's worth. Raises NotTaken, sqlite3.Error or StorageError."""
        held = self._front_door_works
        works = Works(self._database())
        pictures = _new(
            works.numbers(PAINTING),
            held.get(PAINTING),
            MOST_PAINTINGS_A_ROUND,
            self._picture,
        )
        tunes = _new(
            works.numbers(MUSIC),
            held.get(MUSIC),
            MOST_TUNES_A_ROUND,
            partial(tune_notes, works),
        )
        for number, picture in pictures.items():
            painting = {"number": number, "picture": picture}
            self._push(PAINTING_PATH, as_json(painting).encode("utf-8"))
            held[PAINTING].add(number)
        if tunes:
            sent = [
                {"number": number, "tune": as_json(notes)}
                for number, notes in tunes.items()
            ]
            self._push(TUNES_PATH, as_json({"tunes": sent}).encode("utf-8"))
            held[MUSIC].update(tunes)

    def _picture(self, number: int) -> str | None:
        """The picture of the painting `number`, as base64, or None if missing."""
        folder = self._context.paintings_folder
        if folder is None:
            return None
        try:
            picture = picture_file(folder, number).read_bytes()
        except OSError:
            return None
        return base64.b64encode(picture).decode()

    def _take_turns(self) -> None:
        """hearth's turns at the queue, MOST_TURNS at most, while something is given
        or answers are left to bring. Raises NotTaken, sqlite3.Error or
        StorageError."""
        conn = self._database()
        answers = Answers(conn)
        everyone = People(conn).everyone()
        revoked = [person.id for person in everyone if person.revoked_at is not None]
        friends = {person.id for person in everyone if person.revoked_at is None}
        for _ in range(MOST_TURNS):
            to_send = answers.to_send()
            sending = _fitting(to_send)
            turn = {"answers": sending, "revoked": revoked}
            said = self._push(QUEUE_PATH, as_json(turn).encode("utf-8"))
            answers.delivered(sending, real_clock(self._owner.clock).now())
            self._watched(said.get("watching"), friends)
            self._wants(said.get("wanted"))
            waiting = said.get("waiting")
            if not isinstance(waiting, list):
                raise NotTaken("its answer could not be read")
            # Not as the front door gives them: none of it is done.
            if len(waiting) > MOST_ITEMS:
                raise NotTaken(f"it gave {len(waiting)} items at once")
            if not all(_answerable(item) for item in waiting):
                raise NotTaken("it gave an item with no id to answer it by")
            if not waiting and len(sending) == len(to_send):
                return
            for item in waiting:
                do_item(self._owner, conn, item)

    def _watched(self, watching: object, friends: set[str]) -> None:
        """Who is `watching`, as the front door says: the owner or `friends` alone.
        A view is sent all at once when they come, and forgotten when they go."""
        named = watching if isinstance(watching, list) else []
        now = {
            person
            for person in named
            if isinstance(person, str) and (person == KEEPER or person in friends)
        }
        for person in set(self._sent_views) - now:
            del self._sent_views[person]
        for person in now - set(self._sent_views):
            self._sent_views[person] = {}
            self._came.add(person)
        self._watching = frozenset(now)

    def _wants(self, wanted: object) -> None:
        """What is `wanted`, as the front door says, by whose view it is in:
        MOST_WANTED a view at most. It is sent with its view while wanted, and
        forgotten after."""
        named = wanted if isinstance(wanted, list) else []
        now: dict[str, dict[str, Callable[[PageContext], object]]] = {}
        for entry in named:
            who = entry.get("person") if isinstance(entry, dict) else None
            asked = entry.get("path") if isinstance(entry, dict) else None
            if not isinstance(who, str) or not isinstance(asked, str):
                continue
            if who != ANYONE and who not in self._sent_views:
                continue
            make = asked_data(asked, _data_of(who))
            view = now.setdefault(who, {})
            if make is not None and len(view) < MOST_WANTED:
                view[asked] = make
        for who, view in now.items():
            if set(view) - set(self._wanted.get(who, {})):
                self._came.add(who)
        for who, view in self._wanted.items():
            sent = self._sent if who == ANYONE else self._sent_views.get(who, {})
            for asked in set(view) - set(now.get(who, {})):
                for language in LANGUAGES:
                    sent.pop((language, asked), None)
        self._wanted = {who: view for who, view in now.items() if view}

    def _push(self, path: str, body: bytes) -> dict[str, object]:
        """Send `body` to `path`, packed and signed: the answer. Raises NotTaken."""
        signed_at = max(time.time_ns() // 1_000_000, self._signed_at + 1)
        self._signed_at = signed_at
        sent = packed(body)
        headers = {
            "Content-Type": PACKED_TYPE,
            "X-Hearth-Time": str(signed_at),
            "X-Hearth-Signature": sign(self._secret, signed_at, path, sent),
        }
        try:
            status, answer = self._post(path, sent, headers)
        except (OSError, http.client.HTTPException) as error:
            raise NotTaken(f"it cannot be reached ({error})") from error
        said = _answer(answer)
        if status != 200:
            refused = said.get("refused") if said is not None else None
            # Quoted, so its words cannot pass for a line of the log.
            raise NotTaken(
                f"it refused what it was sent ({status}"
                + (f", {refused!r}" if isinstance(refused, str) else "")
                + ")"
            )
        if said is None:
            raise NotTaken("its answer could not be read")
        return said

    def _lost(self, why: str) -> None:
        """The front door refused (`why`): log it once, and send everything again."""
        if self._failing is None:
            log.warning(
                "The front door did not take what it was sent: %s. Sending it "
                "everything again every second until it does.",
                why,
            )
        self._failing = why
        self._sent.clear()
        for sent in self._sent_views.values():
            sent.clear()
        self._front_door_shell = None
        self._front_door_works = {}


def shell(context: PageContext, app: BuiltApp) -> dict[str, object]:
    """The shell, as the front door takes it, all as text, with the front door's own
    words and a friend's daily limits."""
    return {
        "version": context.assets.version,
        "page": app.page.decode("utf-8"),
        "files": {path: body.decode("utf-8") for path, (body, _) in app.files.items()},
        "stylesheet": context.assets.stylesheet.decode("utf-8"),
        "art": context.assets.art.decode("utf-8"),
        "map": context.assets.town_map.decode("utf-8"),
        "words": door_words(context),
        "notes_a_day": context.friends.notes,
        "gifts_a_day": context.friends.gifts,
    }


def door_words(context: PageContext) -> dict[str, dict[str, str]]:
    """The front door's own words in every language, with the owner and resident
    named."""
    words: dict[str, dict[str, str]] = {}
    for language, wording in context.assets.wording.items():
        names = context.resident.names_in(language)
        said = {
            key.removeprefix(DOOR_WORDS): text
            for key, text in wording.entries.items()
            if key.startswith(DOOR_WORDS) and isinstance(text, str)
        }
        words[language] = {**said, "owner": names.keeper, "resident": names.name}
    return words


def compared(data: object) -> str:
    """`data` to compare with what was sent: without its "updated", which always
    changes."""
    if isinstance(data, dict):
        data = {key: value for key, value in data.items() if key != "updated"}
    return json.dumps(data)


def sign(secret: bytes, signed_at: int, path: str, body: bytes) -> str:
    """The signature of a request to the front door, in hex."""
    signed = f"{signed_at}\n{path}\n".encode() + body
    return hmac.new(secret, signed, hashlib.sha256).hexdigest()


def packed(body: bytes) -> bytes:
    """`body` gzipped, then in base64url without its "="."""
    return base64.urlsafe_b64encode(gzip.compress(body, mtime=0)).rstrip(b"=")


class Connection:
    """One connection to the front door at `address`, kept open between requests;
    nothing is opened until the first."""

    def __init__(self, address: str) -> None:
        parts = urlsplit(address)
        kind = (
            http.client.HTTPSConnection
            if parts.scheme == "https"
            else http.client.HTTPConnection
        )
        self._connection = kind(parts.hostname or "", parts.port, timeout=TIMEOUT)

    def post(
        self, path: str, body: bytes, headers: Mapping[str, str]
    ) -> tuple[int, bytes]:
        """Send `body` to `path`, waiting TIMEOUT at most, redirects not followed:
        the answer's status and body. If the front door closed the connection
        meanwhile, it is opened again and sent the same request once more, which
        the front door never takes twice."""
        reused = self._connection.sock is not None
        try:
            return self._send(path, body, headers)
        except CLOSED_MEANWHILE:
            if not reused:
                raise
        return self._send(path, body, headers)

    def close(self) -> None:
        self._connection.close()

    def _send(
        self, path: str, body: bytes, headers: Mapping[str, str]
    ) -> tuple[int, bytes]:
        try:
            self._connection.request("POST", path, body, dict(headers))
            answer = self._connection.getresponse()
            said = answer.read(MAX_ANSWER_BYTES)
        except BaseException:
            self._connection.close()
            raise
        # The rest of an answer longer than was read would be in the next one's way.
        if not answer.isclosed():
            self._connection.close()
        return answer.status, said


def _pushes(due: Made, views_due: Mapping[str, Made]) -> list[bytes]:
    """What is due, in as many requests as keep each to MOST_PUSH_BYTES. A piece
    too big alone is left out and logged."""
    pieces = [(None, key, text) for key, (text, _) in due.items()]
    pieces += [
        (person, key, text)
        for person, view in views_due.items()
        for key, (text, _) in view.items()
    ]
    bodies: list[bytes] = []
    sent: dict[str, dict] = {}
    size = 0
    for person, (language, path), text in pieces:
        # The text as a JSON string, and the keys around it.
        piece = _bytes(text) + _bytes([person, language, path]) + 16
        if piece > MOST_PUSH_BYTES:
            log.warning("%s is too big to send the front door; it is left out.", path)
            continue
        if sent and size + piece > MOST_PUSH_BYTES:
            bodies.append(as_json(sent).encode("utf-8"))
            sent, size = {}, 0
        at = (
            sent.setdefault("data", {})
            if person is None
            else sent.setdefault("views", {}).setdefault(person, {})
        )
        at.setdefault(language, {})[path] = text
        size += piece
    if sent:
        bodies.append(as_json(sent).encode("utf-8"))
    return bodies


def _fitting(answers: Mapping[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    """As many `answers`, oldest first, as fit half of MOST_PUSH_BYTES (at least
    one)."""
    fitting: dict[str, dict[str, object]] = {}
    size = 0
    for item_id, answer in answers.items():
        size += _bytes(answer) + len(item_id) + 8
        if fitting and size > MOST_PUSH_BYTES // 2:
            break
        fitting[item_id] = answer
    return fitting


def _bytes(data: object) -> int:
    """How many bytes `data` takes, sent as JSON."""
    return len(as_json(data).encode("utf-8"))


def _data_of(who: str) -> ViewData:
    """The data of the view of `who`: the public's, the owner's or a friend's."""
    if who == ANYONE:
        return PUBLIC_DATA
    return OWNER_DATA if who == KEEPER else FRIEND_DATA


def _shell_of(said: Mapping[str, object]) -> str | None:
    """The shell's version the front door says it has, or None."""
    version = said.get("shell")
    return version if isinstance(version, str) else None


def _held_of(said: Mapping[str, object]) -> dict[Kind, set[int]]:
    """The paintings and tunes the front door says it has, by kind; a kind it says
    nothing of is left out, so none of it is sent."""
    held: dict[Kind, set[int]] = {}
    for kind, named in HELD.items():
        numbers = said.get(named)
        if isinstance(numbers, list):
            held[kind] = {n for n in numbers if is_whole(n)}
    return held


def _new[T](
    numbers: Iterable[int],
    held: set[int] | None,
    most: int,
    made: Callable[[int], T | None],
) -> dict[int, T]:
    """The first `most` of `numbers` not `held`, as `made` makes them (skipping
    any it cannot); none while `held` is not known."""
    if held is None:
        return {}
    new: dict[int, T] = {}
    for number in numbers:
        if len(new) == most:
            break
        if number not in held and (made_now := made(number)) is not None:
            new[number] = made_now
    return new


def _answer(answer: bytes) -> dict[str, object] | None:
    """The front door's answer as a JSON object, or None if it is not one."""
    try:
        said = json.loads(answer)
    except ValueError, RecursionError:
        return None
    return said if isinstance(said, dict) else None


def _answerable(item: object) -> bool:
    """Whether `item` has an id its answer can go back by."""
    item_id = item.get("id") if isinstance(item, dict) else None
    return isinstance(item_id, str) and ITEM_ID.fullmatch(item_id) is not None
