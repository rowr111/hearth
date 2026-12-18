"""What the resident comes across: plain code decides when and what kind; the model
makes up what it is, or else a listed one is found.
"""

import random
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from hearth.resident.identity import Identity
from hearth.thinking.answers import json_object, object_schema
from hearth.thinking.brain import Brain
from hearth.thinking.prompts import Surroundings, bulleted, town_named
from hearth.thinking.providers.request import Request
from hearth.thinking.town.made_up import (
    BROKEN_THING,
    MAX_NAME_WORDS,
    MAX_WORDS,
    MAX_WRONG_WORDS,
    MENDABLE,
    THING,
    made_up_thing,
)
from hearth.town.finds import Find, FindKind, Finds

MAX_TOKENS = 1024
# The rest of its line is short enough that the whole line is, whatever its name.
MAX_REST_WORDS = MAX_WORDS - MAX_NAME_WORDS

FIND_SCHEMA = object_schema(THING)
BROKEN_FIND_SCHEMA = object_schema(BROKEN_THING)


@dataclass(frozen=True, slots=True)
class FindContext:
    """What to come across, and where; `broken` only ever for an object."""

    around: Surroundings
    at: datetime
    kind: FindKind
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

    def __init__(self, brain: Brain, identity: Identity, finds: Finds) -> None:
        self.brain = brain
        self.identity = identity
        self.scripted = ScriptedFinder(finds)

    def find(
        self, context: FindContext, rng: random.Random
    ) -> tuple[Find, bool] | None:
        model = self.brain.provider.routine_model
        if self.brain.budget.allows(model):
            made = self._make_up(context, model)
            if made is not None:
                return made, True
        return self.scripted.find(context, rng)

    def _make_up(self, context: FindContext, model: str) -> Find | None:
        request = Request(
            model=model,
            system=finder_system_prompt(self.identity),
            prompt=find_prompt(context),
            max_tokens=MAX_TOKENS,
            effort="low",
            schema=BROKEN_FIND_SCHEMA if context.broken else FIND_SCHEMA,
            repeated=True,
        )
        text = self.brain.ask_or_none(request, "come across something")
        if text is None:
            return None
        return parse_find(text, context, self.identity.species)


def finder_system_prompt(identity: Identity) -> str:
    species, town = identity.species, identity.town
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
        f"{MENDABLE} Say what is wrong with it in a short lowercase clause of at "
        f"most {MAX_WRONG_WORDS} words that reads on its own, with no full stop "
        '("two of its ribs are bent", "it plays three notes and stops"). Its name '
        'only says what it is, and the rest of its line only where it lies ("in '
        'the reeds"): every fault is told in what is wrong, never in its line.\n\n'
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
    return Find(
        name=thing.name,
        place=context.around.place,
        kind=context.kind,
        text=thing.line,
        wrong=thing.wrong,
    )
