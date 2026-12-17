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
from hearth.thinking.answers import json_object, list_of, object_schema
from hearth.toml_files import is_whole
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


def thread_kinds(people: Mapping[str, str]) -> list[str]:
    """The kinds of thread, as a reflection names them: a promise is named by whom
    it is to, from the people it knows (`people`, by internal key)."""
    return ["project", "question", "promise to yourself"] + [
        f"promise to {name}" for name in people.values()
    ]


def reflection_schema(shown: Shown) -> dict[str, Any]:
    """The shape of a reflection's answer, a part for each thing it was `shown`
    (some only when there is any); its numbers are checked when it is read."""
    properties: dict[str, Any] = {"summary": {"type": "string"}}
    if shown.activities:
        properties["beliefs"] = list_of(
            {
                "activity": {"type": "string", "enum": list(shown.activities)},
                "effect": {"type": "string", "enum": list(EFFECTS)},
                "text": {"type": "string"},
            }
        )
    properties["keep"] = list_of(
        {"number": {"type": "integer"}, "words": {"type": "string"}}
    )
    properties["character"] = list_of(
        {
            "line": {"type": "integer"},
            "text": {"type": "string"},
            "evidence": {"type": "string"},
        }
    )
    properties["let_go"] = list_of(
        {"line": {"type": "integer"}, "evidence": {"type": "string"}}
    )
    properties["threads"] = list_of(
        {
            "thread": {"type": "integer"},
            "kind": {"type": "string", "enum": thread_kinds(shown.people)},
            "craft": {"type": "string", "enum": ["none", *shown.crafts]},
            "text": {"type": "string"},
            "evidence": {"type": "string"},
            "outcome": {"type": "string", "enum": list(OUTCOMES)},
        }
    )
    properties["interests"] = list_of(
        {
            "interest": {"type": "integer"},
            "name": {"type": "string"},
            "evidence": {"type": "string"},
            "activity": {"type": "string", "enum": [*shown.done, "none"]},
        }
    )
    properties["let_go_interests"] = {"type": "array", "items": {"type": "integer"}}
    names = shown.places.values()
    properties["new_craft"] = object_schema(
        {
            "name": {"type": "string"},
            "place": {"type": "string", "enum": [*dict.fromkeys(names), "nowhere"]},
            "reason": {"type": "string"},
            "evidence": {"type": "string"},
        }
    )
    if shown.set_aside:
        properties["take_up"] = {"type": "string", "enum": [*shown.set_aside, ""]}
    if shown.know_how:
        properties["know_how"] = list_of(
            {
                "craft": {"type": "string", "enum": list(shown.know_how)},
                "tip": {"type": "integer"},
                "text": {"type": "string"},
                "evidence": {"type": "string"},
                "drop": {"type": "boolean"},
            }
        )
    if shown.faded:
        properties["half_remembered"] = list_of(
            {"memory": {"type": "integer"}, "words": {"type": "string"}}
        )
    if shown.on_mind:
        properties["views"] = list_of(
            {
                "subject": {"type": "integer"},
                "text": {"type": "string"},
                "evidence": {"type": "string"},
                "why": {"type": "string"},
            }
        )
    properties["settled"] = list_of(
        {
            "about": {"type": "string"},
            "text": {"type": "string"},
            "evidence": {"type": "string"},
        }
    )
    properties["notes"] = {"type": "array", "items": {"type": "string"}}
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
        let_go_interests=_by_number(data.get("let_go_interests"), shown.interests),
        new_craft=_new_craft(data.get("new_craft"), shown.places),
        take_up=data.get("take_up") if data.get("take_up") in shown.set_aside else None,
        know_how=_tips(data.get("know_how"), shown.know_how),
        half_remembered=_half_remembered(data.get("half_remembered"), shown.faded),
        settled=_settled(data.get("settled")),
        views=_views(data.get("views"), shown.on_mind),
    )


def _dicts(items: object) -> list[dict[str, Any]]:
    """The objects in a list the answer gave, if it gave one; anything else in it
    is passed over."""
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _views(items: object, on_mind: Sequence[OnMind]) -> tuple[ProposedView, ...]:
    """The views given of what is on its mind, by number, each subject once; they
    are checked when they are taken in (see views)."""
    found: dict[str, ProposedView] = {}
    for item in _dicts(items):
        number, text = item.get("subject"), item.get("text")
        evidence, why = item.get("evidence"), item.get("why")
        if (
            is_whole(number)
            and 1 <= number <= len(on_mind)
            and isinstance(text, str)
            and isinstance(evidence, str)
            and isinstance(why, str)
            and text.strip()
        ):
            subject = on_mind[number - 1].subject
            found.setdefault(
                subject,
                ProposedView(subject, text.strip(), evidence.strip(), why.strip()),
            )
    return tuple(found.values())


def _settled(items: object) -> tuple[ProposedStatement, ...]:
    """What it settles about itself, each given in full; they are checked when they
    are taken in (see settled)."""
    proposed = []
    for item in _dicts(items):
        about, text, evidence = (
            item.get("about"),
            item.get("text"),
            item.get("evidence"),
        )
        if (
            isinstance(about, str)
            and isinstance(text, str)
            and isinstance(evidence, str)
            and about.strip()
            and text.strip()
        ):
            proposed.append(
                ProposedStatement(about.strip(), text.strip(), evidence.strip())
            )
    return tuple(proposed)


def _half_remembered(
    items: object, faded: Sequence[StoredMemory]
) -> tuple[HalfRemembered, ...]:
    """The few words given for faded memories, by number, each once; their length
    is checked when they are kept (see memory)."""
    found: dict[int, HalfRemembered] = {}
    for item in _dicts(items):
        number, words = item.get("memory"), item.get("words")
        if (
            is_whole(number)
            and 1 <= number <= len(faded)
            and isinstance(words, str)
            and words.strip()
        ):
            memory_id = faded[number - 1].id
            found.setdefault(memory_id, HalfRemembered(memory_id, words.strip()))
    return tuple(found.values())


def _tips(
    items: object, know_how: Mapping[str, Sequence[Tip]]
) -> tuple[ProposedTip, ...]:
    """The tips given for crafts practiced today: new ones (number 0), and ones
    the craft has, by number, reworded or dropped. They are checked when they are
    taken in (see knowhow)."""
    proposed = []
    for item in _dicts(items):
        craft, number = item.get("craft"), item.get("tip")
        text, evidence, drop = item.get("text"), item.get("evidence"), item.get("drop")
        if (
            craft not in know_how
            or not is_whole(number)
            or not 0 <= number <= len(know_how[craft])
            or not isinstance(text, str)
            or not isinstance(evidence, str)
            or not isinstance(drop, bool)
        ):
            continue
        tip_id = know_how[craft][number - 1].id if number else None
        if tip_id is None and (drop or not text.strip()):
            continue
        proposed.append(
            ProposedTip(craft, text.strip(), evidence.strip(), tip_id, drop)
        )
    return tuple(proposed)


def _new_craft(item: object, places: Mapping[str, str]) -> ProposedCraft | None:
    """The craft asked for, if any, with its place given by its internal key. The
    ask itself is checked when it is taken in (see crafts)."""
    if not isinstance(item, dict):
        return None
    name, place, reason, evidence = (
        item.get("name"),
        item.get("place"),
        item.get("reason"),
        item.get("evidence"),
    )
    keys = {place_name: key for key, place_name in places.items()}
    if not (
        isinstance(name, str)
        and name.strip()
        and place in keys
        and isinstance(reason, str)
        and isinstance(evidence, str)
    ):
        return None
    return ProposedCraft(name.strip(), keys[place], reason.strip(), evidence.strip())


def _interests(
    items: object, interests: Sequence[Interest], done: Sequence[str] = ()
) -> tuple[ProposedInterest, ...]:
    """The interests the day fed: held ones by number, and new ones (number 0), each
    with the day's activity that fed it, if it was one of `done`."""
    proposed = []
    for item in _dicts(items):
        number, name, evidence = (
            item.get("interest"),
            item.get("name"),
            item.get("evidence"),
        )
        if not (
            is_whole(number)
            and 0 <= number <= len(interests)
            and isinstance(name, str)
            and isinstance(evidence, str)
        ):
            continue
        interest_id = interests[number - 1].id if number else None
        activity = item.get("activity")
        if interest_id is not None or name.strip():
            proposed.append(
                ProposedInterest(
                    name.strip(),
                    evidence.strip(),
                    interest_id,
                    activity if activity in done else None,
                )
            )
    return tuple(proposed)


def _by_number(items: object, held: Sequence[Interest]) -> tuple[int, ...]:
    """The internal ids of the interests `held` that it lets go of, named by number,
    each once."""
    if not isinstance(items, list):
        return ()
    ids = [
        held[number - 1].id
        for number in items
        if is_whole(number) and 1 <= number <= len(held)
    ]
    return tuple(dict.fromkeys(ids))


def _threads(
    items: object,
    threads: Sequence[Thread],
    people: Mapping[str, str],
    crafts: Sequence[str],
) -> tuple[ProposedThread, ...]:
    """The threads given: new ones (number 0) of a known kind, and open ones by
    number."""
    by_kind: dict[str, tuple[ThreadKind, str | None]] = {
        "project": ("project", None),
        "question": ("question", None),
        "promise to yourself": ("promise", None),
    }
    for person, name in people.items():
        by_kind[f"promise to {name}"] = ("promise", person)
    proposed = []
    for item in _dicts(items):
        number, words, evidence = (
            item.get("thread"),
            item.get("text"),
            item.get("evidence"),
        )
        outcome, kind, craft = item.get("outcome"), item.get("kind"), item.get("craft")
        if not (
            is_whole(number)
            and 0 <= number <= len(threads)
            and outcome in OUTCOMES
            and isinstance(words, str)
            and isinstance(evidence, str)
        ):
            continue
        if number:
            proposed.append(
                ProposedThread(
                    words.strip(), evidence.strip(), outcome, threads[number - 1].id
                )
            )
        elif kind in by_kind and words.strip():
            thread_kind, person = by_kind[kind]
            proposed.append(
                ProposedThread(
                    words.strip(),
                    evidence.strip(),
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
    """The lines given, each new (number 0) or one of the `lines` it may change, by
    number."""
    proposed = []
    for item in _dicts(items):
        number, words, evidence = (
            item.get("line"),
            item.get("text"),
            item.get("evidence"),
        )
        if not (
            is_whole(number)
            and 0 <= number <= len(lines)
            and isinstance(words, str)
            and words.strip()
            and isinstance(evidence, str)
        ):
            continue
        line_id = lines[number - 1].id if number else None
        proposed.append(ProposedLine(words.strip(), evidence.strip(), line_id))
    return tuple(proposed)


def _let_go(items: object, lines: Sequence[Line]) -> tuple[LetGo, ...]:
    """The `lines` it lets go of, by number, each with the evidence it gave (which
    only one of the owner's needs), each once."""
    going = []
    for item in _dicts(items):
        number, evidence = item.get("line"), item.get("evidence", "")
        if is_whole(number) and 1 <= number <= len(lines) and isinstance(evidence, str):
            going.append(LetGo(lines[number - 1].id, evidence.strip()))
    return tuple(dict.fromkeys(going))


def _keeps(items: object, memories: Sequence[StoredMemory]) -> tuple[Keep, ...]:
    """The moments chosen by number, each once, at most MAX_KEPT of them."""
    chosen: dict[int, Keep] = {}
    for item in _dicts(items):
        if len(chosen) == MAX_KEPT:
            break
        number, words = item.get("number"), item.get("words")
        if is_whole(number) and 1 <= number <= len(memories):
            memory = memories[number - 1]
            if memory.id not in chosen:
                words = words.strip() if isinstance(words, str) else ""
                chosen[memory.id] = Keep(memory.id, words or None)
    return tuple(chosen.values())


def _beliefs(items: object, activities: Sequence[str]) -> list[ProposedBelief]:
    """The well-formed beliefs about known activities."""
    known = set(activities)
    proposed = []
    for item in _dicts(items):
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
