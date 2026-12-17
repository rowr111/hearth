"""What came of a night's reflection: the shape its answer is asked for in, and
reading it against what it was shown, keeping only what holds up. What it proposes
is checked again when it is taken in.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from hearth.remembering.memory import StoredMemory
from hearth.remembering.nights import MAX_NOTE_CHARS, MAX_NOTES, MAX_SUMMARY_CHARS
from hearth.resident.beliefs import EFFECTS, ProposedBelief
from hearth.resident.character import LetGo, Line, ProposedLine
from hearth.resident.crafts import ProposedCraft
from hearth.resident.interests import Interest, ProposedInterest
from hearth.resident.knowhow import ProposedTip, Tip
from hearth.resident.settled import ProposedStatement
from hearth.resident.threads import OUTCOMES, ProposedThread, Thread
from hearth.resident.threads import Kind as ThreadKind
from hearth.resident.views import Kind as SubjectKind
from hearth.resident.views import ProposedView
from hearth.thinking.answers import (
    BOOLEAN,
    INTEGER,
    STRING,
    array_of,
    by_number,
    is_new,
    json_object,
    list_of,
    object_schema,
    objects,
    one_of,
    texts,
)
from hearth.words import one_line

# Each night the resident keeps at most MAX_KEPT of the day's moments, chosen from at
# most MAX_DAY_MEMORIES of them (the strongest, each only once).
MAX_KEPT = 3
MAX_DAY_MEMORIES = 40


@dataclass(frozen=True, slots=True)
class OnMind:
    """A place, craft or interest on its mind lately, for a view. `subject` is its
    internal key; `said` what it said of it each day, the latest first; `view` what
    it thinks of it now, if anything ('you think so: "..."'); `activities` what it
    can do at a place."""

    subject: str
    kind: SubjectKind
    name: str
    said: Sequence[tuple[date, str]]
    view: str | None = None
    activities: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Shown:
    """What a reflection is shown that its answer is read against: the activities
    it may form beliefs about, and the memories, lines, threads, interests, tips,
    faded memories and subjects on its mind, each by its number as shown. `people`
    are who it knows, by internal key; `crafts` the crafts a project can be in;
    `places` where a new craft could be; `set_aside` the crafts it can take up
    again; `done` the activities finished today."""

    activities: Sequence[str] = ()
    memories: Sequence[StoredMemory] = ()
    lines: Sequence[Line] = ()
    threads: Sequence[Thread] = ()
    people: Mapping[str, str] = field(default_factory=dict)
    crafts: Sequence[str] = ()
    interests: Sequence[Interest] = ()
    places: Mapping[str, str] = field(default_factory=dict)
    set_aside: Sequence[str] = ()
    know_how: Mapping[str, Sequence[Tip]] = field(default_factory=dict)
    faded: Sequence[StoredMemory] = ()
    on_mind: Sequence[OnMind] = ()
    done: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class Keep:
    """A memory to keep for a long time, in new words if any. `memory_id` is
    internal: the resident chose it by its number in the prompt."""

    memory_id: int
    words: str | None = None


@dataclass(frozen=True, slots=True)
class Reflection:
    """What came of a night's reflection. `beliefs` is None to leave them as they
    are; `let_go` and `let_go_interests` are what it let go of, by internal id;
    `new_craft` a craft it asks to learn and `take_up` a set-aside one it takes up
    again, if any; `half_remembered` the words faded memories are now half
    remembered as; `views` what it now thinks of what is on its mind."""

    beliefs: list[ProposedBelief] | None
    keep: tuple[Keep, ...] = ()
    character: tuple[ProposedLine, ...] = ()
    let_go: tuple[LetGo, ...] = ()
    summary: str | None = None
    notes: tuple[str, ...] = ()
    threads: tuple[ProposedThread, ...] = ()
    interests: tuple[ProposedInterest, ...] = ()
    let_go_interests: tuple[int, ...] = ()
    new_craft: ProposedCraft | None = None
    take_up: str | None = None
    know_how: tuple[ProposedTip, ...] = ()
    half_remembered: tuple[HalfRemembered, ...] = ()
    settled: tuple[ProposedStatement, ...] = ()
    views: tuple[ProposedView, ...] = ()


@dataclass(frozen=True, slots=True)
class HalfRemembered:
    """The few words a faded memory is now half remembered as. `memory_id` is
    internal: it chose the memory by its number in the prompt."""

    memory_id: int
    words: str


def thread_kinds(people: Mapping[str, str]) -> dict[str, tuple[ThreadKind, str | None]]:
    """The kinds of thread, as a reflection names them, each with its kind and whom
    a promise is to: by name, from the people it knows (`people`, by internal key)."""
    kinds: dict[str, tuple[ThreadKind, str | None]] = {
        "project": ("project", None),
        "question": ("question", None),
        "promise to yourself": ("promise", None),
    }
    for person, name in people.items():
        kinds[f"promise to {name}"] = ("promise", person)
    return kinds


def reflection_schema(shown: Shown) -> dict[str, Any]:
    """The shape of a reflection's answer, a part for each thing it was `shown`
    (some only when there is any); its numbers are checked when it is read."""
    properties: dict[str, Any] = {"summary": STRING}
    if shown.activities:
        properties["beliefs"] = list_of(
            {
                "activity": one_of(shown.activities),
                "effect": one_of(EFFECTS),
                "text": STRING,
            }
        )
    properties["keep"] = list_of({"number": INTEGER, "words": STRING})
    properties["character"] = list_of(
        {"line": INTEGER, "text": STRING, "evidence": STRING}
    )
    properties["let_go"] = list_of({"line": INTEGER, "evidence": STRING})
    properties["threads"] = list_of(
        {
            "thread": INTEGER,
            "kind": one_of(thread_kinds(shown.people)),
            "craft": one_of(["none", *shown.crafts]),
            "text": STRING,
            "evidence": STRING,
            "outcome": one_of(OUTCOMES),
        }
    )
    properties["interests"] = list_of(
        {
            "interest": INTEGER,
            "name": STRING,
            "evidence": STRING,
            "activity": one_of([*shown.done, "none"]),
        }
    )
    properties["let_go_interests"] = array_of(INTEGER)
    names = shown.places.values()
    properties["new_craft"] = object_schema(
        {
            "name": STRING,
            "place": one_of([*dict.fromkeys(names), "nowhere"]),
            "reason": STRING,
            "evidence": STRING,
        }
    )
    if shown.set_aside:
        properties["take_up"] = one_of([*shown.set_aside, ""])
    if shown.know_how:
        properties["know_how"] = list_of(
            {
                "craft": one_of(shown.know_how),
                "tip": INTEGER,
                "text": STRING,
                "evidence": STRING,
                "drop": BOOLEAN,
            }
        )
    if shown.faded:
        properties["half_remembered"] = list_of({"memory": INTEGER, "words": STRING})
    if shown.on_mind:
        properties["views"] = list_of(
            {"subject": INTEGER, "text": STRING, "evidence": STRING, "why": STRING}
        )
    properties["settled"] = list_of(
        {"about": STRING, "text": STRING, "evidence": STRING}
    )
    properties["notes"] = array_of(STRING)
    return object_schema(properties)


def parse_reflection(text: str, shown: Shown) -> Reflection | None:
    """Read a reflection's answer against what it was `shown`, keeping only what
    holds up; None if the answer cannot be used at all."""
    data = json_object(text, "reflection")
    if data is None:
        return None
    beliefs = None
    if shown.activities:
        if not isinstance(data.get("beliefs"), list):
            return None
        beliefs = _beliefs(data["beliefs"], shown.activities)
    return Reflection(
        beliefs=beliefs,
        keep=_keeps(data.get("keep"), shown.memories),
        summary=_summary(data.get("summary")),
        notes=_notes(data.get("notes")),
        character=_lines(data.get("character"), shown.lines),
        let_go=_let_go(data.get("let_go"), shown.lines),
        threads=_threads(
            data.get("threads"), shown.threads, shown.people, shown.crafts
        ),
        interests=_interests(data.get("interests"), shown.interests, shown.done),
        let_go_interests=_let_go_interests(
            data.get("let_go_interests"), shown.interests
        ),
        new_craft=_new_craft(data.get("new_craft"), shown.places),
        take_up=data.get("take_up") if data.get("take_up") in shown.set_aside else None,
        know_how=_tips(data.get("know_how"), shown.know_how),
        half_remembered=_half_remembered(data.get("half_remembered"), shown.faded),
        settled=_settled(data.get("settled")),
        views=_views(data.get("views"), shown.on_mind),
    )


def _views(items: object, on_mind: Sequence[OnMind]) -> tuple[ProposedView, ...]:
    """The views given of what is on its mind, by number, each subject once."""
    found: dict[str, ProposedView] = {}
    for item in objects(items):
        on = by_number(item.get("subject"), on_mind)
        said = texts(item, "text", "evidence", "why")
        if on is None or said is None:
            continue
        text, evidence, why = said
        if text:
            found.setdefault(on.subject, ProposedView(on.subject, text, evidence, why))
    return tuple(found.values())


def _settled(items: object) -> tuple[ProposedStatement, ...]:
    """What it settles about itself, each given in full."""
    proposed = []
    for item in objects(items):
        said = texts(item, "about", "text", "evidence")
        if said is None:
            continue
        about, text, evidence = said
        if about and text:
            proposed.append(ProposedStatement(about, text, evidence))
    return tuple(proposed)


def _half_remembered(
    items: object, faded: Sequence[StoredMemory]
) -> tuple[HalfRemembered, ...]:
    """The few words given for faded memories, by number, each once."""
    found: dict[int, HalfRemembered] = {}
    for item in objects(items):
        memory, words = by_number(item.get("memory"), faded), item.get("words")
        if memory is not None and isinstance(words, str) and words.strip():
            found.setdefault(memory.id, HalfRemembered(memory.id, words.strip()))
    return tuple(found.values())


def _tips(
    items: object, know_how: Mapping[str, Sequence[Tip]]
) -> tuple[ProposedTip, ...]:
    """The tips given for crafts practiced today: new ones, and ones the craft has,
    by number, reworded or dropped."""
    proposed = []
    for item in objects(items):
        craft, number, drop = item.get("craft"), item.get("tip"), item.get("drop")
        said = texts(item, "text", "evidence")
        if craft not in know_how or said is None or not isinstance(drop, bool):
            continue
        text, evidence = said
        tip = by_number(number, know_how[craft])
        if tip is not None:
            proposed.append(ProposedTip(craft, text, evidence, tip.id, drop))
        elif is_new(number) and text and not drop:
            proposed.append(ProposedTip(craft, text, evidence))
    return tuple(proposed)


def _new_craft(item: object, places: Mapping[str, str]) -> ProposedCraft | None:
    """The craft asked for, if any, with its place given by its internal key."""
    if not isinstance(item, dict):
        return None
    keys = {place_name: key for key, place_name in places.items()}
    place, said = item.get("place"), texts(item, "name", "reason", "evidence")
    if not isinstance(place, str) or place not in keys or said is None:
        return None
    name, reason, evidence = said
    return ProposedCraft(name, keys[place], reason, evidence) if name else None


def _interests(
    items: object, interests: Sequence[Interest], done: Sequence[str] = ()
) -> tuple[ProposedInterest, ...]:
    """The interests the day fed, held or new, each with the day's activity that fed
    it, if it was one of `done`."""
    proposed = []
    for item in objects(items):
        number, activity = item.get("interest"), item.get("activity")
        held = by_number(number, interests)
        said = texts(item, "name", "evidence")
        if said is None or (held is None and not is_new(number)):
            continue
        name, evidence = said
        if held is not None or name:
            interest_id = held.id if held is not None else None
            fed = activity if activity in done else None
            proposed.append(ProposedInterest(name, evidence, interest_id, fed))
    return tuple(proposed)


def _let_go_interests(items: object, held: Sequence[Interest]) -> tuple[int, ...]:
    """The internal ids of the interests `held` that it lets go of, by number, each
    once."""
    if not isinstance(items, list):
        return ()
    going = (by_number(number, held) for number in items)
    return tuple(dict.fromkeys(i.id for i in going if i is not None))


def _threads(
    items: object,
    threads: Sequence[Thread],
    people: Mapping[str, str],
    crafts: Sequence[str],
) -> tuple[ProposedThread, ...]:
    """The threads given: open ones by number, and new ones of a known kind."""
    kinds = thread_kinds(people)
    proposed = []
    for item in objects(items):
        number, outcome = item.get("thread"), item.get("outcome")
        kind, craft = item.get("kind"), item.get("craft")
        said = texts(item, "text", "evidence")
        if said is None or outcome not in OUTCOMES:
            continue
        words, evidence = said
        held = by_number(number, threads)
        if held is not None:
            proposed.append(ProposedThread(words, evidence, outcome, held.id))
        elif is_new(number) and kind in kinds and words:
            thread_kind, person = kinds[kind]
            proposed.append(
                ProposedThread(
                    words,
                    evidence,
                    outcome,
                    kind=thread_kind,
                    person=person,
                    craft=craft if craft in crafts else None,
                )
            )
    return tuple(proposed)


def _summary(value: object) -> str | None:
    """The day summed up, if it is some text of a sensible length."""
    if not isinstance(value, str):
        return None
    summary = one_line(value)
    return summary if 0 < len(summary) <= MAX_SUMMARY_CHARS else None


def _notes(items: object) -> tuple[str, ...]:
    """The notes for tomorrow, each once and short, at most MAX_NOTES of them."""
    if not isinstance(items, list):
        return ()
    notes = [
        one_line(item)
        for item in items
        if isinstance(item, str) and 0 < len(item.strip()) <= MAX_NOTE_CHARS
    ]
    return tuple(dict.fromkeys(notes))[:MAX_NOTES]


def _lines(items: object, lines: Sequence[Line]) -> tuple[ProposedLine, ...]:
    """The lines given, each new or one of the `lines` it may change, by number."""
    proposed = []
    for item in objects(items):
        number = item.get("line")
        held = by_number(number, lines)
        said = texts(item, "text", "evidence")
        if said is None or (held is None and not is_new(number)):
            continue
        words, evidence = said
        if words:
            line_id = held.id if held is not None else None
            proposed.append(ProposedLine(words, evidence, line_id))
    return tuple(proposed)


def _let_go(items: object, lines: Sequence[Line]) -> tuple[LetGo, ...]:
    """The `lines` it lets go of, by number, each with its evidence, each once."""
    going = []
    for item in objects(items):
        line, evidence = by_number(item.get("line"), lines), item.get("evidence", "")
        if line is not None and isinstance(evidence, str):
            going.append(LetGo(line.id, evidence.strip()))
    return tuple(dict.fromkeys(going))


def _keeps(items: object, memories: Sequence[StoredMemory]) -> tuple[Keep, ...]:
    """The moments chosen by number, each once, at most MAX_KEPT of them."""
    chosen: dict[int, Keep] = {}
    for item in objects(items):
        if len(chosen) == MAX_KEPT:
            break
        memory = by_number(item.get("number"), memories)
        if memory is not None and memory.id not in chosen:
            words = item.get("words")
            words = words.strip() if isinstance(words, str) else ""
            chosen[memory.id] = Keep(memory.id, words or None)
    return tuple(chosen.values())


def _beliefs(items: object, activities: Sequence[str]) -> list[ProposedBelief]:
    """The well-formed beliefs about known activities."""
    known = set(activities)
    proposed = []
    for item in objects(items):
        activity, effect, words = (
            item.get("activity"),
            item.get("effect"),
            item.get("text"),
        )
        if (
            activity in known
            and effect in EFFECTS
            and isinstance(words, str)
            and words.strip()
        ):
            proposed.append(ProposedBelief(words.strip(), activity, effect))
    return proposed
