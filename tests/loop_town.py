"""What the loop tests, and the site's tests that run a loop, share: the real town
and times in it, make_loop, and the stand-ins more than one file uses."""

import random
import sqlite3
from dataclasses import fields
from datetime import datetime, timedelta

from hearth import storage
from hearth.loop import Loop
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.records import Records
from hearth.remembering.diary import Diary
from hearth.remembering.memory import Memory
from hearth.resident.character import LetGo
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.threads import Threads
from hearth.thinking.mind import Decision, ScriptedMind
from hearth.thinking.reflection_answer import Keep, Reflection
from hearth.thinking.thinkers import Thinkers
from hearth.town.clock import ManualClock
from hearth.town.world import load_town

TOWN = load_town()


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


MORNING = local(2026, 11, 27, 9)
AFTERNOON = local(2026, 11, 27, 14)


TABLES = frozenset(field.name for field in fields(Records))
THINKERS = frozenset(field.name for field in fields(Thinkers))


def make_loop(conn, clock, mind=None, *, seed=1, **parts):
    """A loop in the real town, thinking with `mind` (the scripted mind, seeded with
    `seed`, without one), with `parts` by name: its tables, its thinkers and the
    loop's own settings. One left out is off."""
    mind = mind if mind is not None else ScriptedMind(random.Random(seed))
    tables = {name: parts.pop(name) for name in TABLES & parts.keys()}
    thinkers = {name: parts.pop(name) for name in THINKERS & parts.keys()}
    return Loop(
        conn,
        TOWN,
        clock,
        records=Records(**tables),
        thinkers=Thinkers(mind=mind, **thinkers),
        **parts,
    )


def live(loop, clock, hours, tick=timedelta(minutes=1)):
    end = clock.now() + timedelta(hours=hours)
    while clock.now() < end:
        clock.advance(tick)
        loop.step()


def feed(conn, kind=None):
    query = "SELECT kind, text FROM feed ORDER BY id"
    rows = conn.execute(query).fetchall()
    return [row["text"] for row in rows if kind is None or row["kind"] == kind]


# --- Writing the diary ------------------------------------------------------------


class ChooseFirst:
    """A mind that always picks one particular move when it is on offer."""

    def __init__(self, label):
        self.label = label

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        label = self.label if self.label in offered else offered[0]
        return Decision(consider="", moves=(label,), because="")


class FakeWriter:
    def __init__(self, text="Today was a good day."):
        self.text = text
        self.contexts = []

    def write_diary(self, context):
        self.contexts.append(context)
        return self.text


def diary_loop(conn, tmp_path, writer):
    clock = ManualClock(AFTERNOON)
    diary = Diary(tmp_path / "diary")
    loop = make_loop(
        conn, clock, ChooseFirst("write in the diary"), writer=writer, diary=diary
    )
    return loop, clock, diary


# --- Writing of its own at the desk -----------------------------------------------


class DeskWriter:
    """A desk writer answering with `pieces` in turn (then nothing), keeping what it
    was given, and noting each go."""

    def __init__(self, *pieces):
        self.pieces = list(pieces)
        self.contexts = []
        self.practice = []

    def write_piece(self, context):
        self.contexts.append(context)
        return self.pieces.pop(0) if self.pieces else None

    def write_practice_note(self, context):
        self.practice.append(context)
        return "Shorter lines next time."


# --- Reading at the den's bookshelf -----------------------------------------------


class WaitsThenFails:
    """A writer and reflector that read the database, as the real ones do, then wait
    on a model call that fails, or is stopped (`then`), while a note is left."""

    def __init__(self, conn, path, then=None):
        self.conn = conn
        self.path = path
        self.then = then

    def _wait(self):
        self.conn.execute("SELECT name FROM state").fetchall()  # a read, left open
        page = storage.connect(self.path)  # the note page's connection
        try:
            Letters(page).leave(KEEPER, AFTERNOON, "Hello while you were busy!")
        finally:
            page.close()
        if self.then is not None:
            raise self.then

    def write_diary(self, context):
        return self._wait()

    def reflect(self, context):
        return self._wait()


# --- Mail -------------------------------------------------------------------------


class Prefer:
    """A mind that picks the first of its favorite moves that is on offer."""

    def __init__(self, *labels):
        self.labels = labels

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        label = next((label for label in self.labels if label in offered), offered[0])
        return Decision(consider="", moves=(label,), because="")


# --- The noticeboard --------------------------------------------------------------


class Plans:
    """A mind that always plans the same moves."""

    def __init__(self, *labels):
        self.labels = labels

    def decide(self, world, needs):
        return Decision(consider="", moves=self.labels, because="")


# --- Measurements and reflection --------------------------------------------------


class FakeReflector:
    def __init__(self, proposed=(), keep_first=False, lines=()):
        self.proposed = list(proposed)
        self.keep_first = keep_first
        self.lines = list(lines)
        self.let_go_all = False
        # The evidence it lets each line go with, which only the owner's need.
        self.let_go_evidence = ""
        self.take_up = None
        self.know_how = []
        self.half_remembered = []
        self.summary = None
        self.notes = ()
        self.threads = []
        self.interests = []
        self.let_go_interests = False
        self.new_craft = None
        self.settled = []
        self.views = []
        self.contexts = []

    def reflect(self, context):
        self.contexts.append(context)
        keep = ()
        if self.keep_first and context.memories:
            keep = (Keep(context.memories[0].id, "I'll remember this one."),)
        let_go = (
            tuple(LetGo(line.id, self.let_go_evidence) for line in context.lines)
            if self.let_go_all
            else ()
        )
        return Reflection(
            beliefs=list(self.proposed),
            keep=keep,
            character=tuple(self.lines),
            let_go=let_go,
            summary=self.summary,
            notes=tuple(self.notes),
            threads=tuple(self.threads),
            interests=tuple(self.interests),
            let_go_interests=(
                tuple(i.id for i in context.interests) if self.let_go_interests else ()
            ),
            new_craft=self.new_craft,
            take_up=self.take_up,
            know_how=tuple(self.know_how),
            half_remembered=tuple(self.half_remembered),
            settled=tuple(self.settled),
            views=tuple(self.views),
        )


def growth_loop(conn, clock, mind, reflector=None):
    return make_loop(conn, clock, mind, growth=Growth(conn), reflector=reflector)


# --- Threads ----------------------------------------------------------------------


def threads_loop(conn, clock, mind, reflector, **more):
    threads = Threads(conn, names=["Juniper", "the Keeper"])
    loop = make_loop(
        conn,
        clock,
        mind,
        growth=Growth(conn),
        reflector=reflector,
        threads=threads,
        keeper="the Keeper",
        **more,
    )
    return loop, threads


# --- Interests --------------------------------------------------------------------


def interests_loop(conn, clock, mind, reflector, **more):
    interests = Interests(conn, names=["Juniper", "the Keeper"])
    loop = make_loop(
        conn,
        clock,
        mind,
        growth=Growth(conn),
        reflector=reflector,
        interests=interests,
        **more,
    )
    return loop, interests


# --- Crafts -----------------------------------------------------------------------


class PracticeWriter(FakeWriter):
    def __init__(self, note="The spring held this time."):
        super().__init__()
        self.note = note
        self.practice = []

    def write_practice_note(self, context):
        self.practice.append(context)
        return self.note


WHITTLING = ProposedCraft(
    "whittling", "workshop", "I want to shape the driftwood I find.", "a smooth piece"
)


def crafts_loop(conn, clock, mind, reflector=None, writer=None, **more):
    crafts = Crafts(conn, TOWN)
    loop = make_loop(
        conn,
        clock,
        mind,
        growth=Growth(conn),
        reflector=reflector if reflector is not None else FakeReflector(),
        writer=writer,
        crafts=crafts,
        keeper="the Keeper",
        **more,
    )
    return loop, crafts


def asked(conn, clock, mind=None, writer=None):
    """A loop whose first night's reflection asks to learn whittling."""
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1),
        "stream",
        "found a smooth piece of driftwood",
        0.6,
    )
    reflector = FakeReflector()
    reflector.new_craft = WHITTLING
    loop, crafts = crafts_loop(
        conn, clock, mind or Prefer("tidy the den"), reflector, writer
    )
    loop.step()
    return loop, crafts, reflector


# --- Big moments and half remembering ---------------------------------------------


def kept_texts(conn):
    return [
        row["text"]
        for row in conn.execute("SELECT text FROM memories WHERE kept_at IS NOT NULL")
    ]


# --- Looking things up ------------------------------------------------------------


def offered(loop):
    return [move.label for move in loop.world.offered_moves()]


# --- Each action goes in whole ----------------------------------------------------


def locked_on(monkeypatch, cls, name, call=1):
    """Make the `call`th call of `cls.name` fail, as a locked database would, and
    every other call work."""
    real, calls = getattr(cls, name), []

    def write(*args, **kwargs):
        calls.append(args)
        if len(calls) == call:
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(cls, name, write)
