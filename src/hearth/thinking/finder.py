"""What the resident comes across: made up by the model for the place, or picked from
the list (see town.finds).

Plain code decides when something is come across and which kind it is (see finds):
an object to pick up, or a sight to look at. The model is told where the resident is
(the place and what is in it, the time of day, the weather, what it was doing) and
which kind, and makes up one thing that could be there, though it may be a surprise:
an object small, ordinary and lying about, that it could carry, and nothing alive,
valuable, sharp or dangerous, no money or messages, nothing that belongs to anyone,
nothing magical; a sight only seen. Gentle, and right for anyone of any age. It gives
its name ("a blue feather") and the rest of how coming across it reads, after "found"
or "saw" ("caught in the reeds"), which are joined into one line that always begins
with the name. When plain code asks for a broken object (see finds' broken_to_find),
it says what is wrong with it too, something patient paws could mend at a workbench
("two of its ribs are bent").

What it says is checked: a short name with "a", "an" or "some", one short line once
joined, not like anything in its collection, on the shelf of half-mended things,
found lately or listed, what is wrong with a broken one short too and not said in
its line as well, and never calling it by its kind (see made_up_thing, which checks
the gifts the model makes up too: see offering). When the model cannot be asked (the
day's allowance, a model that cannot be reached, an answer that stopped early or
does not hold up), something listed is come across instead, as it always is with
simple rules, and it is whole.
"""

import json
import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from hearth.remembering.fixation import content_words
from hearth.thinking.answers import object_schema
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask_or_none
from hearth.thinking.prompts import Surroundings, bulleted, town_named
from hearth.thinking.providers.request import Provider, Request
from hearth.town.finds import Find, Finds, Kind
from hearth.town.happenings import too_close
from hearth.words import one_line

log = logging.getLogger(__name__)

MAX_TOKENS = 1024
# A find's name is a few words, and how coming across it reads one short line.
MAX_NAME_WORDS = 8
MAX_WORDS = 16
MAX_CHARS = 120
# The rest of its line is short enough that the whole line is, whatever its name.
MAX_REST_WORDS = MAX_WORDS - MAX_NAME_WORDS
# What is wrong with a broken one is a short clause.
MAX_WRONG_WORDS = 10
# What a name begins with, so "kept a blue feather" reads right.
ARTICLES = ("a ", "an ", "some ")
# A broken one's line says what is wrong with it, which only what is wrong may say,
# when the rest of it shares this many of the main words of what is wrong (or all
# of them, when there are fewer).
SAID_WRONG_WORDS = 2

# Its name, and the rest of how coming across it reads, after the name: the two are
# joined into one line, so it always begins with its name.
FIND_SCHEMA = object_schema({"name": {"type": "string"}, "rest": {"type": "string"}})
# A broken one says what is wrong with it too.
BROKEN_FIND_SCHEMA = object_schema(
    {**FIND_SCHEMA["properties"], "wrong": {"type": "string"}}
)


@dataclass(frozen=True, slots=True)
class FindContext:
    """Where the resident is and how things stand (see prompts.Surroundings: its
    `doing` is what it was doing), and the moment; which kind of thing to come
    across; the names it must not be like (see Finds.to_avoid); and whether it is
    broken (only ever an object: see finds' broken_to_find)."""

    around: Surroundings
    at: datetime
    kind: Kind
    avoid: tuple[str, ...]
    broken: bool = False


class Finder(Protocol):
    def find(
        self, context: FindContext, rng: random.Random
    ) -> tuple[Find, bool] | None:
        """What it comes across, and whether it was made up; or None if nothing
        can be found."""
        ...


class ScriptedFinder:
    """With simple rules: something listed for the place, of the kind asked for
    when one can be."""

    def __init__(self, finds: Finds) -> None:
        self.finds = finds

    def find(
        self, context: FindContext, rng: random.Random
    ) -> tuple[Find, bool] | None:
        listed = self.finds.pick_listed(
            context.around.place, context.at, rng, context.kind
        )
        return (listed, False) if listed is not None else None


class ModelFinder:
    """The model makes up what it comes across, with the small model; when it cannot
    be asked, or its answer does not hold up, something listed instead."""

    def __init__(
        self,
        provider: Provider,
        species: str,
        budget: Budget,
        finds: Finds,
        town: str | None = None,
    ) -> None:
        self.provider = provider
        self.species = species
        self.budget = budget
        self.scripted = ScriptedFinder(finds)
        self.town = town

    def find(
        self, context: FindContext, rng: random.Random
    ) -> tuple[Find, bool] | None:
        model = self.provider.routine_model
        if self.budget.allows(model):
            made = self._make_up(context, model)
            if made is not None:
                return made, True
        return self.scripted.find(context, rng)

    def _make_up(self, context: FindContext, model: str) -> Find | None:
        request = Request(
            model=model,
            system=finder_system_prompt(self.species, self.town),
            prompt=find_prompt(context),
            max_tokens=MAX_TOKENS,
            effort="low",
            schema=BROKEN_FIND_SCHEMA if context.broken else FIND_SCHEMA,
            repeated=True,
        )
        text = ask_or_none(self.provider, self.budget, request, "come across something")
        if text is None:
            return None
        return parse_find(text, context, self.species)


def finder_system_prompt(species: str, town: str | None = None) -> str:
    return (
        f"You make up the small things a {species} comes across in "
        f"{town_named(town, 'quiet little town')}, where it lives on its own: things "
        "to pick up and keep, and sights to "
        "stop and look at. Each time you are asked, make up one, of the kind asked "
        "for.\n\n"
        "Something to pick up is small, ordinary and found lying about: a brass "
        "button between the floorboards, a blue feather in the reeds, a bottle cap "
        f"in the moss. It is small enough for a {species} to carry in its paws. "
        "Nothing alive, valuable, sharp or dangerous; no money, letters or "
        "messages; nothing that belongs to anyone or needs giving back; nothing "
        "magical.\n\n"
        "When you are asked for something broken, it is still all of that, with "
        "a small, everyday fault that patient paws and simple tools could mend at a "
        "workbench: a hinge come loose, a button missing, a cog that slips. Never "
        "anything sharp, jagged or dangerous, such as broken glass. Say what is "
        f"wrong with it in a short lowercase clause of at most {MAX_WRONG_WORDS} "
        'words that reads on its own, with no full stop ("two of its ribs are '
        'bent", "it plays three notes and stops"). Its name only says what it '
        'is, and the rest of its line only where it lies ("in the reeds"): every '
        "fault is told in what is wrong, never in its line.\n\n"
        "A sight is only seen, never taken: a heron standing on one leg, frost on "
        "a spider's web, a rainbow over the stream. It may be passing or still.\n\n"
        "It belongs to the place: something that could be there, though it may be "
        "a surprise. Keep it gentle and right for anyone of any age. It must not be "
        "like any of the things you are told it already has or came across.\n\n"
        f'Give its name, a few words beginning with "a", "an" or "some" ("a blue '
        'feather"), and the rest of its line: the lowercase words that follow its '
        'name to say where or how it was ("caught in the reeds"), at most '
        f"{MAX_REST_WORDS} words with no full stop, never the name again. "
        f'Together they make one line of at most {MAX_WORDS} words ("a blue '
        'feather caught in the reeds"). The line is '
        'read in its log after "found", for something picked up, or "saw", for a '
        "sight, so it describes the thing and is not a sentence of its own: what "
        'moves is told with -ing words ("saw a heron standing on one leg", "saw '
        'sunlight sliding across the floor"), and anything else that happens in the '
        'past tense ("as the breeze stirred the window"); never "a heron stands on '
        f'one leg". Never name the {species} or call it the {species}.'
    )


def find_prompt(context: FindContext) -> str:
    parts = context.around.lines()
    if context.around.doing:
        parts.append(f"It was {context.around.doing}.")
    parts += bulleted(
        "What it already has or came across, not to be repeated:", context.avoid
    )
    if context.broken:
        ask = (
            'Make up something broken to pick up: it will read "found ..." in its '
            "log. Say what is wrong with it too."
        )
    elif context.kind == "object":
        ask = 'Make up something to pick up: it will read "found ..." in its log.'
    else:
        ask = 'Make up a sight: it will read "saw ..." in its log.'
    parts += ["", ask]
    return "\n".join(parts)


def parse_find(text: str, context: FindContext, species: str = "") -> Find | None:
    """The find the model made up, or None, logged, if it does not hold up: not the
    JSON asked for, or not a thing that holds up (see made_up_thing)."""
    try:
        data = json.loads(text)
    except ValueError as error:
        log.warning("The find made up could not be used: %s", error)
        return None
    thing = made_up_thing(data, context.broken, context.avoid, species, "find made up")
    if thing is None:
        return None
    name, line, wrong = thing
    return Find(
        name=name,
        place=context.around.place,
        kind=context.kind,
        text=line,
        wrong=wrong,
    )


def made_up_thing(
    data: Any, broken: bool, avoid: Sequence[str], species: str, what: str
) -> tuple[str, str, str | None] | None:
    """A thing the model made up, from the object it answered with (`data`): its
    name, how coming across it reads (its name and the rest of its line, joined),
    and what is wrong with it if it is `broken`, each tidied; or None, logged as the
    `what` ("find made up"), if it does not hold up: a name that is not a few words
    with "a", "an" or "some", a line that is not one short line, what is wrong with
    a broken one missing or not one short clause, or said in its line too (see
    SAID_WRONG_WORDS), calling the resident by its kind, or too like what it must
    not be like (`avoid`)."""
    try:
        name = one_line(data["name"]).strip().rstrip(".").strip()
        rest = one_line(data["rest"]).strip().rstrip(".").strip()
        multiline = "\n" in str(data["rest"]).strip()
        wrong = one_line(data["wrong"]).strip().rstrip(".").strip() if broken else None
    except (KeyError, TypeError) as error:
        log.warning("The %s could not be used: %s", what, error)
        return None
    lowered = name.lower()
    if not lowered.startswith(ARTICLES) or len(name.split()) > MAX_NAME_WORDS:
        log.warning("The %s had no proper name: %r", what, name)
        return None
    # The rest may begin with the name again, as a whole line would.
    # Or with "found" or "saw" before it, as its log reads it.
    for start in (lowered, f"found {lowered}", f"saw {lowered}"):
        if rest.lower() == start or rest.lower().startswith(f"{start} "):
            rest = rest[len(start) :].strip()
            break
    line = joined(name, rest)
    if multiline or len(line.split()) > MAX_WORDS or len(line) > MAX_CHARS:
        log.warning("The %s was not one short line: %r", what, line)
        return None
    if wrong is not None and (
        not wrong or len(wrong.split()) > MAX_WRONG_WORDS or len(wrong) > MAX_CHARS
    ):
        log.warning("What is wrong with the %s was not short: %r", what, wrong)
        return None
    if wrong is not None and says_wrong(rest, wrong):
        log.warning("The %s said what is wrong with it in its line: %r", what, line)
        return None
    if species and any(
        f"the {species.lower()}" in words.lower() for words in (line, wrong or "")
    ):
        log.warning("The %s called it the %s: %r", what, species, line)
        return None
    if too_close(name, avoid):
        log.info("The %s was too like one it has: %r", what, name)
        return None
    return name, line, wrong


def joined(name: str, rest: str) -> str:
    """A made-up thing's line: its name, and the rest of the line after it, if any
    (with no space before a comma or semicolon it begins with)."""
    if not rest:
        return name
    return f"{name}{rest}" if rest.startswith((",", ";")) else f"{name} {rest}"


def says_wrong(rest: str, wrong: str) -> bool:
    """Whether the rest of a broken thing's line says what is wrong with it: it
    shares SAID_WRONG_WORDS of the main words of what is wrong, or all of them when
    there are fewer ("with a bent tip", for "its tip is bent")."""
    faults = content_words(wrong)
    shared = content_words(rest) & faults
    return bool(faults) and len(shared) >= min(SAID_WRONG_WORDS, len(faults))
