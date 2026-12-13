"""Sending the front door what it serves: the public view, made here as the public
view makes it, so the front door only hands it out, and browsers watching ask the
front door, never this machine (see the front door's from_hearth.php and sent.php).

There are two parts. The shell, which an open page loads once: the app's page and
files, the stylesheet, and the town's art and map, with the version they make (see
served_version). And the public view's data in every language (see PUBLIC_DATA),
which the app asks for again every second or two. A round makes the town's state
every second, and the rest every other round, as the app asks for them, and sends,
in one request, or as many as keep each well within what the front door takes (as
after a failure, when all of it goes again), only what changed since it was last
sent (its "Updated" time left out of the comparison), and anything not sent for
RESEND_AFTER, so no page's "Updated" is ever over a minute old.

The shell goes first whenever the front door says it has another version: when
hearth starts, after a new build or new art or wording, or once the front door has
started afresh. After any failure everything is sent again, the shell too, as what
the front door kept is not known then. That it cannot be reached, or refuses what
it is sent, is logged once, and once more when it takes it again.

The pictures of the resident's paintings go once each, as the front door keeps them
(see works and DataPaths.paintings): taking the shell, it says which it has, and
with the rest of the data, before it, so a page never names one it does not have
yet, those it does not have go, a few a round (see _send_paintings).

And every round, after sending, hearth takes its turn at the front door's queue of
what came in at the door (see queue): it brings the answers the front door does not
have yet, and every friend whose invite is revoked, whose links the front door then
stops; and is given what is waiting, which is done here, who is watching at the
front door, the owner or friends, and which months of earlier letters are wanted
there. When something was given, another turn follows at once, to bring its
answers.

While someone is watching, their view is made and sent beside the public view, the
same way: the owner's (OWNER_DATA, every page as the owner's own page makes it,
without the form token hearth's own page has), or a friend's (FRIEND_DATA, what of
the public view is theirs alone: see PageContext.friend). All of it goes in the
round after they come, so their pages wait as little as can be; once they are not
watching, it stops, and all of it goes again when they come back. Who is watching
is kept for the loop to ask too, so each friend there is offered gifts of their own
(see watching, and loop.gifts).

A month of earlier letters (see MONTH_PATHS), which only a page with it open asks
for, is made only while the front door says someone is looking at it, in the public
view or in the view of someone watching, and sent with that view the same way, all
of it in the round after it is first wanted; once it is not, it stops, and all of it
goes again if it is wanted again.

Every request is signed with the secret only hearth and the front door share (see
secret): HMAC-SHA256 over its time, in milliseconds, its path and its body. Each
one's time is later than the last one's, as the front door asks, so none can be
sent again.

Its body goes packed (see packed): compressed, then written in letters, digits, "-"
and "_" alone. A host's web firewall may read every request as a form and turn away
what looks to it like an attack, as code such as the app's always does; packed,
there is nothing in it to match. It goes as a form too (see PACKED_TYPE), a type
such a firewall knows. The signature is over the packed body, so the front door
unpacks nothing it did not check came from hearth.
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
from contextlib import closing
from dataclasses import replace
from functools import partial
from urllib.parse import urlsplit

from hearth import storage
from hearth.frontdoor.queue import ITEM_ID, Answers, do_item
from hearth.languages import LANGUAGES
from hearth.mail.people import KEEPER, People
from hearth.making.paintings import picture_file
from hearth.making.works import Works
from hearth.site.context import PageContext, read_only
from hearth.site.web import (
    FRIEND_DATA,
    OWNER_DATA,
    PUBLIC_DATA,
    BuiltApp,
    month_data,
    served_version,
)
from hearth.toml_files import is_whole
from hearth.town.clock import real_clock

# Where the front door takes the shell, and the data; and where hearth takes its
# turn at the queue.
SHELL_PATH = "/from-hearth/shell"
DATA_PATH = "/from-hearth/data"
QUEUE_PATH = "/from-hearth/queue"
# Where the front door takes a painting's picture; and the most sent in a round, so
# a round stays short when many are due, as after the front door started afresh.
PAINTING_PATH = "/from-hearth/painting"
MOST_PAINTINGS_A_ROUND = 3
# The most turns at the queue in a round: each after the first brings the answers
# to what the one before was given.
MOST_TURNS = 5
# The most items the front door gives at a turn, as it gives them (its
# MOST_WAITING): a turn giving more is not taken.
MOST_ITEMS = 20
# Whom the front door says a month of earlier letters is wanted for when it is
# wanted in the public view, as it names them (its ANYONE); and the most months one
# view may have wanted at once (its MOST_WANTED): any more it names are not made.
ANYONE = ""
MOST_WANTED = 6
# Where the front door's own words are in the wording.
DOOR_WORDS = "door."
# The town's state is made every round, ROUND_SECONDS apart, and the rest of the
# data every REST_EVERY rounds.
TOWN_STATE = "/api/town/state"
ROUND_SECONDS = 1.0
REST_EVERY = 2
# How long anything goes unsent at most, in seconds, though it has not changed: a
# little under a minute, so with a round's time on top, no page's "Updated" is
# ever over a minute old.
RESEND_AFTER = 55.0
# How long to wait for the front door, in seconds, and the most of its answer read
# (what is waiting in the queue can be twenty notes).
TIMEOUT = 10.0
MAX_ANSWER_BYTES = 1024 * 1024
# The most a request to the front door may hold, in bytes, well under what it takes
# (its MAX_PUSH_BYTES, 4 MB): the data due goes in as many requests as keep each to
# this; and the answers a turn brings, to half of it, leaving room for the friends
# revoked, the rest going at the turns after. Packed (see packed), a request can be
# up to a third bigger, which still keeps it under the 4 MB.
MOST_PUSH_BYTES = 5 * 1024 * 1024 // 2
# What a packed request says it is (see packed): a form, one of the types a host's
# web firewall lets by, where another it would log, or turn away. As a form, its
# body is one long name, with nothing in it to match.
PACKED_TYPE = "application/x-www-form-urlencoded"

log = logging.getLogger(__name__)

# Sends a body to a path at the front door, with headers: its answer's status and
# body. Raises OSError or http.client.HTTPException if it cannot be reached.
type Post = Callable[[str, bytes, Mapping[str, str]], tuple[int, bytes]]
# Data made for the front door, by its language and path: as sent, and as compared.
type Made = dict[tuple[str, str], tuple[str, str]]
# What was last sent of some data, by its language and path: what it said, as
# compared, and when.
type Sent = dict[tuple[str, str], tuple[str, float]]
# The data of a view, by path, each made from a page's context.
type ViewData = Mapping[str, Callable[[PageContext], object]]


class NotTaken(Exception):
    """The front door did not take what it was sent: it could not be reached, or it
    refused it."""


class Sender:
    """Sends the front door at `address` the public view, made from `context` as the
    public view makes it, with the built `app`, each request signed with `secret`,
    and does what came in at the door as the owner's page would, with `context`.
    `post` sends a request (see post_to, by default), and `clock` tells the time in
    seconds, for when to send again what has not changed (time.monotonic, by
    default). Call start() to send a round every second, and stop() to stop."""

    def __init__(
        self,
        address: str,
        secret: str,
        context: PageContext,
        app: BuiltApp,
        post: Post | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        version = served_version(context, app)
        # The public view's: without hearth's own page's form token, which nothing it
        # makes has, so nothing made from it ever could.
        self._context = replace(context, visitor=True, version=version, token="")
        # The owner's, for their view, and for doing what came in at the door: the
        # front door checks its own forms, so hearth's own page's token stays home;
        # made for the front door, with the invites only it can make links for.
        self._owner = replace(
            context, visitor=False, door=True, version=version, token=""
        )
        self._version = version
        self._shell = json.dumps(shell(self._context, app)).encode("utf-8")
        self._secret = secret.encode("utf-8")
        self._post = post or partial(post_to, address)
        self._clock = clock
        # What was last sent, by language and path: what it said, as compared, and
        # when; of the public view, and of the view of each who was watching at the
        # front door, at hearth's last turn there, by who they are (the owner, as
        # hearth names them, or a friend by their id); and who of them have just
        # come, so all of their view goes in the next round.
        self._sent: Sent = {}
        self._sent_views: dict[str, Sent] = {}
        self._came: set[str] = set()
        # Who of them were watching at hearth's last turn there, for another thread
        # to ask (see watching): replaced whole at each turn, never changed.
        self._watching: frozenset[str] = frozenset()
        # The months of earlier letters wanted at the front door at hearth's last
        # turn there, in each view, by whom it is for (ANYONE for the public view's),
        # each with how it is made, by its path (see _wants).
        self._wanted: dict[str, ViewData] = {}
        # The version of the shell the front door said it has, or None while that
        # is not known, or it has none; and the numbers of the paintings it has, as
        # it said when it took the shell, and those sent it since, or None while
        # that is not known.
        self._front_door_shell: str | None = None
        self._front_door_paintings: set[int] | None = None
        # How many rounds have been sent, the time the last request was signed with,
        # and why the front door last did not take what it was sent, while it still
        # does not.
        self._rounds = 0
        self._signed_at = 0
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

    def watching(self) -> frozenset[str]:
        """Who was watching at the front door at hearth's last turn there (see
        _watched): the owner, as hearth names them, and friends whose invites are
        not revoked, by id. Safe to ask from another thread, such as the loop's."""
        return self._watching

    def send_round(self) -> None:
        """One round: the town's state, and, every REST_EVERY rounds, the rest of the
        data, with the months wanted (see _wants), each sent if it changed or is due
        again, the view of each who is watching too; the shell first, if the front
        door does not have this one, and, with the rest of the data, before it, the
        paintings it does not have (see _send_paintings); then hearth's turn at the
        queue."""
        everything = self._rounds % REST_EVERY == 0
        self._rounds += 1
        try:
            made = self._make(
                self._context,
                self._data_for(ANYONE),
                everything or ANYONE in self._came,
            )
            views = {
                person: self._make(
                    *self._view_of(person), everything or person in self._came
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
                self._front_door_paintings = _paintings_of(said)
            if everything:
                self._send_paintings()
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
        """Send a round every ROUND_SECONDS until stopped: at once, if a round took
        longer."""
        next_round = time.monotonic()
        while not self._stopping.is_set():
            try:
                self.send_round()
            # Sending must not stop for good over one round that went wrong: say so,
            # and carry on with the next.
            except Exception:
                log.exception("A round of sending the front door failed.")
            next_round = max(next_round + ROUND_SECONDS, time.monotonic())
            self._stopping.wait(next_round - time.monotonic())

    def _view_of(self, person: str) -> tuple[PageContext, ViewData]:
        """The view of `person`, watching at the front door: the context it is made
        from, and its data, with the months wanted in it. The owner's, as the
        owner's own page makes it; a friend's, as the public view makes it for them,
        without hearth's own page's form token, as for the owner's."""
        if person == KEEPER:
            return self._owner, self._data_for(person)
        return replace(self._context, friend=person), self._data_for(person)

    def _data_for(self, who: str) -> ViewData:
        """The data of the view of `who` (see _data_of), with the months wanted in
        it at the front door (see _wants)."""
        return {**_data_of(who), **self._wanted.get(who, {})}

    def _make(self, context: PageContext, data: ViewData, everything: bool) -> Made:
        """The data at each path in `data` (or only the town's state, if it has it,
        unless `everything`), made from `context` in every language now: as sent,
        and as compared (see compared)."""
        paths: Iterable[str] = (
            data if everything else [path for path in (TOWN_STATE,) if path in data]
        )
        made: Made = {}
        for language in LANGUAGES:
            context_in = replace(context, language=language)
            for path in paths:
                said = data[path](context_in)
                made[language, path] = (json.dumps(said), compared(said))
        return made

    def _due(self, made: Made, sent_before: Sent) -> Made:
        """What of `made` is to be sent, given what was `sent_before`: what was never
        sent, what changed since, and what was last sent RESEND_AFTER ago or more."""
        now = self._clock()
        due: Made = {}
        for key, (text, said) in made.items():
            sent = sent_before.get(key)
            if sent is None or sent[0] != said or now - sent[1] >= RESEND_AFTER:
                due[key] = (text, said)
        return due

    def _send_paintings(self) -> None:
        """Send the front door the pictures of the paintings it does not have yet,
        oldest first, MOST_PAINTINGS_A_ROUND at most, each in a push of its own: once
        it has said which it has (see send_round). A picture missing from the
        paintings folder is passed over. Raises NotTaken, or sqlite3.Error."""
        held, folder = self._front_door_paintings, self._context.paintings_folder
        if held is None or folder is None:
            return
        with read_only(self._context.database) as conn:
            numbers = Works(conn).painting_numbers()
        sent = 0
        for number in numbers:
            if number in held:
                continue
            if sent >= MOST_PAINTINGS_A_ROUND:
                return
            try:
                picture = picture_file(folder, number).read_bytes()
            except OSError:
                continue
            body = {"number": number, "picture": base64.b64encode(picture).decode()}
            self._push(PAINTING_PATH, json.dumps(body).encode("utf-8"))
            held.add(number)
            sent += 1

    def _take_turns(self) -> None:
        """hearth's turns at the queue (see queue): with each, the answers the front
        door does not have yet, as many as fit (see _fitting), and every friend whose
        invite is revoked; for each, what is waiting, done here, who is watching,
        and which months are wanted. While something is given, or answers are left
        to bring, another turn
        follows, MOST_TURNS at most. Raises NotTaken, or sqlite3.Error or
        StorageError if the database cannot be written just now."""
        with closing(storage.connect(self._owner.database)) as conn:
            answers = Answers(conn)
            everyone = People(conn).everyone()
            revoked = [
                person.id for person in everyone if person.revoked_at is not None
            ]
            friends = {person.id for person in everyone if person.revoked_at is None}
            for _ in range(MOST_TURNS):
                to_send = answers.to_send()
                sending = _fitting(to_send)
                turn = {"answers": sending, "revoked": revoked}
                said = self._push(QUEUE_PATH, json.dumps(turn).encode("utf-8"))
                answers.delivered(sending, real_clock(self._owner.clock).now())
                self._watched(said.get("watching"), friends)
                self._wants(said.get("wanted"))
                waiting = said.get("waiting")
                if not isinstance(waiting, list):
                    raise NotTaken("its answer could not be read")
                # Not as the front door gives them: nothing of it is done, and it
                # is said once, until it gives them as it does (see _lost).
                if len(waiting) > MOST_ITEMS:
                    raise NotTaken(f"it gave {len(waiting)} items at once")
                if not all(_answerable(item) for item in waiting):
                    raise NotTaken("it gave an item with no id to answer it by")
                if not waiting and len(sending) == len(to_send):
                    return
                for item in waiting:
                    do_item(self._owner, conn, item)

    def _watched(self, watching: object, friends: set[str]) -> None:
        """Who is `watching` at the front door, as it says: the owner, as hearth
        names them, and friends, by id. While someone is, their view is sent with
        the public view, all of it in the round after they come; once they are not,
        what was sent of it is forgotten, so all of it goes again when they come
        back. Anyone named who is neither the owner nor one of `friends` (whose
        invites are not revoked) has no view sent."""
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
        """Which months of earlier letters are `wanted` at the front door, as it
        says: each by whom it is wanted for, ANYONE for the public view, or someone
        watching (see _watched), and its path with the month open, of the data of
        that view (see month_data); MOST_WANTED in a view at most. While one is, it
        is made and sent with its view, all of it in the round after it is first
        wanted; once it is not, what was sent of it is forgotten, so all of it goes
        again if it is wanted again. Anything else named is left out."""
        named = wanted if isinstance(wanted, list) else []
        now: dict[str, dict[str, Callable[[PageContext], object]]] = {}
        for entry in named:
            who = entry.get("person") if isinstance(entry, dict) else None
            asked = entry.get("path") if isinstance(entry, dict) else None
            if not isinstance(who, str) or not isinstance(asked, str):
                continue
            if who != ANYONE and who not in self._sent_views:
                continue
            make = month_data(asked, _data_of(who))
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
        """Send `body` to `path` at the front door, packed and signed: what it
        answers. Raises NotTaken."""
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
            # Its words as written, so none can pass for a line of the log.
            raise NotTaken(
                f"it refused what it was sent ({status}"
                + (f", {refused!r}" if isinstance(refused, str) else "")
                + ")"
            )
        if said is None:
            raise NotTaken("its answer could not be read")
        return said

    def _lost(self, why: str) -> None:
        """The front door did not take what it was sent (`why`): log it, unless it
        already did not, and send it everything again next time."""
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
        self._front_door_paintings = None


def shell(context: PageContext, app: BuiltApp) -> dict[str, object]:
    """The shell, as the front door takes it (see the module): the version of what
    `context` serves with the `app`, the app's page and its files by the path each
    is served at, the stylesheet, and the town's art and map, all as text; the
    front door's own words (see door_words); and how many notes, and how many gifts,
    a friend may leave in a day, which the front door counts before it takes one."""
    return {
        "version": context.version,
        "page": app.page.decode("utf-8"),
        "files": {path: body.decode("utf-8") for path, (body, _) in app.files.items()},
        "stylesheet": context.stylesheet.decode("utf-8"),
        "art": context.art.decode("utf-8"),
        "map": context.town_map.decode("utf-8"),
        "words": door_words(context),
        "notes_a_day": context.friends.notes,
        "gifts_a_day": context.friends.gifts,
    }


def door_words(context: PageContext) -> dict[str, dict[str, str]]:
    """The front door's own words (the wording's [door]), in every language, as the
    front door fills them in itself, with the owner and the resident as the pages
    name them in each."""
    words: dict[str, dict[str, str]] = {}
    for language, wording in context.wording.items():
        names = context.resident.names_in(language)
        said = {
            key.removeprefix(DOOR_WORDS): text
            for key, text in wording.entries.items()
            if key.startswith(DOOR_WORDS) and isinstance(text, str)
        }
        words[language] = {**said, "owner": names.keeper, "resident": names.name}
    return words


def compared(data: object) -> str:
    """What `data` says, as compared with what was sent before: without when it was
    made (its "updated"), which changes every time, though nothing else has."""
    if isinstance(data, dict):
        data = {key: value for key, value in data.items() if key != "updated"}
    return json.dumps(data)


def sign(secret: bytes, signed_at: int, path: str, body: bytes) -> str:
    """The signature of a request to the front door (see the module), in hex."""
    signed = f"{signed_at}\n{path}\n".encode() + body
    return hmac.new(secret, signed, hashlib.sha256).hexdigest()


def packed(body: bytes) -> bytes:
    """`body` as a request to the front door carries it (see the module): compressed
    with gzip, then written in base64url, without the "=" at its end."""
    return base64.urlsafe_b64encode(gzip.compress(body, mtime=0)).rstrip(b"=")


def post_to(
    address: str, path: str, body: bytes, headers: Mapping[str, str]
) -> tuple[int, bytes]:
    """Send `body` to `path` at the front door at `address` (see Post), and wait
    TIMEOUT at most for its answer. Its answer is not followed anywhere else."""
    parts = urlsplit(address)
    kind = (
        http.client.HTTPSConnection
        if parts.scheme == "https"
        else http.client.HTTPConnection
    )
    connection = kind(parts.hostname or "", parts.port, timeout=TIMEOUT)
    try:
        connection.request("POST", path, body, dict(headers))
        answer = connection.getresponse()
        return answer.status, answer.read(MAX_ANSWER_BYTES)
    finally:
        connection.close()


def _pushes(due: Made, views_due: Mapping[str, Made]) -> list[bytes]:
    """What is due of the public view (`due`), and of each view (`views_due`, by whom
    it is for), as the front door takes data (see the module), in as many requests as
    keep each to MOST_PUSH_BYTES. A piece too big for one on its own is left out,
    and logged; it is not sent again until RESEND_AFTER, as if it had been."""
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
        # What it takes in the request: the text, written as a JSON string, and the
        # keys around it.
        piece = len(json.dumps(text)) + len(json.dumps([person, language, path])) + 16
        if piece > MOST_PUSH_BYTES:
            log.warning("%s is too big to send the front door; it is left out.", path)
            continue
        if sent and size + piece > MOST_PUSH_BYTES:
            bodies.append(json.dumps(sent).encode("utf-8"))
            sent, size = {}, 0
        at = (
            sent.setdefault("data", {})
            if person is None
            else sent.setdefault("views", {}).setdefault(person, {})
        )
        at.setdefault(language, {})[path] = text
        size += piece
    if sent:
        bodies.append(json.dumps(sent).encode("utf-8"))
    return bodies


def _fitting(answers: Mapping[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    """As many of `answers` (by item id, oldest first) as a turn takes: up to half of
    MOST_PUSH_BYTES, and at least the first, as each is kept well under that (see
    queue.MOST_ANSWER_BYTES)."""
    fitting: dict[str, dict[str, object]] = {}
    size = 0
    for item_id, answer in answers.items():
        size += len(json.dumps(answer)) + len(item_id) + 8
        if fitting and size > MOST_PUSH_BYTES // 2:
            break
        fitting[item_id] = answer
    return fitting


def _data_of(who: str) -> ViewData:
    """The data of the view of `who`, as the front door names them: the public
    view's, for ANYONE; the owner's, as hearth names them; or a friend's."""
    if who == ANYONE:
        return PUBLIC_DATA
    return OWNER_DATA if who == KEEPER else FRIEND_DATA


def _shell_of(said: Mapping[str, object]) -> str | None:
    """The version of the shell the front door says it has (`said`, its answer to
    the shell or the data), or None if it has none."""
    version = said.get("shell")
    return version if isinstance(version, str) else None


def _paintings_of(said: Mapping[str, object]) -> set[int] | None:
    """The numbers of the paintings the front door says it has (`said`, its answer
    to the shell), or None if it does not say, so none is sent it."""
    numbers = said.get("paintings")
    if not isinstance(numbers, list):
        return None
    return {n for n in numbers if is_whole(n)}


def _answer(answer: bytes) -> dict[str, object] | None:
    """The front door's answer, as the JSON object it sends, or None if it is not
    one (nested too deep to read, too)."""
    try:
        said = json.loads(answer)
    except ValueError, RecursionError:
        return None
    return said if isinstance(said, dict) else None


def _answerable(item: object) -> bool:
    """Whether `item`, as the front door gave it, has an id its answer can go back
    by (see queue.ITEM_ID)."""
    item_id = item.get("id") if isinstance(item, dict) else None
    return isinstance(item_id, str) and ITEM_ID.fullmatch(item_id) is not None
