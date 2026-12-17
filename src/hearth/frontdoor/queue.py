"""Doing what came in at the front door: the items hearth is given at its turns at
the front door's queue (see sending), each done as the asker's page does it, with
the same checks, in their language, and answered as the page is.

Everything from the front door is checked first. An item has an id as the front
door makes them; it is one of the app's actions (APP_ACTIONS, POST), of the front
door's own (DOOR_ACTIONS), or one of READS (GET, the owner's alone); its language
is one the pages have, and its fields no more than a form sends. A friend may only
leave a note or a gift (FRIEND_ACTIONS), as themselves, as the owner at the door
writes only as the owner; someone the front door does not name (SOMEONE), only a
gift a friend left anonymously (ANONYMOUS_ACTIONS). The owner's forms are done only
if a device of theirs signed them, and PAIR pairs one (see devices). Anything else
is refused and never done; an item with no id to answer it by is left be.

Each item is done once: what it wrote and its answer go in together, so one given
again, as after an answer that went astray, is answered as before. An answer is
sent until the front door has it, and forgotten a day after that.
"""

import json
import logging
import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Self

from hearth import storage
from hearth.frontdoor.devices import PAIR, Device, Devices, NotTaken, Unsigned
from hearth.languages import ENGLISH, LANGUAGES
from hearth.mail.people import KEEPER, SOMEONE
from hearth.site.api.shared import Action, Data, Refused, refusal, status_words
from hearth.site.context import PageContext, Viewer
from hearth.site.web import (
    ANONYMOUS_ACTIONS,
    APP_ACTIONS,
    APP_DATA,
    DOOR_ACTIONS,
    FRIEND_ACTIONS,
    MAX_BODY_BYTES,
    is_form,
)
from hearth.site.words import Words
from hearth.storage import db_time
from hearth.town.clock import real_clock

# What an item's id looks like, as the front door makes them; the pages' data the
# owner may ask for with a search or a question, by its path in APP_DATA; and how
# long an answer the front door has is remembered.
ITEM_ID = re.compile(r"[0-9a-f]{32}")
READS = frozenset({"/api/note", "/api/friends"})
DELIVERED_KEPT_FOR = timedelta(days=1)
# The most an answer may take as JSON, in bytes: half what the front door takes
# (its MOST_ANSWER_BYTES), as it measures an answer by its own JSON, which can be
# longer than hearth's (it writes "/" as "\/"). One longer goes as a refusal.
MOST_ANSWER_BYTES = 256 * 1024
# What the owner is told when a form of theirs is not taken from their device, by
# why (see devices): the status, and the wording at "errors.<key>".
NOT_TAKEN: Mapping[Unsigned, tuple[HTTPStatus, str]] = {
    "unpaired": (HTTPStatus.FORBIDDEN, "device.unpaired"),
    "code": (HTTPStatus.FORBIDDEN, "device.code"),
    "clock": (HTTPStatus.FORBIDDEN, "device.clock"),
    "unreadable": (HTTPStatus.BAD_REQUEST, "status.400"),
}

log = logging.getLogger(__name__)

# An answer to an item: its status and body, as hearth's own page would answer.
type Answer = dict[str, object]


class Answers:
    """hearth's answers to what came in at the front door, each by the front door's
    id for the item (the front_door_answers table)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def answer(self, item_id: str) -> Answer | None:
        """The answer to the item `item_id`, or None if it has not been done."""
        row = self.conn.execute(
            "SELECT answer FROM front_door_answers WHERE id = ?", (item_id,)
        ).fetchone()
        return json.loads(row["answer"]) if row is not None else None

    def keep(self, item_id: str, answer: Answer, at: datetime) -> None:
        """Keep the answer to the item `item_id`, done `at`, to be sent."""
        with storage.transaction(self.conn):
            self.conn.execute(
                "INSERT INTO front_door_answers (id, answer, done_at) VALUES (?, ?, ?)",
                (item_id, json.dumps(answer), db_time(at)),
            )

    def to_send(self) -> dict[str, Answer]:
        """Every answer the front door does not have yet, by its item's id, oldest
        first."""
        rows = self.conn.execute(
            "SELECT id, answer FROM front_door_answers WHERE delivered_at IS NULL "
            "ORDER BY done_at, id"
        )
        return {row["id"]: json.loads(row["answer"]) for row in rows}

    def delivered(self, item_ids: Iterable[str], at: datetime) -> None:
        """The front door has the answers to `item_ids` as of `at`; and those it has
        had for DELIVERED_KEPT_FOR are forgotten."""
        with storage.transaction(self.conn):
            self.conn.executemany(
                "UPDATE front_door_answers SET delivered_at = ? "
                "WHERE id = ? AND delivered_at IS NULL",
                [(db_time(at), item_id) for item_id in item_ids],
            )
            self.conn.execute(
                "DELETE FROM front_door_answers WHERE delivered_at <= ?",
                (db_time(at - DELIVERED_KEPT_FOR),),
            )

    def send_again(self, item_id: str) -> None:
        """Send the answer to the item `item_id` again: the front door gave the item
        again, so it does not have it."""
        with storage.transaction(self.conn):
            self.conn.execute(
                "UPDATE front_door_answers SET delivered_at = NULL WHERE id = ?",
                (item_id,),
            )


@dataclass(frozen=True, slots=True)
class Ask:
    """What an item hearth can do asks: `kind`, one of the app's actions, the front
    door's own or PAIR, or for the owner one of READS (`reads`, a GET); by `person`,
    KEEPER, SOMEONE or a friend's id; with a form's `fields`."""

    kind: str
    person: str
    reads: bool
    fields: Mapping[str, str]

    @classmethod
    def read(cls, given: Mapping[str, object]) -> Self | None:
        """What `given` asks, or None if hearth cannot do it (see the module)."""
        kind, person = given.get("kind"), given.get("person")
        fields, language = given.get("fields"), given.get("language")
        method = given.get("method", "POST")
        if not (
            isinstance(language, str)
            and language in LANGUAGES
            and method in ("POST", "GET")
            and isinstance(kind, str)
            and isinstance(person, str)
            and is_form(fields)
            # No longer than a form could be, as JSON.
            and len(json.dumps(fields).encode("utf-8")) <= MAX_BODY_BYTES
        ):
            return None
        asks = cls(kind, person, method == "GET", fields)
        return asks if asks.allowed else None

    @property
    def action(self) -> tuple[Action, str] | None:
        """What doing it is, one of the app's actions or the front door's own, with
        what it is, for the log; None for a read or a pairing."""
        if self.reads:
            return None
        return APP_ACTIONS.get(self.kind) or DOOR_ACTIONS.get(self.kind)

    @property
    def pairs(self) -> bool:
        return self.kind == PAIR and not self.reads

    @property
    def allowed(self) -> bool:
        """Whether it is one hearth does, and its person may ask it."""
        if self.reads:
            known = self.kind in READS
        else:
            known = self.action is not None or self.pairs
        theirs = self.person == KEEPER or (
            not self.reads and self.kind in _friends_actions(self.person)
        )
        return known and theirs


@dataclass(frozen=True, slots=True)
class Item:
    """An item from the front door's queue, read once: its `id` to answer it by,
    the `language` to answer in (ENGLISH if it names none the pages have), and what
    it `asks`, or None if hearth cannot do it, and it is refused. `kind` and
    `person` are as given, if text, for the log."""

    id: str
    language: str
    asks: Ask | None
    kind: str | None = None
    person: str | None = None

    @classmethod
    def read(cls, given: object) -> Self | None:
        """`given`, as the front door gave it; None if it has no id to answer it
        by."""
        if not isinstance(given, dict):
            return None
        item_id, language = given.get("id"), given.get("language")
        if not (isinstance(item_id, str) and ITEM_ID.fullmatch(item_id)):
            return None
        if not (isinstance(language, str) and language in LANGUAGES):
            language = ENGLISH
        kind, person = given.get("kind"), given.get("person")
        return cls(
            item_id,
            language,
            Ask.read(given),
            kind if isinstance(kind, str) else None,
            person if isinstance(person, str) else None,
        )


def do_item(context: PageContext, conn: sqlite3.Connection, item: Item) -> None:
    """Do `item` as its asker's page would, and keep its answer to send, in one
    transaction; or, if it was done before, send its answer again. Raises
    sqlite3.Error, having done nothing, if the database cannot be written just now,
    so it is done when given again."""
    # As the asker's own page at the front door: what a friend's says is said to
    # them, and someone's is the public view's.
    asks = item.asks
    viewer = context.viewer if asks is None else Viewer.at_front_door(asks.person)
    asked = replace(context, viewer=viewer, language=item.language)
    answers = Answers(conn)
    with storage.transaction(conn):
        if answers.answer(item.id) is not None:
            answers.send_again(item.id)
            return
        answer = _answer(asked, conn, asks)
        if len(json.dumps(answer)) > MOST_ANSWER_BYTES:
            # Too big for the front door to take, it would stop every answer
            # after it: what it did stays done, and it says it is too big.
            log.warning(
                "The answer to %r from the front door is too big to send back; it "
                "says so in its place.",
                item.kind,
            )
            answer = _refused(
                refusal(asked.words, HTTPStatus.INTERNAL_SERVER_ERROR, "too_big")
            )
        answers.keep(item.id, answer, real_clock(context.clock).now())
    asker = {KEEPER: "the owner", SOMEONE: "someone"}.get(item.person, "a friend")
    log.info("From the front door, %r for %s: %s.", item.kind, asker, answer["status"])


def _answer(context: PageContext, conn: sqlite3.Connection, asks: Ask | None) -> Answer:
    """The answer to what an item `asks`, done or made as the page would; or
    refused, and not done, if hearth cannot do it."""
    if asks is None:
        return _refused(refusal(context.words, HTTPStatus.BAD_REQUEST, "status.400"))
    person, fields = asks.person, asks.fields
    if person == KEEPER and not asks.reads:
        # Only what a device of the owner's signed is theirs (see devices).
        now = real_clock(context.clock).now()
        try:
            device, fields = Devices(conn).signer(asks.kind, fields, now)
        except NotTaken as error:
            status, key = NOT_TAKEN[error.why]
            return _refused(refusal(context.words, status, key))
        if asks.pairs:
            return {
                "status": int(HTTPStatus.OK),
                "body": _paired(context.words, device),
            }
    if person != KEEPER:
        # A friend writes as themselves, whoever the note says it is from, and
        # someone as no one named.
        fields = {**fields, "from": person}
    elif "from" in fields:
        # And so does the owner at the front door: writing as a friend is for
        # trying friends' notes on this machine, and a note in a friend's name from
        # the door would not be theirs.
        fields = {**fields, "from": KEEPER}
    act, what = asks.action or (None, "make the page's data")
    try:
        with storage.transaction(conn):
            if act is None:
                query = {name: [value] for name, value in fields.items()}
                body = APP_DATA[asks.kind](context, query)
            else:
                body = act(context, conn, fields)
    except Refused as refused:
        return _refused(refused)
    except sqlite3.Error, storage.StorageError:
        raise
    # An item hearth cannot do by a fault of its own is answered as the page would
    # be, rather than given and failing again every second.
    except Exception:
        log.exception("Could not %s, as the front door asked.", what)
        failed = HTTPStatus.INTERNAL_SERVER_ERROR
        return _refused(Refused(failed, [status_words(context.words, failed)]))
    return {"status": int(HTTPStatus.OK), "body": body}


def _refused(refused: Refused) -> Answer:
    """The answer saying why an item was refused, with its status, as the page would
    have answered."""
    return {"status": int(refused.status), "body": refused.body()}


def _paired(words: Words, device: Device) -> Data:
    """What hearth says to the form that paired `device`: so, and its id, which the
    app keeps with its key."""
    return {
        "said": words.say("friends.device_paired", name=device.name),
        "device": str(device.id),
    }


def _friends_actions(person: str) -> frozenset[str]:
    """What `person`, not the owner, may ask: a friend, FRIEND_ACTIONS; someone the
    front door does not name, ANONYMOUS_ACTIONS."""
    return ANONYMOUS_ACTIONS if person == SOMEONE else FRIEND_ACTIONS
