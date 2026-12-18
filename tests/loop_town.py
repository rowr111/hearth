"""What the loop tests, and the site's tests that run a loop, share: the real town
and times in it, make_loop, and the stand-ins more than one file uses."""

import random
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta

from hearth import storage
from hearth.loop import Loop
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.records import Records
from hearth.remembering.diary import Diary
from hearth.remembering.memory import Memory
from hearth.resident.beliefs import ProposedBelief
from hearth.resident.character import LetGo, ProposedLine
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests, ProposedInterest
from hearth.resident.knowhow import ProposedTip
from hearth.resident.settled import ProposedStatement
from hearth.resident.threads import ProposedThread, Threads
from hearth.resident.views import ProposedView
from hearth.thinking.crafts.pieces import PieceContext, PieceText
from hearth.thinking.mind import Decision, ScriptedMind
from hearth.thinking.night.reflection import ReflectionContext, ReflectionUnavailable
from hearth.thinking.night.reflection_answer import HalfRemembered, Keep, Reflection
from hearth.thinking.thinkers import Thinkers
from hearth.thinking.writer import (
    DiaryContext,
    LetterContext,
    LetterText,
    PinContext,
    PinText,
    PracticeContext,
)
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
    """A loop in the real town, with `parts` by name (tables, thinkers, the loop's own
    settings), any left out off; without `mind`, a scripted one seeded with `seed`."""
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


# --- Stand-ins for its thinking -------------------------------------------------


class Prefer:
    """A mind that picks the first of its favorite moves on offer, or else the first
    on offer, deciding `more` with it (let_go, remember)."""

    def __init__(self, *labels, **more):
        self.labels = labels
        self.more = more

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        label = next((label for label in self.labels if label in offered), offered[0])
        return Decision(consider="", moves=(label,), because="", **self.more)


class Plans:
    """A mind that always plans the same moves, on offer or not."""

    def __init__(self, *labels):
        self.labels = labels

    def decide(self, world, needs):
        return Decision(consider="", moves=self.labels, because="")


POND = PinText("wish", "I wish the garden had a pond.")


@dataclass
class FakeWriter:
    """Writes the same each time it is asked (None: nothing), and the desk's `pieces`
    in turn, keeping what it was asked to write about."""

    diary: str | None = "Today was a good day."
    letter: str | None = "Thank you, Keeper."
    # Lets every letter rest instead of writing back.
    rests: bool = False
    pin: PinText | None = POND
    note: str | None = "The spring held this time."
    pieces: list[PieceText] = field(default_factory=list)
    diary_contexts: list[DiaryContext] = field(default_factory=list, init=False)
    letter_contexts: list[LetterContext] = field(default_factory=list, init=False)
    pin_contexts: list[PinContext] = field(default_factory=list, init=False)
    note_contexts: list[PracticeContext] = field(default_factory=list, init=False)
    piece_contexts: list[PieceContext] = field(default_factory=list, init=False)

    def write_diary(self, context):
        self.diary_contexts.append(context)
        return self.diary

    def write_letter(self, context):
        self.letter_contexts.append(context)
        if self.rests:
            return LetterText(None)
        return None if self.letter is None else LetterText(self.letter)

    def write_pin(self, context):
        self.pin_contexts.append(context)
        return self.pin

    def write_practice_note(self, context):
        self.note_contexts.append(context)
        return self.note

    def write_piece(self, context):
        self.piece_contexts.append(context)
        return self.pieces.pop(0) if self.pieces else None


@dataclass
class FakeReflector:
    """A night's reflection made of what it is given, keeping each night it was asked
    about."""

    beliefs: Sequence[ProposedBelief] = ()
    keep_first: bool = False
    lines: Sequence[ProposedLine] = ()
    let_go_all: bool = False
    # The evidence it lets each line go with, which only the owner's need.
    let_go_evidence: str = ""
    summary: str | None = None
    notes: Sequence[str] = ()
    threads: Sequence[ProposedThread] = ()
    interests: Sequence[ProposedInterest] = ()
    let_go_interests: bool = False
    new_craft: ProposedCraft | None = None
    take_up: str | None = None
    know_how: Sequence[ProposedTip] = ()
    half_remembered: Sequence[HalfRemembered] = ()
    settled: Sequence[ProposedStatement] = ()
    views: Sequence[ProposedView] = ()
    unreachable_at_first: bool = False
    contexts: list[ReflectionContext] = field(default_factory=list, init=False)

    def reflect(self, context):
        self.contexts.append(context)
        if self.unreachable_at_first:
            self.unreachable_at_first = False
            raise ReflectionUnavailable
        keep = ()
        if self.keep_first and context.memories:
            keep = (Keep(context.memories[0].id, "I'll remember this one."),)
        let_go = (
            tuple(LetGo(line.id, self.let_go_evidence) for line in context.lines)
            if self.let_go_all
            else ()
        )
        return Reflection(
            beliefs=list(self.beliefs),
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


# --- Writing the diary ------------------------------------------------------------


def diary_loop(conn, tmp_path, writer):
    clock = ManualClock(AFTERNOON)
    diary = Diary(tmp_path / "diary")
    loop = make_loop(
        conn, clock, Prefer("write in the diary"), writer=writer, diary=diary
    )
    return loop, clock, diary


# --- Measurements and reflection --------------------------------------------------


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
    reflector = FakeReflector(new_craft=WHITTLING)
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
    """Make the `call`th call of `cls.name` fail as a locked database would."""
    real, calls = getattr(cls, name), []

    def write(*args, **kwargs):
        calls.append(args)
        if len(calls) == call:
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(cls, name, write)
