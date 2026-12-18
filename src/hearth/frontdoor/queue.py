"""Doing what came in at the front door's queue, as the asker's page would and with
its checks: a friend may only leave a note or a gift, as themselves; the owner's
forms only if a paired device signed them; anything else is refused. Each item is
done once, so one given again gets the same answer.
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
from hearth.frontdoor.devices import PAIR, Device, Devices, FormNotTaken, Unsigned
from hearth.languages import ENGLISH, LANGUAGES
from hearth.mail.people import KEEPER, SOMEONE
from hearth.site.api.shared.page import Action, Data, Refused, refusal, status_words
from hearth.site.context import PageContext, Viewer
from hearth.site.routes import (
    ANONYMOUS_ACTIONS,
    APP_ACTIONS,
    APP_DATA,
    DOOR_ACTIONS,
    FRIEND_ACTIONS,
    OWNERS_DATA,
)
from hearth.site.web import MAX_BODY_BYTES, is_form
from hearth.site.words import Words
from hearth.storage import db_time
from hearth.toml_files import is_one_of

# What an item's id looks like, as the front door makes them; and how long an
# answer the front door has is remembered.
ITEM_ID = re.compile(r"[0-9a-f]{32}")
DELIVERED_KEPT_FOR = timedelta(days=1)
# The most an answer may be as JSON, in bytes: half the front door's MOST_ANSWER_BYTES,
# as its JSON can be longer (it writes "/" as "\/"). One longer goes as a refusal.
MOST_ANSWER_BYTES = 256 * 1024
# The status and wording ("errors.<key>") for an owner's form not taken, by why.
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
    """hearth's answers to front door items, by the item's id (front_door_answers)."""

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
        """Every answer the front door does not have yet, by item id, oldest first."""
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
        """Send `item_id`'s answer again, as the front door gave the item again."""
        with storage.transaction(self.conn):
            self.conn.execute(
                "UPDATE front_door_answers SET delivered_at = NULL WHERE id = ?",
                (item_id,),
            )


@dataclass(frozen=True, slots=True)
class Ask:
    """What an item asks: an action, PAIR, or a read of OWNERS_DATA (`reads`, a GET);
    `person` is KEEPER, SOMEONE or a friend's id."""

    kind: str
    person: str
    reads: bool
    fields: Mapping[str, str]

    @classmethod
    def read(cls, given: Mapping[str, object]) -> Self | None:
        """What `given` asks, or None if hearth cannot do it."""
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
        """The action and what it is, for the log; None for a read or a pairing."""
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
            known = self.kind in OWNERS_DATA
        else:
            known = self.action is not None or self.pairs
        theirs = self.person == KEEPER or (
            not self.reads and self.kind in _friends_actions(self.person)
        )
        return known and theirs


@dataclass(frozen=True, slots=True)
class Item:
    """An item from the front door's queue; `asks` is None if hearth refuses it, and
    `kind` and `person` are as given, for the log."""

    id: str
    language: str
    asks: Ask | None
    kind: str | None = None
    person: str | None = None

    @classmethod
    def read(cls, given: object) -> Self | None:
        """The item `given`; None if it has no id to answer it by."""
        if not isinstance(given, dict):
            return None
        item_id, language = given.get("id"), given.get("language")
        if not (isinstance(item_id, str) and ITEM_ID.fullmatch(item_id)):
            return None
        if not is_one_of(language, LANGUAGES):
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
    """Do `item` and keep its answer, in one transaction, or send the answer again if it
    was done before. Raises sqlite3.Error, having done nothing, if it cannot write."""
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
        answer = _answer_to(asked, conn, asks)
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
        answers.keep(item.id, answer, context.clock.real.now())
    asker = {KEEPER: "the owner", SOMEONE: "someone"}.get(item.person, "a friend")
    log.info("From the front door, %r for %s: %s.", item.kind, asker, answer["status"])


def _answer_to(
    context: PageContext, conn: sqlite3.Connection, asks: Ask | None
) -> Answer:
    """The answer to `asks`, as the page would give it; refused if hearth cannot."""
    if asks is None:
        return _refused(refusal(context.words, HTTPStatus.BAD_REQUEST, "status.400"))
    person, fields = asks.person, asks.fields
    if person == KEEPER and not asks.reads:
        # Only what a device of the owner's signed is theirs (see devices).
        now = context.clock.real.now()
        try:
            device, fields = Devices(conn).signer(asks.kind, fields, now)
        except FormNotTaken as error:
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
        # And the owner: writing as a friend is only for trying notes on this machine.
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
    """The answer for a refusal, as the page would have given it."""
    return {"status": int(refused.status), "body": refused.body()}


def _paired(words: Words, device: Device) -> Data:
    """The answer to a pairing: that it is paired, and the device id the app keeps."""
    return {
        "said": words.say("friends.device_paired", name=device.name),
        "device": str(device.id),
    }


def _friends_actions(person: str) -> frozenset[str]:
    """What a friend (FRIEND_ACTIONS) or someone unnamed (ANONYMOUS_ACTIONS) may ask."""
    return ANONYMOUS_ACTIONS if person == SOMEONE else FRIEND_ACTIONS
