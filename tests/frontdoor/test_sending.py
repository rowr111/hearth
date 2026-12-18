"""Sending the front door the public view (see frontdoor.sending), to a front door
faked here, which checks every request as the real one does."""

import base64
import gzip
import hashlib
import hmac
import json
import logging
import re
import sqlite3
import threading
from dataclasses import dataclass, field, replace
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fakes import APP_PAGE, APP_SCRIPT, APP_STYLES, NOW, RESIDENT, TOWN, built_app
from front_door import NEEDS_PHP, SECRET, door_constant, item, paired_device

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
    MOST_TUNES_A_ROUND,
    MOST_TURNS,
    MOST_WANTED,
    PACKED_TYPE,
    PAINTING_PATH,
    QUEUE_PATH,
    RESEND_AFTER,
    SHELL_PATH,
    TOWN_STATE,
    TUNES_PATH,
    Connection,
    Post,
    Sender,
    door_words,
    packed,
    shell,
)
from hearth.languages import LANGUAGES
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, SOMEONE, People
from hearth.making.works import Occasion, Works
from hearth.site.api.town_state import town_state
from hearth.site.api.tunes import tune_notes
from hearth.site.context import PageContext, Viewer, load_page_context, read_only
from hearth.site.routes import ASKED_DATA, FRIEND_DATA, OWNER_DATA, PUBLIC_DATA
from hearth.site.web import STOP_CHECK_SECONDS, BuiltApp, as_json, served
from hearth.town.clock import ManualClock

EVERYTHING = {(language, path) for language in LANGUAGES for path in PUBLIC_DATA}
TOWN_STATES = {(language, TOWN_STATE) for language in LANGUAGES}


class FakeFrontDoor:
    """A front door checking each request as the real one does, keeping all it is sent
    and given at its queue; of `paintings` or `tunes` that is None it says nothing, as
    an older front door does."""

    def __init__(self) -> None:
        self.shell: str | None = None
        self.paintings: list[int] | None = []
        self.tunes: list[int] | None = []
        self.sent: list[tuple[str, dict]] = []
        self.bodies: list[tuple[str, bytes]] = []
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
        # Given one each turn hearth takes at the queue, for a test to wait on.
        self.turned = threading.Semaphore(0)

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
        raw = unpacked(body)
        sent = json.loads(raw)
        if path == QUEUE_PATH:
            self.turns.append(sent["answers"])
            self.turned.release()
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
        self.bodies.append((path, raw))
        said: dict[str, object] = {}
        if path == SHELL_PATH:
            self.shell = sent["version"]
            if self.paintings is not None:
                said["paintings"] = list(self.paintings)
            if self.tunes is not None:
                said["tunes"] = list(self.tunes)
        if path == PAINTING_PATH and self.paintings is not None:
            self.paintings.append(sent["number"])
        if path == TUNES_PATH and self.tunes is not None:
            self.tunes.extend(tune["number"] for tune in sent["tunes"])
        return 200, json.dumps({"shell": self.shell, **said}).encode()

    def paths(self) -> list[str]:
        return [path for path, _ in self.sent]

    def data(self) -> set[tuple[str, str]]:
        """Each language and path in the last data sent."""
        path, sent = self.sent[-1]
        assert path == DATA_PATH
        return {(lang, at) for lang, paths in sent["data"].items() for at in paths}


def unpacked(body):
    """What hearth packed into `body`, unpacked as the front door does."""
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
    made: list[Sender] = field(default_factory=list)
    sender: Sender = field(init=False)

    def __post_init__(self) -> None:
        self.sender = self.new_sender()

    def new_sender(
        self, post: Post | None = None, context: PageContext | None = None
    ) -> Sender:
        """A sender to `post` (this front door by default), closed as the test ends."""
        sender = Sender(
            "http://127.0.0.1:8780",
            SECRET,
            context or self.context,
            self.app,
            post=post or self.door,
            clock=self.ticking,
        )
        self.made.append(sender)
        return sender

    def tick(self, seconds: float = 1.0) -> None:
        """Let `seconds` pass, in the town and for the sender alike."""
        self.clock.advance(timedelta(seconds=seconds))
        self.ticking.now += seconds


@pytest.fixture
def sending(conn, database, tmp_path):
    """The device that signs the tests' items paired, the owner's page context, the app
    built, and a sender to a fake front door."""
    paired_device(conn)
    clock = ManualClock(NOW)
    context = replace(load_page_context(database, TOWN, RESIDENT, clock), allowance=3.0)
    app = built_app(tmp_path / "dist")
    sending = Sending(conn, context, app, clock, Ticking(), FakeFrontDoor())
    yield sending
    for sender in sending.made:
        sender.close()


# --- What is sent ------------------------------------------------------------------


def test_the_shell_goes_first_then_the_public_view_in_every_language(sending):
    sending.sender.send_round()
    assert sending.door.paths() == [SHELL_PATH, DATA_PATH]
    context, app = sending.context, sending.app
    shown = served(context, app)
    version = shown.assets.version
    assert sending.door.sent[0][1] == {
        "version": version,
        "page": APP_PAGE.decode(),
        "files": {
            "/assets/index-abc.css": APP_STYLES.decode(),
            "/assets/index-abc.js": APP_SCRIPT.decode(),
        },
        "stylesheet": context.assets.stylesheet.decode(),
        "art": context.assets.art.decode(),
        "map": context.assets.town_map.decode(),
        "words": door_words(context),
        # How many notes, and how many gifts, a friend may leave in a day, which the
        # door counts.
        "notes_a_day": DEFAULT_FRIEND_NOTES_A_DAY,
        "gifts_a_day": DEFAULT_FRIEND_GIFTS_A_DAY,
    }
    # Made as the public view makes it, with the version of what it serves.
    public = replace(shown, viewer=Viewer.at_front_door(SOMEONE))
    data = sending.door.sent[1][1]["data"]
    assert sending.door.data() == EVERYTHING
    for language, path in EVERYTHING:
        made = PUBLIC_DATA[path](replace(public, language=language))
        assert data[language][path] == as_json(made)
    frame = json.loads(data["ja"]["/api/frame"])
    assert (frame["version"], frame["lang"]) == (version, "ja")
    assert "/note" not in [link["path"] for link in frame["menu"]]


def test_japanese_goes_as_its_own_characters_not_as_escape_codes(sending):
    sending.sender.send_round()
    (raw,) = [body for path, body in sending.door.bodies if path == DATA_PATH]
    frame = json.loads(raw)["data"]["ja"]["/api/frame"]
    japanese = re.search(r"[^\x00-\x7f]+", frame)
    assert japanese is not None and "\\u" not in frame
    assert japanese[0].encode("utf-8") in raw


def test_the_shell_says_how_many_notes_and_gifts_a_friend_may_leave_as_set(sending):
    context = replace(sending.context, friends=FriendLimits(notes=5, gifts=1))
    sent = shell(context, sending.app)
    assert (sent["notes_a_day"], sent["gifts_a_day"]) == (5, 1)


def painted(sending, tmp_path, count):
    """Keep `count` paintings with pictures: their numbers, and a sender for them."""
    folder = tmp_path / "paintings"
    folder.mkdir(exist_ok=True)
    works, numbers = Works(sending.conn), []
    for number in range(count):
        work = works.painting(
            "a sketch",
            f"Sun {number}",
            "the sun",
            "circle 1 1 1 fill #000",
            Occasion(NOW, "workshop"),
        )
        (folder / f"{work.id}.webp").write_bytes(b"RIFF " + bytes([work.id]))
        numbers.append(work.id)
    context = replace(sending.context, paintings_folder=folder)
    return numbers, sending.new_sender(context=context)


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


def made_up(sending, count):
    """`count` tunes it made up: their numbers."""
    works = Works(sending.conn)
    return [
        works.tune("a song", f"Song {n}", "melody C4:1", Occasion(NOW, "workshop")).id
        for n in range(count)
    ]


def test_its_tunes_go_once_each_together_before_the_data_that_lists_them(sending):
    numbers = made_up(sending, MOST_TUNES_A_ROUND + 2)
    sending.door.tunes = [numbers[0]]
    sending.sender.send_round()
    assert sending.door.paths() == [SHELL_PATH, TUNES_PATH, DATA_PATH]
    # Those it does not have, oldest first, a round's worth in one push, each with
    # its notes as hearth serves them.
    [sent] = [sent for path, sent in sending.door.sent if path == TUNES_PATH]
    assert [tune["number"] for tune in sent["tunes"]] == numbers[
        1 : MOST_TUNES_A_ROUND + 1
    ]
    with read_only(sending.context) as conn:
        notes = tune_notes(Works(conn), numbers[1])
    assert sent["tunes"][0]["tune"] == as_json(notes)
    # The rest with the rest of the data, a round later; then none again.
    for _ in range(4):
        sending.tick()
        sending.sender.send_round()
    assert sorted(sending.door.tunes) == numbers
    assert sending.door.paths().count(TUNES_PATH) == 2


def test_a_front_door_that_says_nothing_of_tunes_is_sent_none(sending, tmp_path):
    made_up(sending, 1)
    _, sender = painted(sending, tmp_path, 1)
    sending.door.tunes = None
    sender.send_round()
    # Its paintings go all the same.
    assert sending.door.paths() == [SHELL_PATH, PAINTING_PATH, DATA_PATH]


def test_only_what_changed_is_sent_again(sending):
    sending.sender.send_round()
    sent = len(sending.door.sent)
    # Nothing changed, so nothing is sent.
    sending.sender.send_round()
    sending.sender.send_round()
    assert len(sending.door.sent) == sent
    # A second on, only the Town page's panels change, as they give the time to
    # the second; the rest only say when they were made.
    sending.tick()
    sending.sender.send_round()
    assert sending.door.paths()[sent:] == [DATA_PATH]
    assert sending.door.data() == TOWN_STATES
    sending.sender.send_round()
    assert sending.door.paths()[sent:] == [DATA_PATH, DATA_PATH]
    assert sending.door.data() == {(language, "/api/town") for language in LANGUAGES}


def test_the_town_s_state_is_made_once_a_round_and_the_rest_every_other(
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
    # The town's state is the same in every language; the rest is made in each.
    assert made.count(TOWN_STATE) == 3
    assert made.count("/api/details") == 2 * len(LANGUAGES)


def test_one_town_state_a_round_goes_in_every_language_and_view(sending, monkeypatch):
    made = []

    def counted(context):
        made.append(context)
        return town_state(context)

    monkeypatch.setattr("hearth.site.routes.town_state", counted)
    sending.door.watching = [KEEPER]
    sending.sender.send_round()
    sending.tick()
    made.clear()
    sending.sender.send_round()
    assert len(made) == 1
    path, sent = sending.door.sent[-1]
    assert path == DATA_PATH
    views = [sent["data"], sent["views"][KEEPER]]
    assert len({view[lang][TOWN_STATE] for view in views for lang in LANGUAGES}) == 1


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


def test_it_sends_round_after_round_until_stopped(sending, monkeypatch):
    monkeypatch.setattr(sending_module, "ROUND_SECONDS", 0.01)
    sending.sender.start()
    for _ in range(2):
        assert sending.door.turned.acquire(timeout=10)
    sending.sender.stop()
    assert sending.door.paths()[:2] == [SHELL_PATH, DATA_PATH]
    # Its thread is gone, so nothing more is sent.
    assert "front door" not in [thread.name for thread in threading.enumerate()]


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
    """Each language and path of `person`'s view in each push of data, in turn."""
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
    # Only what is theirs alone: Letters with their form, without hearth's own
    # page's token, and the noticeboard answered there.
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


def test_a_form_s_answer_goes_after_the_views_it_changed(sending):
    pushed = []

    def recording(path, body, headers):
        pushed.append(path)
        return sending.door(path, body, headers)

    sender = sending.new_sender(recording)
    sending.door.watching = [KEEPER]
    for _ in range(2):
        sender.send_round()
        sending.tick()
    given = item({"note": "Hello from the door!"})
    sending.door.queue.append(given)
    sender.send_round()
    # The turn that gives the note, the owner's mailbox made again, then the answer.
    assert pushed[-3:] == [QUEUE_PATH, DATA_PATH, QUEUE_PATH]
    assert ("en", "/api/note") in views_sent(sending.door)[-1]
    assert list(sending.door.turns[-1]) == [given["id"]]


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
def test_what_is_wanted_is_named_and_counted_as_the_front_door_does():
    assert door_constant("store.php", "ANYONE") == ANYONE
    assert door_constant("store.php", "MOST_WANTED") == MOST_WANTED
    door = door_constant("sent.php", "ASKED_DATA")
    assert {
        path: (asked["page"], asked["question"], asked["answers"])
        for path, asked in door.items()
    } == {
        path: (asked.page, asked.question, f"~^{asked.answers.pattern}$~D")
        for path, asked in ASKED_DATA.items()
    }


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
        wording = sending.context.assets.wording[language]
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


def size(data):
    """How many bytes `data` takes, sent as JSON."""
    return len(as_json(data).encode("utf-8"))


@pytest.mark.parametrize(("letter", "goes"), [("a", True), (chr(0x3042), False)])
def test_a_piece_is_measured_in_bytes_as_sent(monkeypatch, letter, goes):
    # 300 letters fit in characters; in bytes, Japanese takes three each.
    monkeypatch.setattr(sending_module, "MOST_PUSH_BYTES", 600)
    text = as_json({"said": letter * 300})
    pushes = sending_module._pushes({ANYONE: {("ja", "/api/days"): (text, text)}})
    assert bool(pushes) is goes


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
        size(text) for paths in whole["data"].values() for text in paths.values()
    )
    limit = max(biggest + 300, size(whole) // 3)
    monkeypatch.setattr(sending_module, "MOST_PUSH_BYTES", limit)
    door = FakeFrontDoor()
    sender = sending.new_sender(post=door)
    sender.send_round()
    pushes = [body for path, body in door.sent if path == DATA_PATH]
    assert len(pushes) > 1
    assert all(size(body) <= limit for body in pushes)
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
    """A sender to a front door answering each request with the next (status, body)."""
    given = iter(answers)
    return sending.new_sender(post=lambda path, body, headers: next(given))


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


# --- Connections kept open ---------------------------------------------------------


class Answering(BaseHTTPRequestHandler):
    """Echoes a POST over HTTP/1.1, keeping the connection open unless the server is
    `closing`, when it closes it silently, as a host closes one kept a while."""

    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        self.server.connections += 1

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = self.server.closing

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def answering():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Answering)
    server.connections, server.closing = 0, False
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": STOP_CHECK_SECONDS},
        daemon=True,
    )
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def test_requests_go_over_one_connection_kept_open(answering):
    connection = Connection(f"http://127.0.0.1:{answering.server_port}")
    try:
        assert connection.post("/one", b"one", {}) == (200, b"one")
        assert connection.post("/two", b"two", {}) == (200, b"two")
    finally:
        connection.close()
    assert answering.connections == 1


def test_a_connection_the_front_door_closed_meanwhile_is_opened_again(answering):
    answering.closing = True
    connection = Connection(f"http://127.0.0.1:{answering.server_port}")
    try:
        assert connection.post("/one", b"one", {}) == (200, b"one")
        assert connection.post("/two", b"two", {}) == (200, b"two")
    finally:
        connection.close()
    assert answering.connections == 2


def test_the_database_is_opened_once_for_every_round_and_once_for_its_pages(
    sending, monkeypatch
):
    opened = []
    connect = sqlite3.connect

    def counted(*given, **named):
        opened.append(str(given[0]))
        return connect(*given, **named)

    monkeypatch.setattr(sqlite3, "connect", counted)
    for _ in range(3):
        sending.sender.send_round()
        sending.tick()
    assert len(opened) == 2
    assert sum("mode=ro" in where for where in opened) == 1
