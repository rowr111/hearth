"""What the resident comes across: made up by the model for the place, or picked from
the list. Plain code decides when, and whether an object or a sight; the model makes
up one thing that could be there. What it says is checked (made_up_thing); when it
cannot be asked, or its answer does not hold up, something listed is found, whole.
"""

import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from hearth.remembering.fixation import content_words
from hearth.thinking.answers import json_object, line_of, object_schema
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask_or_none
from hearth.thinking.prompts import Surroundings, bulleted, town_named
from hearth.thinking.providers.request import Provider, Request
from hearth.town.finds import Find, Finds, Kind
from hearth.town.happenings import too_close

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
# Main words a broken thing's line shares with its fault before it counts as telling
# it, which only `wrong` may.
SAID_WRONG_WORDS = 2

# Its name, and the rest of its line after the name.
FIND_SCHEMA = object_schema({"name": {"type": "string"}, "rest": {"type": "string"}})
# A broken one says what is wrong with it too.
BROKEN_FIND_SCHEMA = object_schema(
    {**FIND_SCHEMA["properties"], "wrong": {"type": "string"}}
)


@dataclass(frozen=True, slots=True)
class FindContext:
    """What to come across, and where; `broken` only ever for an object."""

    around: Surroundings
    at: datetime
    kind: Kind
    avoid: tuple[str, ...]
    broken: bool = False


class Finder(Protocol):
    def find(
        self, context: FindContext, rng: random.Random
    ) -> tuple[Find, bool] | None:
        """What it comes across and whether made up, or None if nothing can be."""
        ...


class ScriptedFinder:
    """With simple rules: something listed for the place, of the kind if it can be."""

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
    """The small model makes up what it comes across, or else something listed."""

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
    """The find the model made up, or None, logged, if it does not hold up."""
    data = json_object(text, "find made up")
    if data is None:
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
    """A find or gift the model made up: its name, its whole line, and what is wrong
    if `broken`; or None, logged as `what`, if it does not hold up."""
    try:
        name = line_of(data["name"])
        rest = line_of(data["rest"])
        multiline = "\n" in data["rest"].strip()
        wrong = line_of(data["wrong"]) if broken else None
    except (KeyError, TypeError) as error:
        log.warning("The %s could not be used: %s", what, error)
        return None
    lowered = name.lower()
    if not lowered.startswith(ARTICLES) or len(name.split()) > MAX_NAME_WORDS:
        log.warning("The %s had no proper name: %r", what, name)
        return None
    # The rest may repeat the name, perhaps after "found" or "saw".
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
    """Its name and the rest of its line, with no space before a "," or ";"."""
    if not rest:
        return name
    return f"{name}{rest}" if rest.startswith((",", ";")) else f"{name} {rest}"


def says_wrong(rest: str, wrong: str) -> bool:
    """Whether a broken thing's line tells its fault: it shares SAID_WRONG_WORDS of
    its main words, or all if fewer ("with a bent tip", for "its tip is bent")."""
    faults = content_words(wrong)
    shared = content_words(rest) & faults
    return bool(faults) and len(shared) >= min(SAID_WRONG_WORDS, len(faults))
