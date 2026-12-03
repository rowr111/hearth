"""What the resident comes across: made up by the model for the place, or picked from
the list (see town.finds).

Plain code decides when something is come across and which kind it is (see finds):
an object to pick up, or a sight to look at. The model is told where the resident is
(the place and what is in it, the time of day, the weather, what it was doing) and
which kind, and makes up one thing that could be there, though it may be a surprise:
an object small, ordinary and lying about, that it could carry, and nothing alive,
valuable, sharp or dangerous, no money or messages, nothing that belongs to anyone,
nothing magical; a sight only seen. Gentle, and right for anyone of any age. It gives
its name ("a blue feather") and how coming across it reads, after "found" or "saw"
("a blue feather caught in the reeds"). When plain code asks for a broken object (see
finds' broken_to_find), it says what is wrong with it too, something patient paws
could mend at a workbench ("two of its ribs are bent").

What it says is checked: a short name with "a", "an" or "some", one short line that
begins with it, not like anything in its collection, on the shelf of half-mended
things, found lately or listed, what is wrong with a broken one short too, and never
calling it by its kind. When the model cannot be asked (the day's allowance, a model
that cannot be reached, an answer that stopped early or does not hold up), something
listed is come across instead, as it always is with simple rules, and it is whole.
"""

import json
import logging
import random
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask_or_none
from hearth.thinking.prompts import town_named
from hearth.thinking.providers.request import Provider, Request
from hearth.town.finds import Find, Finds, Kind
from hearth.town.happenings import too_close
from hearth.words import join, one_line

log = logging.getLogger(__name__)

MAX_TOKENS = 1024
# A find's name is a few words, and how coming across it reads one short line.
MAX_NAME_WORDS = 8
MAX_WORDS = 16
MAX_CHARS = 120
# What is wrong with a broken one is a short clause.
MAX_WRONG_WORDS = 10
# What a name begins with, so "kept a blue feather" reads right.
ARTICLES = ("a ", "an ", "some ")

FIND_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "text": {"type": "string"},
    },
    "required": ["name", "text"],
    "additionalProperties": False,
}
# A broken one says what is wrong with it too.
BROKEN_FIND_SCHEMA: dict[str, Any] = {
    **FIND_SCHEMA,
    "properties": {**FIND_SCHEMA["properties"], "wrong": {"type": "string"}},
    "required": [*FIND_SCHEMA["required"], "wrong"],
}


@dataclass(frozen=True, slots=True)
class FindContext:
    """Where the resident is and when: the place's internal key (never shown) and
    how it is named and described, with what is in it; the moment, its part of the
    day and its time; the weather in words (empty when not known); what it was
    doing; which kind of thing to come across; the names it must not be like
    (see Finds.to_avoid); and whether it is broken (only ever an object: see finds'
    broken_to_find)."""

    place: str
    place_name: str
    description: str
    things: tuple[str, ...]
    at: datetime
    part: str
    time: str
    weather: str
    doing: str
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
        listed = self.finds.pick_listed(context.place, context.at, rng, context.kind)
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
        'bent", "it plays three notes and stops").\n\n'
        "A sight is only seen, never taken: a heron standing on one leg, frost on "
        "a spider's web, a rainbow over the stream. It may be passing or still.\n\n"
        "It belongs to the place: something that could be there, though it may be "
        "a surprise. Keep it gentle and right for anyone of any age. It must not be "
        "like any of the things you are told it already has or came across.\n\n"
        f'Give its name, a few words beginning with "a", "an" or "some" ("a blue '
        'feather"), and how coming across it reads: one lowercase line of at most '
        f"{MAX_WORDS} words that begins with its name and says where or how it was "
        '("a blue feather caught in the reeds"), with no full stop. The line is '
        'read in its log after "found", for something picked up, or "saw", for a '
        "sight, so it describes the thing and is not a sentence of its own: what "
        'moves is told with -ing words ("saw a heron standing on one leg", "saw '
        'sunlight sliding across the floor"), and anything else that happens in the '
        'past tense ("as the breeze stirred the window"); never "a heron stands on '
        f'one leg". Never name the {species} or call it the {species}.'
    )


def find_prompt(context: FindContext) -> str:
    parts = [f"Where it is: {context.place_name}. {context.description}"]
    if context.things:
        parts.append(f"Around it: {join(context.things)}.")
    parts.append(f"The time: {context.part}, {context.time}.")
    if context.weather:
        parts.append(f"The weather: {context.weather}")
    if context.doing:
        parts.append(f"It was {context.doing}.")
    if context.avoid:
        parts += ["", "What it already has or came across, not to be repeated:"]
        parts += [f"- {name}" for name in context.avoid]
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
    JSON asked for, a name that is not a few words with "a", "an" or "some", a
    line that is not one short line beginning with the name, what is wrong with a
    broken one missing or not one short clause, calling the resident by its kind,
    or too like what it must not be like."""
    try:
        data = json.loads(text)
        name = one_line(data["name"]).strip().rstrip(".").strip()
        line = one_line(data["text"]).strip().rstrip(".").strip()
        multiline = "\n" in str(data["text"]).strip()
        wrong = (
            one_line(data["wrong"]).strip().rstrip(".").strip()
            if context.broken
            else None
        )
    except (ValueError, KeyError, TypeError) as error:
        log.warning("The find made up could not be used: %s", error)
        return None
    lowered, said = name.lower(), line.lower()
    if not lowered.startswith(ARTICLES) or len(name.split()) > MAX_NAME_WORDS:
        log.warning("The find made up had no proper name: %r", name)
        return None
    if multiline or len(line.split()) > MAX_WORDS or len(line) > MAX_CHARS:
        log.warning("The find made up was not one short line: %r", line)
        return None
    if not said.startswith(lowered):
        log.warning("The find made up did not begin with its name: %r", line)
        return None
    if wrong is not None and (
        not wrong or len(wrong.split()) > MAX_WRONG_WORDS or len(wrong) > MAX_CHARS
    ):
        log.warning("What is wrong with the find made up was not short: %r", wrong)
        return None
    if species and any(
        f"the {species.lower()}" in words.lower() for words in (line, wrong or "")
    ):
        log.warning("The find made up called it the %s: %r", species, line)
        return None
    if too_close(name, context.avoid):
        log.info("The find made up was too like one it has: %r", name)
        return None
    return Find(
        name=name, place=context.place, kind=context.kind, text=line, wrong=wrong
    )
