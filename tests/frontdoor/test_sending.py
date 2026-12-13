"""Sending the front door the public view (see frontdoor.sending), to a front door
faked here, which checks every request as the real one does."""

import base64
import gzip
import hashlib
import hmac
import json
import logging
import re
import time
from dataclasses import dataclass, replace
from datetime import timedelta

import pytest
from fakes import APP_PAGE, APP_SCRIPT, APP_STYLES, NOW, RESIDENT, TOWN, built_app
from front_door import NEEDS_PHP, SECRET, door_constant, item, paired_device

from hearth import storage
from hearth.cli import build_parser
from hearth.config import (
    DEFAULT_FRIEND_GIFTS_A_DAY,
    DEFAULT_FRIEND_NOTES_A_DAY,
    PROJECT_ROOT,
    FriendLimits,
)
from hearth.frontdoor import sending as sending_module
from hearth.frontdoor.sending import (
    ANYONE,
    DATA_PATH,
    MOST_PAINTINGS_A_ROUND,
    MOST_TURNS,
    MOST_WANTED,
    PACKED_TYPE,
    PAINTING_PATH,
    QUEUE_PATH,
    RESEND_AFTER,
    SHELL_PATH,
    TOWN_STATE,
    Sender,
    door_words,
    packed,
    shell,
)
from hearth.languages import LANGUAGES
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.making.works import Works
from hearth.site.context import PageContext, load_page_context
from hearth.site.web import (
    FRIEND_DATA,
    MONTH_PATHS,
    OWNER_DATA,
    PUBLIC_DATA,
    BuiltApp,
    served_version,
)
from hearth.town.clock import ManualClock

EVERYTHING = {(language, path) for language in LANGUAGES for path in PUBLIC_DATA}
TOWN_STATES = {(language, TOWN_STATE) for language in LANGUAGES}


class FakeFrontDoor:
    """A front door that checks each request as the real one does (signed with the
    secret, and later than the last), keeps what it is sent, and answers with the
    version of the shell it has; or, while `down`, cannot be reached, or, while
    `refusing` is a status, refuses with it. After `up_for` more requests, if it is
    given, it goes down.

    At hearth's turns at its queue, kept apart from what it is sent to serve (each
    turn's answers in `turns`, and the friends it named as revoked in `revoked`), it
    keeps each answer once (in `answers`), unless it is `forgetful`, gives what in
    its `queue` has no answer yet, and says who is `watching` (the owner, as hearth
    names them, and friends by id), and which months of earlier letters are
    `wanted` (each by whom, and its path).

    It keeps the numbers of the paintings it is sent, in `paintings`, and says
    which it has when it takes the shell; unless `paintings` is None, as a front
    door that keeps none says nothing of them."""

    def __init__(self) -> None:
        self.shell: str | None = None
        self.paintings: list[int] | None = []
        self.sent: list[tuple[str, dict]] = []
        self.last_at = 0
        self.down = False
        self.refusing: int | None = None
        self.up_for: int | None = None
        self.queue: list[dict] = []
        self.answers: dict[str, dict] = {}
        self.turns: list[dict] = []
        self.revoked: list[str] = []
        self.forgetful = False
        self.watching: list[str] = []
        self.wanted: list[object] = []

    def __call__(self, path, body, headers):
        if self.up_for is not None:
            self.down = self.up_for == 0
            self.up_for = max(self.up_for - 1, 0)
        if self.down:
            raise ConnectionRefusedError("no one is there")
        at = int(headers["X-Hearth-Time"])
        signed = f"{at}\n{path}\n".encode() + body
        expected = hmac.new(SECRET.encode(), signed, hashlib.sha256).hexdigest()
        assert headers["X-Hearth-Signature"] == expected
        assert headers["Content-Type"] == PACKED_TYPE
        assert at > self.last_at
        self.last_at = at
        if self.refusing is not None:
            return self.refusing, b'{"refused": "not signed"}'
        sent = json.loads(unpacked(body))
        if path == QUEUE_PATH:
            self.turns.append(sent["answers"])
            self.revoked = sent["revoked"]
            if not self.forgetful:
                for item_id, answer in sent["answers"].items():
                    self.answers.setdefault(item_id, answer)
            waiting = [item for item in self.queue if item["id"] not in self.answers]
            said = {
                "waiting": waiting,
                "watching": self.watching,
                "wanted": self.wanted,
            }
            return 200, json.dumps(said).encode()
        self.sent.append((path, sent))
        said: dict[str, object] = {}
        if path == SHELL_PATH:
            self.shell = sent["version"]
            if self.paintings is not None:
                said["paintings"] = list(self.paintings)
        if path == PAINTING_PATH and self.paintings is not None:
            self.paintings.append(sent["number"])
        return 200, json.dumps({"shell": self.shell, **said}).encode()

    def paths(self) -> list[str]:
        return [path for path, _ in self.sent]

    def data(self) -> set[tuple[str, str]]:
        """Each language and path in the last data sent."""
        path, sent = self.sent[-1]
        assert path == DATA_PATH
        return {(lang, at) for lang, paths in sent["data"].items() for at in paths}


def unpacked(body):
    """What hearth packed into `body` (see sending.packed), as the front door
    unpacks it."""
    return gzip.decompress(base64.urlsafe_b64decode(body + b"=" * (-len(body) % 4)))


def test_what_is_sent_is_packed_in_letters_and_digits_alone():
    body = json.dumps({"page": "<script>select 1; ${x}</script>"}).encode()
    sent = packed(body)
    assert re.fullmatch(rb"[A-Za-z0-9_-]+", sent)
    assert unpacked(sent) == body


class Ticking:
    """A clock in seconds that moves only when told to, as time.monotonic counts."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class Sending:
    conn: object
    context: PageContext
    app: BuiltApp
    clock: ManualClock
    ticking: Ticking
    door: FakeFrontDoor
    sender: Sender

    def tick(self, seconds: float = 1.0) -> None:
        """Let `seconds` pass, in the town and for the sender alike."""
        self.clock.advance(timedelta(seconds=seconds))
        self.ticking.now += seconds


@pytest.fixture
def sending(tmp_path):
    """A database, with the owner's device the tests' items are signed by paired in
    it (see front_door.item), the owner's page context, the app built, and a sender
    sending them to a front door faked here."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    paired_device(conn)
    clock = ManualClock(NOW)
    context = load_page_context(path, TOWN, RESIDENT, clock, allowance=3.0)
    app = built_app(tmp_path / "dist")
    door, ticking = FakeFrontDoor(), Ticking()
    sender = Sender(
        "http://127.0.0.1:8780", SECRET, context, app, post=door, clock=ticking
    )
    yield Sending(conn, context, app, clock, ticking, door, sender)
    conn.close()


# --- What is sent ------------------------------------------------------------------


def test_the_shell_goes_first_then_the_public_view_in_every_language(sending):
    sending.sender.send_round()
    assert sending.door.paths() == [SHELL_PATH, DATA_PATH]
    context, app = sending.context, sending.app
    version = served_version(context, app)
    assert sending.door.sent[0][1] == {
        "version": version,
        "page": APP_PAGE.decode(),
        "files": {
            "/assets/index-abc.css": APP_STYLES.decode(),
            "/assets/index-abc.js": APP_SCRIPT.decode(),
        },
        "stylesheet": context.stylesheet.decode(),
        "art": context.art.decode(),
        "map": context.town_map.decode(),
        "words": door_words(context),
        # How many notes, and how many gifts, a friend may leave in a day, which the
        # door counts.
        "notes_a_day": DEFAULT_FRIEND_NOTES_A_DAY,
        "gifts_a_day": DEFAULT_FRIEND_GIFTS_A_DAY,
    }
    # Made as the public view makes it, with the version of what it serves.
    public = replace(context, visitor=True, version=version)
    data = sending.door.sent[1][1]["data"]
    assert sending.door.data() == EVERYTHING
    for language, path in EVERYTHING:
        made = PUBLIC_DATA[path](replace(public, language=language))
        assert data[language][path] == json.dumps(made)
    frame = json.loads(data["ja"]["/api/frame"])
    assert (frame["version"], frame["lang"]) == (version, "ja")
    assert "/note" not in [link["path"] for link in frame["menu"]]


def test_the_shell_says_how_many_notes_and_gifts_a_friend_may_leave_as_set(sending):
    context = replace(sending.context, friends=FriendLimits(notes=5, gifts=1))
    sent = shell(context, sending.app)
    assert (sent["notes_a_day"], sent["gifts_a_day"]) == (5, 1)


def painted(sending, tmp_path, count):
    """`count` paintings kept, each with its picture, and a sender that knows where
    their pictures are: their numbers, and the sender."""
    folder = tmp_path / "paintings"
    folder.mkdir(exist_ok=True)
    works, numbers = Works(sending.conn), []
    for number in range(count):
        work = works.painting(
            "a sketch",
            f"Sun {number}",
            "the sun",
            "circle 1 1 1 fill #000",
            NOW,
            "workshop",
        )
        (folder / f"{work.id}.webp").write_bytes(b"RIFF " + bytes([work.id]))
        numbers.append(work.id)
    context = replace(sending.context, paintings_folder=folder)
    sender = Sender(
        "http://127.0.0.1:8780",
        SECRET,
        context,
        sending.app,
        post=sending.door,
        clock=sending.ticking,
    )
    return numbers, sender


def test_its_paintings_go_once_each_before_the_data_that_shows_them(sending, tmp_path):
    [number], sender = painted(sending, tmp_path, 1)
    sender.send_round()
    assert sending.door.paths() == [SHELL_PATH, PAINTING_PATH, DATA_PATH]
    sent = sending.door.sent[1][1]
    assert sent == {
        "number": number,
        "picture": base64.b64encode(b"RIFF " + bytes([number])).decode(),
    }
    # Sent once: not again, though the data is.
    sending.tick(RESEND_AFTER)
    sender.send_round()
    assert sending.door.paths().count(PAINTING_PATH) == 1


def test_only_the_paintings_the_front_door_does_not_have_go_a_few_a_round(
    sending, tmp_path
):
    numbers, sender = painted(sending, tmp_path, MOST_PAINTINGS_A_ROUND + 2)
    sending.door.paintings = [numbers[0]]
    sender.send_round()
    first = [
        sent["number"] for path, sent in sending.door.sent if path == PAINTING_PATH
    ]
    assert first == numbers[1 : MOST_PAINTINGS_A_ROUND + 1]
    # The rest with the rest of the data, a round later.
    sending.tick()
    sender.send_round()
    sending.tick()
    sender.send_round()
    assert sorted(sending.door.paintings) == numbers


def test_a_front_door_that_says_nothing_of_paintings_is_sent_none(sending, tmp_path):
    _, sender = painted(sending, tmp_path, 1)
    sending.door.paintings = None
    sender.send_round()
    assert PAINTING_PATH not in sending.door.paths()


def test_after_a_failure_it_asks_again_which_paintings_the_front_door_has(
    sending, tmp_path
):
    numbers, sender = painted(sending, tmp_path, 1)
    sender.send_round()
    # The front door started afresh, with none kept.
    sending.door.down = True
    sender.send_round()
    sending.door.down = False
    sending.door.paintings = []
    sending.tick()
    sender.send_round()
    assert sending.door.paintings == numbers
    assert sending.door.paths().count(PAINTING_PATH) == 2


def test_only_what_changed_is_sent_again(sending):
    sending.sender.send_round()
    sent = len(sending.door.sent)
    # Nothing changed, so nothing is sent.
    sending.sender.send_round()
    sending.sender.send_round()
    assert len(sending.door.sent) == sent
    # A second on, the town's state has changed. Of the rest, only the Town page's
    # panels have, as they give the moment it is to the second; the others only say
    # they were made a second later, which is not a change.
    sending.tick()
    sending.sender.send_round()
    assert sending.door.paths()[sent:] == [DATA_PATH]
    assert sending.door.data() == TOWN_STATES
    sending.sender.send_round()
    assert sending.door.paths()[sent:] == [DATA_PATH, DATA_PATH]
    assert sending.door.data() == {(language, "/api/town") for language in LANGUAGES}


def test_the_town_s_state_is_made_every_round_and_the_rest_every_other(
    sending, monkeypatch
):
    made = []

    def counted(path, make):
        def making(context):
            made.append(path)
            return make(context)

        return making

    for path, make in list(PUBLIC_DATA.items()):
        monkeypatch.setitem(PUBLIC_DATA, path, counted(path, make))
    for _ in range(3):
        sending.sender.send_round()
    per_language = len(LANGUAGES)
    assert made.count(TOWN_STATE) == 3 * per_language
    assert made.count("/api/details") == 2 * per_language


def test_what_has_not_changed_is_sent_again_within_a_minute(sending):
    sending.sender.send_round()
    sent = len(sending.door.sent)
    sending.ticking.now += RESEND_AFTER - 1
    sending.sender.send_round()
    sending.sender.send_round()
    assert len(sending.door.sent) == sent
    # The town's state is made every round, so is sent again first, and the rest
    # in the round after.
    sending.ticking.now += 1
    sending.sender.send_round()
    assert sending.door.paths()[sent:] == [DATA_PATH]
    assert sending.door.data() == TOWN_STATES
    sending.sender.send_round()
    assert sending.door.paths()[sent:] == [DATA_PATH, DATA_PATH]
    assert sending.door.data() == EVERYTHING - TOWN_STATES
    assert RESEND_AFTER < 60


def test_the_shell_is_sent_again_when_the_front_door_has_another(sending):
    sending.sender.send_round()
    # It started afresh, say, and has none.
    sending.door.shell = None
    sending.tick()
    sending.sender.send_round()
    sending.tick()
    sending.sender.send_round()
    assert sending.door.paths()[2:] == [DATA_PATH, SHELL_PATH, DATA_PATH]
    sending.door.shell = "another"
    sending.tick()
    sending.sender.send_round()
    sending.tick()
    sending.sender.send_round()
    assert sending.door.paths()[5:] == [DATA_PATH, SHELL_PATH, DATA_PATH]


def test_after_a_failure_everything_is_sent_again(sending, caplog):
    caplog.set_level(logging.INFO, logger="hearth.frontdoor.sending")
    sending.sender.send_round()
    sending.door.down = True
    for _ in range(2):
        sending.tick()
        sending.sender.send_round()
    sending.door.down = False
    sent = len(sending.door.sent)
    # The next round makes the town's state alone, and goes with the shell; the one
    # after makes everything, and sends the rest, though it has not changed.
    sending.sender.send_round()
    assert sending.door.paths()[sent:] == [SHELL_PATH, DATA_PATH]
    assert sending.door.data() == TOWN_STATES
    sending.sender.send_round()
    assert sending.door.data() == EVERYTHING - TOWN_STATES
    # Said once, and once more when it takes what it is sent again.
    said = [
        record.getMessage()
        for record in caplog.records
        if record.name == "hearth.frontdoor.sending"
    ]
    assert len(said) == 2
    assert said[0].startswith(
        "The front door did not take what it was sent: it cannot be reached"
    )
    assert said[1] == "The front door takes what it is sent again."


def test_a_refusal_is_a_failure_too(sending, caplog):
    sending.door.refusing = 403
    sending.sender.send_round()
    assert sending.door.sent == []
    assert "it refused what it was sent (403, 'not signed')" in caplog.text
    sending.door.refusing = None
    sending.sender.send_round()
    assert sending.door.paths() == [SHELL_PATH, DATA_PATH]
    assert sending.door.data() == TOWN_STATES


def test_it_sends_a_round_every_second_until_stopped(sending):
    sending.sender.start()
    deadline = time.monotonic() + 10
    while len(sending.door.sent) < 2 and time.monotonic() < deadline:
        time.sleep(0.02)
    sending.sender.stop()
    assert sending.door.paths()[:2] == [SHELL_PATH, DATA_PATH]
    stopped = len(sending.door.sent)
    time.sleep(1.5)
    assert len(sending.door.sent) == stopped


@pytest.mark.parametrize(
    ("kept_as", "data"),
    [("SENT_DATA", PUBLIC_DATA), ("FRIEND_DATA", FRIEND_DATA)],
)
def test_every_path_sent_is_one_the_front_door_keeps(kept_as, data):
    sent = (PROJECT_ROOT / "frontdoor" / "src" / "sent.php").read_text("utf-8")
    kept = re.search(rf"const {kept_as} = \[(.*?)\];", sent, re.DOTALL)
    assert kept is not None
    assert set(re.findall(r"'(/api/[^']*)' =>", kept[1])) == set(data)


# --- What came in at the door ------------------------------------------------------


def unread(conn):
    return [letter.text for letter in Letters(conn).unread()]


def test_every_round_hearth_takes_its_turn_at_the_queue(sending):
    sending.sender.send_round()
    sending.tick()
    sending.sender.send_round()
    assert sending.door.turns == [{}, {}]


def test_what_waits_is_done_and_its_answer_goes_back_at_once(sending):
    given = item({"note": "Hello from the door!"})
    sending.door.queue.append(given)
    sending.sender.send_round()
    answer = {"status": 200, "body": {"said": "Your note is in the mailbox."}}
    assert sending.door.turns == [{}, {given["id"]: answer}]
    assert sending.door.answers == {given["id"]: answer}
    assert unread(sending.conn) == ["Hello from the door!"]
    # Once the front door has it, it is not sent again.
    sending.sender.send_round()
    assert sending.door.turns[-1] == {}


def test_an_answer_is_sent_until_the_front_door_has_it(sending):
    given = item({"note": "Hello from the door!"})
    sending.door.queue.append(given)
    # The shell, the data and a turn that gives the note go; the turn that would
    # bring its answer does not.
    sending.door.up_for = 3
    sending.sender.send_round()
    assert sending.door.answers == {}
    sending.door.up_for, sending.door.down = None, False
    sending.sender.send_round()
    assert sending.door.turns[-1] == {
        given["id"]: {"status": 200, "body": {"said": "Your note is in the mailbox."}}
    }
    assert list(sending.door.answers) == [given["id"]]
    assert unread(sending.conn) == ["Hello from the door!"]


def test_what_the_front_door_gives_again_is_not_done_again(sending):
    given = item({"note": "Hello from the door!"})
    sending.door.queue.append(given)
    # It never keeps an answer, so gives the note at every turn.
    sending.door.forgetful = True
    sending.sender.send_round()
    assert len(sending.door.turns) == MOST_TURNS
    assert all(list(turn) == [given["id"]] for turn in sending.door.turns[1:])
    assert unread(sending.conn) == ["Hello from the door!"]


def test_every_turn_names_every_friend_whose_invite_is_revoked(sending):
    people = People(sending.conn)
    mossy = people.add("Mossy", NOW)
    people.add("Bea", NOW)
    sending.sender.send_round()
    assert sending.door.revoked == []
    people.revoke(mossy.id, NOW)
    sending.sender.send_round()
    assert sending.door.revoked == [mossy.id]


def views_sent(door, person=KEEPER):
    """Each language and path of the view of `person` (the owner, by default) in
    each push of data, in turn."""
    return [
        {
            (lang, at)
            for lang, paths in sent.get("views", {}).get(person, {}).items()
            for at in paths
        }
        for path, sent in door.sent
        if path == DATA_PATH
    ]


def pushed_view(door, person, path, language="en"):
    """What was last pushed of the view of `person` at `path` in `language`."""
    pushed = [
        sent["views"][person][language][path]
        for at, sent in door.sent
        if at == DATA_PATH
        and path in sent.get("views", {}).get(person, {}).get(language, {})
    ]
    return json.loads(pushed[-1])


def test_the_owner_s_view_is_sent_only_while_the_owner_is_watching(sending):
    everything = {(language, path) for language in LANGUAGES for path in OWNER_DATA}
    sending.sender.send_round()
    # The front door says the owner is watching at the end of a round's turn; the
    # rest of the data goes every other round.
    sending.door.watching = [KEEPER]
    for _ in range(3):
        sending.tick()
        sending.sender.send_round()
    assert views_sent(sending.door)[0] == set()
    assert everything in views_sent(sending.door)
    # Made as the owner's own page makes it, without hearth's own page's token.
    note = pushed_view(sending.door, KEEPER, "/api/note")
    frame = pushed_view(sending.door, KEEPER, "/api/frame")
    assert note["token"] == ""
    assert "/friends" in [link["path"] for link in frame["menu"]]
    # Once they are not, it stops; and all of it goes again when they come back.
    sending.door.watching = []
    for _ in range(3):
        sending.tick()
        sending.sender.send_round()
    assert views_sent(sending.door)[-1] == set()
    before = len(views_sent(sending.door))
    sending.door.watching = [KEEPER]
    for _ in range(3):
        sending.tick()
        sending.sender.send_round()
    assert everything in views_sent(sending.door)[before:]


def test_a_friend_s_view_is_sent_only_while_they_are_watching(sending):
    mossy = People(sending.conn).add("Mossy", NOW)
    theirs = {(language, path) for language in LANGUAGES for path in FRIEND_DATA}
    sending.sender.send_round()
    sending.door.watching = [mossy.id]
    for _ in range(3):
        sending.tick()
        sending.sender.send_round()
    assert theirs in views_sent(sending.door, mossy.id)
    # Only what is theirs alone, made as the public view makes it for them: Letters
    # with their form, sent without hearth's own page's token, and the noticeboard
    # answered on Letters.
    assert set().union(*views_sent(sending.door, mossy.id)) == theirs
    letters = pushed_view(sending.door, mossy.id, "/api/letters")
    assert letters["token"] == ""
    assert letters["write"]["from"] is None
    cards = pushed_view(sending.door, mossy.id, "/api/town/cards")
    assert cards["mail"]["link"]["href"] == "/letters"
    # No view of the owner's goes while only they watch.
    assert views_sent(sending.door)[-1] == set()
    sending.door.watching = []
    for _ in range(3):
        sending.tick()
        sending.sender.send_round()
    assert views_sent(sending.door, mossy.id)[-1] == set()


def test_no_view_is_sent_for_anyone_hearth_does_not_know_as_a_friend(sending):
    people = People(sending.conn)
    bea = people.add("Bea", NOW)
    people.revoke(bea.id, NOW)
    stranger = "0b9f6a52-3c1e-4d7a-9f00-5e2b8c1d4a77"
    sending.door.watching = [bea.id, stranger, 7, {"who": KEEPER}]
    for _ in range(3):
        sending.sender.send_round()
        sending.tick()
    assert all("views" not in sent for path, sent in sending.door.sent)


def test_who_is_watching_is_kept_for_the_loop_to_ask(sending):
    people = People(sending.conn)
    mossy, bea = people.add("Mossy", NOW), people.add("Bea", NOW)
    people.revoke(bea.id, NOW)
    assert sending.sender.watching() == frozenset()
    sending.door.watching = [KEEPER, mossy.id, bea.id, "nobody"]
    sending.sender.send_round()
    # The owner and friends whose invites are not revoked.
    assert sending.sender.watching() == {KEEPER, mossy.id}
    sending.door.watching = []
    sending.tick()
    sending.sender.send_round()
    assert sending.sender.watching() == frozenset()


# --- Months of earlier letters -------------------------------------------------------

MONTH = "/api/letters?month=2026-11"
NOTE_MONTH = "/api/note?month=2026-11"


def public_sent(door):
    """Each language and path of the public view in each push of data, in turn."""
    return [
        {(lang, at) for lang, paths in sent.get("data", {}).items() for at in paths}
        for path, sent in door.sent
        if path == DATA_PATH
    ]


def rounds(sending, count=3, seconds=1.0):
    """Send `count` rounds, `seconds` apart."""
    for _ in range(count):
        sending.tick(seconds)
        sending.sender.send_round()


def test_a_month_is_sent_only_while_it_is_wanted(sending):
    month = {(language, MONTH) for language in LANGUAGES}
    note_month = {(language, NOTE_MONTH) for language in LANGUAGES}
    sending.sender.send_round()
    # The front door says what is wanted at the end of a round's turn: here, in the
    # public view, and in the owner's while they are watching.
    sending.door.watching = [KEEPER]
    sending.door.wanted = [
        {"person": ANYONE, "path": MONTH},
        {"person": KEEPER, "path": NOTE_MONTH},
    ]
    rounds(sending)
    assert month <= set().union(*public_sent(sending.door))
    assert note_month <= set().union(*views_sent(sending.door))
    # Once it is not, as the front door says at the end of the next round's turn, it
    # stops, though the rest goes again.
    sending.door.wanted = []
    rounds(sending, count=1)
    before = len(public_sent(sending.door))
    rounds(sending, seconds=RESEND_AFTER)
    later = set().union(*public_sent(sending.door)[before:])
    assert EVERYTHING <= later
    assert not month & later
    assert not note_month & set().union(*views_sent(sending.door)[before:])
    # And all of it goes again once it is wanted again.
    sending.door.wanted = [{"person": ANYONE, "path": MONTH}]
    before = len(public_sent(sending.door))
    rounds(sending)
    assert month <= set().union(*public_sent(sending.door)[before:])


def test_no_month_is_made_but_one_its_view_may_have(sending):
    mossy = People(sending.conn).add("Mossy", NOW)
    sending.door.watching = [mossy.id]
    sending.door.wanted = [
        # The owner's note page, not the public view's or a friend's.
        {"person": ANYONE, "path": NOTE_MONTH},
        {"person": mossy.id, "path": NOTE_MONTH},
        # For someone not watching.
        {"person": KEEPER, "path": MONTH},
        # Not a month of earlier letters.
        {"person": ANYONE, "path": "/api/letters?month=2026-13"},
        {"person": ANYONE, "path": "/api/frame?month=2026-11"},
        {"person": ANYONE, "path": "/api/letters"},
        # Not as the front door names them.
        {"person": 7, "path": MONTH},
        {"who": ANYONE, "path": MONTH},
        [ANYONE, MONTH],
        "everything",
    ]
    rounds(sending)
    public = {path for _, path in set().union(*public_sent(sending.door))}
    assert public == set(PUBLIC_DATA)
    theirs = {path for _, path in set().union(*views_sent(sending.door, mossy.id))}
    assert theirs == set(FRIEND_DATA)
    assert set().union(*views_sent(sending.door)) == set()


def test_no_more_months_are_made_in_a_view_than_the_front_door_may_want(sending):
    sending.door.wanted = [
        {"person": ANYONE, "path": f"/api/letters?month=2026-{month:02}"}
        for month in range(1, 13)
    ]
    rounds(sending)
    public = {path for _, path in set().union(*public_sent(sending.door))}
    assert len(public - set(PUBLIC_DATA)) == MOST_WANTED


@NEEDS_PHP
def test_months_are_named_and_counted_as_the_front_door_does():
    assert door_constant("store.php", "ANYONE") == ANYONE
    assert door_constant("store.php", "MOST_WANTED") == MOST_WANTED
    assert set(door_constant("sent.php", "MONTH_PATHS")) == MONTH_PATHS


# --- Where it is sent ----------------------------------------------------------------


def test_the_front_door_is_chosen_for_one_run():
    assert build_parser().parse_args(["run"]).front_door is None
    args = build_parser().parse_args(["run", "--front-door", "http://127.0.0.1:8780/"])
    assert args.front_door == "http://127.0.0.1:8780"
    with pytest.raises(SystemExit):
        build_parser().parse_args(["run", "--front-door", "http://127.0.0.1/door"])


def test_the_front_door_is_sent_its_own_words_in_every_language(sending):
    words = door_words(sending.context)
    assert set(words) == set(LANGUAGES)
    for language, said in words.items():
        wording = sending.context.wording[language]
        names = RESIDENT.names_in(language)
        door = {
            key.removeprefix("door."): text
            for key, text in wording.entries.items()
            if key.startswith("door.")
        }
        # Plain text, each, for the front door fills them in itself.
        assert all(isinstance(text, str) for text in door.values())
        assert said == {**door, "owner": names.keeper, "resident": names.name}


def test_all_of_the_owner_s_view_goes_in_the_round_after_they_come(sending):
    everything = {(language, path) for language in LANGUAGES for path in OWNER_DATA}
    # They come at the first round's turn; the next round makes the town's state
    # alone of the public view, but all of theirs.
    sending.door.watching = [KEEPER]
    sending.sender.send_round()
    sending.sender.send_round()
    assert views_sent(sending.door) == [set(), everything]


def test_all_of_a_friend_s_view_goes_in_the_round_after_they_come(sending):
    mossy = People(sending.conn).add("Mossy", NOW)
    theirs = {(language, path) for language in LANGUAGES for path in FRIEND_DATA}
    sending.door.watching = [mossy.id]
    sending.sender.send_round()
    sending.sender.send_round()
    assert views_sent(sending.door, mossy.id) == [set(), theirs]
    # A round that makes the town's state alone makes none of theirs, as it is not in
    # their view.
    sending.tick()
    sending.sender.send_round()
    sending.tick()
    sending.sender.send_round()
    assert views_sent(sending.door, mossy.id)[-1] == set()


# --- Keeping each request within what the front door takes ------------------------


def test_answers_go_in_as_many_turns_as_fit(sending, monkeypatch):
    # Room in a turn for two answers.
    monkeypatch.setattr(sending_module, "MOST_PUSH_BYTES", 500)
    given = [item({"note": f"Note {n}."}) for n in range(6)]
    sending.door.queue.extend(given)
    sending.sender.send_round()
    brought = [turn for turn in sending.door.turns if turn]
    assert [len(turn) for turn in brought] == [2, 2, 2]
    assert set(sending.door.answers) == {g["id"] for g in given}


def test_data_goes_in_as_many_requests_as_fit(sending, monkeypatch):
    # All of it in one request, as it goes by default; then room for a third of it,
    # or its biggest piece.
    sending.sender.send_round()
    (whole,) = [body for path, body in sending.door.sent if path == DATA_PATH]
    biggest = max(
        len(json.dumps(text))
        for paths in whole["data"].values()
        for text in paths.values()
    )
    limit = max(biggest + 300, len(json.dumps(whole)) // 3)
    monkeypatch.setattr(sending_module, "MOST_PUSH_BYTES", limit)
    door = FakeFrontDoor()
    sender = Sender(
        "http://127.0.0.1:8780",
        SECRET,
        sending.context,
        sending.app,
        post=door,
        clock=sending.ticking,
    )
    sender.send_round()
    pushes = [body for path, body in door.sent if path == DATA_PATH]
    assert len(pushes) > 1
    assert all(len(json.dumps(body)) <= limit for body in pushes)
    sent = {
        (language, at)
        for body in pushes
        for language, paths in body["data"].items()
        for at in paths
    }
    assert sent == EVERYTHING


def test_what_is_too_big_to_send_is_left_out_and_said(sending, monkeypatch, caplog):
    monkeypatch.setattr(sending_module, "MOST_PUSH_BYTES", 10)
    sending.sender.send_round()
    assert DATA_PATH not in sending.door.paths()
    warned = [r for r in caplog.records if "too big to send" in r.getMessage()]
    assert len(warned) == len(EVERYTHING)


# --- A front door that does not give what it should ----------------------------------


def warnings_of(caplog, words):
    return [r for r in caplog.records if words in r.getMessage()]


def test_a_turn_giving_more_than_the_front_door_does_is_not_taken(sending, caplog):
    sending.door.queue.extend(item({"note": f"Note {n}."}) for n in range(21))
    for _ in range(3):
        sending.sender.send_round()
        sending.tick()
    assert unread(sending.conn) == []
    # Said once, not every round.
    assert len(warnings_of(caplog, "it gave 21 items at once")) == 1


def test_a_turn_with_an_item_it_cannot_answer_is_not_taken(sending, caplog):
    sending.door.queue.append({**item({"note": "Hi."}), "id": "not an id"})
    sending.door.queue.append(item({"note": "Hello."}))
    for _ in range(3):
        sending.sender.send_round()
        sending.tick()
    assert unread(sending.conn) == []
    assert len(warnings_of(caplog, "an item with no id")) == 1


def sender_given(sending, *answers):
    """A sender to a front door that answers each request with the next of
    `answers` (each its status and body)."""
    given = iter(answers)
    return Sender(
        "http://127.0.0.1:8780",
        SECRET,
        sending.context,
        sending.app,
        post=lambda path, body, headers: next(given),
        clock=sending.ticking,
    )


def test_what_the_front_door_says_nested_too_deep_is_not_read(sending, caplog):
    sender_given(sending, (200, b"[" * 100_000 + b"]" * 100_000)).send_round()
    assert warnings_of(caplog, "its answer could not be read")


def test_what_the_front_door_refuses_with_is_logged_as_written(sending, caplog):
    # A refusal that would pass for another line of the log.
    said = b'{"refused": "not signed\\n2026-12-01 WARNING made up"}'
    sender_given(sending, (403, said)).send_round()
    (refused,) = warnings_of(caplog, "it refused what it was sent")
    assert "'not signed\\n2026-12-01 WARNING made up'" in refused.getMessage()
    assert "\n2026-12-01 WARNING" not in refused.getMessage()


def test_nothing_sent_carries_hearth_s_own_form_token(sending):
    People(sending.conn).add("Mossy", NOW)
    sending.door.watching = [KEEPER, *[p.id for p in People(sending.conn).everyone()]]
    for _ in range(3):
        sending.sender.send_round()
        sending.tick()
    assert sending.context.token
    for _, sent in sending.door.sent:
        assert sending.context.token not in json.dumps(sent)
