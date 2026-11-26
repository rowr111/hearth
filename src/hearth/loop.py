"""The loop: keeps the world, needs and memory moving, and asks the mind to choose.

Every tick it catches the world up, moves the needs along, and records what happened in
the feed and memory. When the resident has nothing under way, it asks the mind for its
next moves. The resident's state is saved as it changes, so a restart carries on where
it left off, catching up on the time the program was stopped.
"""

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any

from hearth.clock import Clock, to_local
from hearth.diary import Diary, excerpt
from hearth.identity import DEFAULT_KEEPER
from hearth.letters import KEEPER, LetterError, Letters
from hearth.memory import Memory, when_text
from hearth.mind import Decision, Mind
from hearth.moves import NEEDS, Activity, Go, Move
from hearth.needs import FEELINGS, STARTING_LEVELS, STRENGTHS, Needs
from hearth.storage import db_time, parse_db_time, save_state
from hearth.world import Event, Outcome, Town, Underway, World, WorldState
from hearth.writer import DiaryContext, LetterContext, Writer

TICK_SECONDS = 1.0
SAVE_EVERY = timedelta(minutes=1)

# Writing a diary entry: how far back in the feed to look for today's events, and how
# many earlier entries to show so the resident keeps its own voice.
FEED_FOR_WRITING = 300
VOICE_ENTRIES = 3

# How strong the memory of rereading an old entry starts.
REREAD_MEMORY_STRENGTH = 0.5

# How strong the memory of reading a letter starts: letters matter.
LETTER_MEMORY_STRENGTH = 0.7

log = logging.getLogger(__name__)


class Loop:
    def __init__(
        self,
        conn: sqlite3.Connection,
        town: Town,
        clock: Clock,
        mind: Mind,
        speed: float = 1.0,
        writer: Writer | None = None,
        diary: Diary | None = None,
        rng: random.Random | None = None,
        letters: Letters | None = None,
        keeper: str = DEFAULT_KEEPER,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.mind = mind
        self.speed = speed
        self.writer = writer
        self.diary = diary
        self.rng = rng if rng is not None else random.Random()
        self.letters = letters
        self.keeper = keeper
        self.memory = Memory(conn)
        world_state, needs = load_state(conn, town)
        self.world = World(
            town, clock, world_state, speed, conditions_source=self._conditions
        )
        self.needs = needs if needs is not None else Needs.start(clock.now())
        self.last_decision: Decision | None = None
        self._decided_at: datetime | None = None
        self._feeling = _strong_feeling(self.needs)
        self._saved_at: datetime | None = None

    def step(self) -> None:
        """One tick of the world."""
        changed = self._catch_up()
        if self.world.idle:
            self._decide()
            changed = True
        self._note_feelings()
        if changed or self._save_due():
            self.save()

    def run(self, sleep: Callable[[float], None] = time.sleep) -> None:
        """Tick until stopped with Ctrl+C. The state is saved however it stops."""
        try:
            while True:
                self.step()
                sleep(TICK_SECONDS)
        except KeyboardInterrupt:
            log.info("Stopping.")
        finally:
            self.save()

    def save(self) -> None:
        now = self.clock.now()
        saved = [
            ("world", world_to_json(self.world.state)),
            ("needs", needs_to_json(self.needs)),
        ]
        if self.last_decision is not None and self._decided_at is not None:
            saved.append(
                ("decision", decision_to_json(self.last_decision, self._decided_at))
            )
        with self.conn:
            for name, value in saved:
                save_state(self.conn, name, value, now)
        self._saved_at = now

    def _catch_up(self) -> bool:
        underway = self.world.state.underway
        place = self.world.state.location
        events = self.world.update()
        self._apply(events, underway.move if underway else None, place)
        return bool(events)

    def _decide(self) -> None:
        decision = self.mind.decide(self.world, self.needs)
        self.last_decision = decision
        self._decided_at = self.clock.now()
        log.info(
            "Considered: %s Chose: %s. Because: %s",
            decision.consider,
            "; ".join(decision.moves),
            decision.because,
        )
        place = self.world.state.location
        self._apply(self.world.choose(decision.moves), None, place)

    def _apply(self, events: Sequence[Event], current: Move | None, place: str) -> None:
        """Move the needs along through the events in order, recording each one.

        `current` is what was under way before the first event, and `place` is where
        the resident was, so needs and memories follow what was true at each moment.
        """
        for event in events:
            self.needs.advance(event.at, _easing(current), self.speed)
            self.memory.record(event, place)
            log.info("%s", event.text)
            match event.kind:
                case "started":
                    current = event.move
                case "finished":
                    if isinstance(event.move, Activity):
                        self.needs.finished(event.move)
                        if event.move.writes == "diary":
                            self._write_diary(event.at, place)
                        if event.move.reads == "diary":
                            self._reread_diary(event.at, place)
                        if event.move.reads == "mail":
                            self._read_mail(event.at, place)
                        if event.move.writes == "letter":
                            self._write_letter(event.at, place)
                    current = None
                case "arrived":
                    current = None
                    if isinstance(event.move, Go):
                        place = event.move.destination
        self.needs.advance(self.clock.now(), _easing(current), self.speed)

    def _conditions(self) -> frozenset[str]:
        """Which conditions are true right now, from what is in the database."""
        conditions = set()
        today = to_local(self.clock.now()).date()
        if self.diary is not None and self.diary.has_entries_before(today):
            conditions.add("older diary")
        if self.letters is not None and self.letters.unread():
            conditions.add("mail waiting")
        if self.letters is not None and self.letters.unanswered():
            conditions.add("letter to answer")
        return frozenset(conditions)

    def _write_letter(self, at: datetime, place: str) -> None:
        """Write back to one person whose letters have been read but not answered."""
        if self.writer is None or self.letters is None:
            return
        waiting = self.letters.unanswered()
        if not waiting:
            return
        person = waiting[0].person
        answering = [letter for letter in waiting if letter.person == person]
        sender = self._name_of(person)
        day = to_local(at).date()
        context = LetterContext(
            now=at,
            sender=sender,
            letters=answering,
            recollections=self.memory.recall_about(person, at),
            feelings=self.needs.describe(),
            today=[
                entry
                for entry in self.memory.recent_feed(FEED_FOR_WRITING)
                if to_local(entry.at).date() == day
            ],
        )
        text = self.writer.write_letter(context)
        reply = None
        if text is not None:
            try:
                reply = self.letters.reply(answering, at, text)
            except LetterError as error:
                log.info("The reply could not be kept: %s", error)
        if reply is None:
            self.memory.add_feed(at, "did", "sat down to write back but found no words")
            return
        self.memory.add_feed(at, "did", f"wrote back to {sender}")
        self.memory.remember(
            at,
            place,
            f'wrote back to {sender}: "{excerpt(reply.text)}"',
            LETTER_MEMORY_STRENGTH,
            person=person,
        )
        log.info("Wrote back to %s (%d words).", sender, len(reply.text.split()))

    def _name_of(self, person: str) -> str:
        return self.keeper if person == KEEPER else "someone"

    def _read_mail(self, at: datetime, place: str) -> None:
        """Read every letter waiting in the mailbox, and remember each one."""
        if self.letters is None:
            return
        waiting = self.letters.unread()
        for letter in waiting:
            sender = self._name_of(letter.person)
            self.memory.add_feed(
                at, "noticed", f'read a note from {sender}: "{letter.text}"'
            )
            self.memory.remember(
                at,
                place,
                f'{sender} wrote: "{excerpt(letter.text)}"',
                LETTER_MEMORY_STRENGTH,
                person=letter.person,
            )
        self.letters.mark_read(waiting, at)
        log.info("Read %d letters.", len(waiting))

    def _reread_diary(self, at: datetime, place: str) -> None:
        """Reread an older entry: note what it said, and bring back that day."""
        if self.diary is None:
            return
        entry = self.diary.pick_to_reread(to_local(at).date(), self.rng)
        if entry is None:
            self.memory.add_feed(at, "noticed", "found nothing older in the diary")
            return
        text = (
            f"reread the diary entry written {when_text(entry.at, at)}: "
            f'"{excerpt(entry.text)}"'
        )
        self.memory.add_feed(at, "noticed", text)
        self.memory.remember(at, place, text, REREAD_MEMORY_STRENGTH)
        brought_back = self.memory.strengthen_day(to_local(entry.at).date(), at)
        log.info(
            "Reread an old entry; %d memories from that day came back.", brought_back
        )

    def _write_diary(self, at: datetime, place: str) -> None:
        """Write today's diary entry, from what happened today and how it feels."""
        if self.writer is None or self.diary is None:
            return
        day = to_local(at).date()
        context = DiaryContext(
            now=at,
            today=[
                entry
                for entry in self.memory.recent_feed(FEED_FOR_WRITING)
                if to_local(entry.at).date() == day
            ],
            feelings=self.needs.describe(),
            recollections=self.memory.recall(place, at),
            earlier_entries=self.diary.recent(VOICE_ENTRIES),
        )
        text = self.writer.write_diary(context)
        if text is None:
            self.memory.add_feed(at, "did", "sat with the diary but found no words")
            return
        self.diary.write(at, text)
        log.info("Wrote a diary entry of %d words.", len(text.split()))

    def _note_feelings(self) -> None:
        """Put a feeling in the feed only when the strongest feeling changes."""
        feeling = _strong_feeling(self.needs)
        if feeling != self._feeling:
            self._feeling = feeling
            text = f"felt {feeling}" if feeling else "felt at ease"
            self.memory.add_feed(self.clock.now(), "felt", text)

    def _save_due(self) -> bool:
        return self._saved_at is None or self.clock.now() - self._saved_at >= SAVE_EVERY


def _easing(move: Move | None) -> Activity | None:
    """The activity easing needs right now, if any. Walking eases nothing."""
    return move if isinstance(move, Activity) else None


def _strong_feeling(needs: Needs) -> str | None:
    need = needs.strongest()[0]
    for threshold, word in STRENGTHS:
        if needs.levels[need] >= threshold:
            return f"{word} {FEELINGS[need]}"
    return None


# --- Saving and loading -----------------------------------------------------------


def load_state(
    conn: sqlite3.Connection, town: Town
) -> tuple[WorldState | None, Needs | None]:
    """The saved world and needs, or None for each that has not been saved yet."""
    saved = {
        row["name"]: json.loads(row["value"])
        for row in conn.execute("SELECT name, value FROM state").fetchall()
    }
    world = world_from_json(saved["world"], town) if "world" in saved else None
    needs = needs_from_json(saved["needs"]) if "needs" in saved else None
    return world, needs


def world_to_json(state: WorldState) -> dict[str, Any]:
    underway = state.underway
    return {
        "location": state.location,
        "underway": None
        if underway is None
        else {
            "move": _move_to_json(underway.move),
            "started_at": db_time(underway.started_at),
            "ends_at": db_time(underway.ends_at),
        },
        "plan": list(state.plan),
        "outcomes": [
            {"label": o.label, "started": o.started, "reason": o.reason}
            for o in state.outcomes
        ],
    }


def world_from_json(data: dict[str, Any], town: Town) -> WorldState:
    location = data["location"]
    if location not in town.places:
        log.warning(
            "The saved place is no longer in the town; starting from the start."
        )
        return WorldState(location=town.start)
    underway = None
    if data["underway"] is not None:
        move = _move_from_json(data["underway"]["move"])
        if isinstance(move, Go) and move.destination not in town.places:
            log.warning("A saved walk leads to a place no longer in the town; dropped.")
        else:
            underway = Underway(
                move=move,
                started_at=parse_db_time(data["underway"]["started_at"]),
                ends_at=parse_db_time(data["underway"]["ends_at"]),
            )
    return WorldState(
        location=location,
        underway=underway,
        plan=list(data["plan"]),
        outcomes=[
            Outcome(o["label"], o["started"], o["reason"]) for o in data["outcomes"]
        ],
    )


def needs_to_json(needs: Needs) -> dict[str, Any]:
    return {
        "levels": dict(needs.levels),
        "updated_at": db_time(needs.updated_at),
        "recent": list(needs.recent),
    }


def decision_to_json(decision: Decision, at: datetime) -> dict[str, Any]:
    return {
        "at": db_time(at),
        "consider": decision.consider,
        "moves": list(decision.moves),
        "because": decision.because,
    }


def needs_from_json(data: dict[str, Any]) -> Needs:
    saved = data["levels"]
    return Needs(
        levels={need: float(saved.get(need, STARTING_LEVELS[need])) for need in NEEDS},
        updated_at=parse_db_time(data["updated_at"]),
        recent=list(data["recent"]),
    )


# A move is saved whole, so something under way finishes as it began even if the
# town's definition changes in the meantime.
def _move_to_json(move: Move) -> dict[str, Any]:
    if isinstance(move, Go):
        return {
            "kind": "go",
            "label": move.label,
            "doing": move.doing,
            "minutes": move.minutes,
            "destination": move.destination,
        }
    return {
        "kind": "activity",
        "label": move.label,
        "doing": move.doing,
        "minutes": move.minutes,
        "when": sorted(move.when),
        "satisfies": dict(move.satisfies),
        "writes": move.writes,
        "reads": move.reads,
        "only_when": move.only_when,
    }


def _move_from_json(data: dict[str, Any]) -> Move:
    if data["kind"] == "go":
        return Go(data["label"], data["doing"], data["minutes"], data["destination"])
    return Activity(
        data["label"],
        data["doing"],
        data["minutes"],
        frozenset(data["when"]),
        dict(data["satisfies"]),
        data.get("writes"),
        data.get("reads"),
        data.get("only_when"),
    )
