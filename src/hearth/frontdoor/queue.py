"""Doing what came in at the front door: the items hearth is given at each of its
turns at the front door's queue (see sending, and the front door's store.php), each
one of the app's actions, asked by the owner or by a friend, done here as the
owner's page does it; or the owner's page's data asked with a search or a question
(READS), made here as the owner's page makes it.

Everything from the front door is checked before anything is done with it. An item
has an id as the front door makes them; it is one of the app's actions
(APP_ACTIONS, sent with POST), or of those asked at the front door alone
(DOOR_ACTIONS: an invite, a new link), asked by the owner, or by a friend, who may
only leave a note or a gift (FRIEND_ACTIONS), and only as themselves (as the
owner's notes from the door are the owner's own), or by someone the front door does
not name (SOMEONE), which is only ever a gift a friend left anonymously
(ANONYMOUS_ACTIONS), whose giver the front door keeps to itself; or one of READS
(GET), asked by the owner
alone; in a language the pages have; with no more fields, all text, than a form
sends. One of the owner's forms (not a read) is done only if a device of theirs
signed it, and the form that pairs a device (PAIR) does that alone (see devices).
It is done as the owner's page does it, with the same checks, in the
asker's language, and answered as the page is answered: with its status, and its
body, which says what was done, or why it was refused, or is the page's data; a
friend's is said to them ("Your note will be in the mailbox..."), and so is
someone's.
Anything else is answered refused, and never done; an item with no id its answer
could go back by is left be.

Each item is done once: what it wrote and the record of its answer (see Answers) go
in together, so one given again, as after an answer that went astray, is answered as
before and not done again. Its answer is sent until the front door has it, and
forgotten a day after that.
"""

import json
import logging
import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from http import HTTPStatus

from hearth import storage
from hearth.frontdoor.devices import PAIR, Device, Devices, NotTaken, Unsigned
from hearth.languages import ENGLISH, LANGUAGES
from hearth.mail.people import KEEPER, SOMEONE
from hearth.site.api.shared import Action, Data, Refused, refusal, status_words
from hearth.site.context import PageContext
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

# An answer to an item, as the front door keeps it: its status, and its body, as
# hearth's own page would have answered.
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


def do_item(context: PageContext, conn: sqlite3.Connection, item: object) -> None:
    """Do `item`, as the front door gave it, through `conn`, as the owner's page
    whose context is `context` would (see the module), and keep its answer to send,
    all in one transaction; or, if it was done before, send its answer again.
    Raises sqlite3.Error if the database cannot be written just now, having done
    nothing, so it is done when it is given again."""
    item_id = item.get("id") if isinstance(item, dict) else None
    if (
        not isinstance(item, dict)
        or not isinstance(item_id, str)
        or not ITEM_ID.fullmatch(item_id)
    ):
        log.warning(
            "The front door gave hearth an item with no id to answer it by; it is "
            "left be."
        )
        return
    language = item.get("language")
    if not (isinstance(language, str) and language in LANGUAGES):
        language = ENGLISH
    person = item.get("person")
    if isinstance(person, str) and person != KEEPER:
        # A friend's, done as their own page at the front door would (see
        # PageContext.friend), so what it says is said to them; someone's, as the
        # public view would, as no one is named.
        friend = None if person == SOMEONE else person
        asked = replace(
            context, visitor=True, door=False, friend=friend, language=language
        )
    else:
        asked = replace(context, visitor=False, language=language)
    answers = Answers(conn)
    with storage.transaction(conn):
        if answers.answer(item_id) is not None:
            answers.send_again(item_id)
            return
        answer = _answer(asked, conn, item)
        if len(json.dumps(answer)) > MOST_ANSWER_BYTES:
            # Too big for the front door to take, it would stop every answer
            # after it: what it did stays done, and it says it is too big.
            log.warning(
                "The answer to %r from the front door is too big to send back; it "
                "says so in its place.",
                item.get("kind"),
            )
            answer = _refused(
                refusal(asked.words, HTTPStatus.INTERNAL_SERVER_ERROR, "too_big")
            )
        answers.keep(item_id, answer, real_clock(context.clock).now())
    asker = {KEEPER: "the owner", SOMEONE: "someone"}.get(person, "a friend")
    log.info(
        "From the front door, %r for %s: %s.", item.get("kind"), asker, answer["status"]
    )


def _answer(
    context: PageContext, conn: sqlite3.Connection, item: Mapping[str, object]
) -> Answer:
    """The answer to `item`, done through `conn` as the page would do it, or, for a
    read, made as the page would make it; or refused, and then not done, if it is
    not an item hearth can do (see the module)."""
    kind, person, fields = item.get("kind"), item.get("person"), item.get("fields")
    language, method = item.get("language"), item.get("method", "POST")
    reads = method == "GET"
    action = _action(kind) if isinstance(kind, str) and not reads else None
    pairs = kind == PAIR and not reads
    if not (
        isinstance(language, str)
        and language in LANGUAGES
        and method in ("POST", "GET")
        and isinstance(kind, str)
        and (kind in READS if reads else action is not None or pairs)
        and isinstance(person, str)
        and (person == KEEPER or (not reads and kind in _friends_actions(person)))
        and is_form(fields)
        # No longer than a form could be, as JSON.
        and len(json.dumps(fields).encode("utf-8")) <= MAX_BODY_BYTES
    ):
        return _refused(refusal(context.words, HTTPStatus.BAD_REQUEST, "status.400"))
    if person == KEEPER and not reads:
        # Only what a device of the owner's signed is theirs (see devices).
        now = real_clock(context.clock).now()
        try:
            device, fields = Devices(conn).signer(kind, fields, now)
        except NotTaken as error:
            status, key = NOT_TAKEN[error.why]
            return _refused(refusal(context.words, status, key))
        if pairs:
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
    act, what = action if action is not None else (None, "make the page's data")
    try:
        with storage.transaction(conn):
            if act is None:
                query = {name: [value] for name, value in fields.items()}
                body = APP_DATA[kind](context, query)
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


def _action(kind: str) -> tuple[Action, str] | None:
    """What doing an item of `kind` is: one of the app's actions, or of those asked
    at the front door alone, with what it is, for the log; or None."""
    return APP_ACTIONS.get(kind) or DOOR_ACTIONS.get(kind)
