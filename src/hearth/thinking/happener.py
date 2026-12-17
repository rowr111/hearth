"""Small happenings: the model makes up a passing moment and the needs it touches,
which way and how much (the town sets the numbers); or else a listed one happens.
"""

import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from hearth.remembering.fixation import too_close
from hearth.resident.identity import Identity
from hearth.thinking.answers import json_object, line_of, list_of, object_schema
from hearth.thinking.brain import Brain
from hearth.thinking.made_up import MAX_WORDS, calls_it, one_short_line
from hearth.thinking.prompts import Surroundings, bulleted, town_named
from hearth.thinking.providers.request import Request
from hearth.town.happenings import MAX_NEEDS, SIZES, Happening, made_up, pick_listed
from hearth.town.moves import NEEDS
from hearth.words import join

log = logging.getLogger(__name__)

MAX_TOKENS = 1024

HAPPENING_SCHEMA = object_schema(
    {
        "text": {"type": "string"},
        "needs": list_of(
            {
                "need": {"type": "string", "enum": list(NEEDS)},
                "stronger": {"type": "boolean"},
            }
        ),
        "size": {"type": "string", "enum": list(SIZES)},
        "memorable": {"type": "boolean"},
    }
)


@dataclass(frozen=True, slots=True)
class HappeningContext:
    """Where it is, whether asleep, and the recent happenings none may be like."""

    around: Surroundings
    asleep: bool
    recent: tuple[str, ...]


class Happener(Protocol):
    def happen(self, context: HappeningContext, rng: random.Random) -> Happening | None:
        """What happens now, or None if nothing can."""
        ...


class ScriptedHappener:
    """With simple rules: a listed happening that fits here and now, by weight."""

    def __init__(self, listed: Sequence[Happening]) -> None:
        self.listed = tuple(listed)

    def happen(self, context: HappeningContext, rng: random.Random) -> Happening | None:
        return pick_listed(
            self.listed,
            context.around.place,
            context.around.part,
            context.asleep,
            context.recent,
            rng,
        )


class ModelHappener:
    """The small model makes up what happens, or else a listed one happens."""

    def __init__(
        self, brain: Brain, identity: Identity, listed: Sequence[Happening]
    ) -> None:
        self.brain = brain
        self.identity = identity
        self.scripted = ScriptedHappener(listed)

    def happen(self, context: HappeningContext, rng: random.Random) -> Happening | None:
        model = self.brain.provider.routine_model
        if self.brain.budget.allows(model):
            made = self._make_up(context, model)
            if made is not None:
                return made
        return self.scripted.happen(context, rng)

    def _make_up(self, context: HappeningContext, model: str) -> Happening | None:
        request = Request(
            model=model,
            system=happener_system_prompt(self.identity),
            prompt=happening_prompt(context),
            max_tokens=MAX_TOKENS,
            effort="low",
            schema=HAPPENING_SCHEMA,
            repeated=True,
        )
        text = self.brain.ask_or_none(request, "make something happen")
        if text is None:
            return None
        return parse_happening(text, context.recent, self.identity.species)


def happener_system_prompt(identity: Identity) -> str:
    species, town = identity.species, identity.town
    return (
        "You make up the small things that happen in "
        f"{town_named(town, 'quiet little town')}, where a "
        f"{species} lives on its own. Each time you are asked, make up one: a "
        "passing moment it cannot control, such as an owl hooting in the night, a "
        "jar of screws tipping over, or a sudden smell of rain.\n\n"
        f"It may fit where the {species} is, the time of day, the weather or what "
        "it is doing, or have nothing to do with any of them: anything that could "
        "pass through a small, gentle town.\n\n"
        "Keep it passing: it is over as soon as it has happened. Nothing that stays "
        "or comes back, nothing left behind or given, no one who speaks to it or "
        "stays, no letters or messages, nothing that needs an answer or could be "
        "gone looking for afterward. Keep it gentle and right for anyone of any "
        "age: no harm beyond a bumped paw, nothing frightening.\n\n"
        "Write it as a line in a log of what it noticed: lowercase, in the past "
        f"tense, at most {MAX_WORDS} words, with no full stop. Never name it or call "
        f"it the {species}: when it happens to it, leave it out as the subject "
        '("slipped on a stepping stone and got a wet paw"), and say "its" for what '
        'is its own ("a drip fell from the eaves onto its ear"). While it '
        "sleeps, it is something heard, felt or dreamt, or something that wakes it. "
        "It must not be like any of the recent happenings you are given.\n\n"
        f"Then say which of its needs it touches, one or {MAX_NEEDS} "
        f"({join(NEEDS)}), and for each whether it makes it stronger (a clatter "
        "makes it want quiet more) or eases it (a robin's song eases its want for "
        "quiet and company); whether that is small or noticeable; and whether it is "
        "worth remembering, which few things are.\n\n"
        "Some lines as they should read: "
        '"a robin sang on the mossy wall", '
        '"a jar of screws tipped over and scattered across the floor", '
        '"woke from a strange dream and lay awake for a while", '
        '"slipped on a stepping stone and got a wet paw".'
    )


def happening_prompt(context: HappeningContext) -> str:
    parts = context.around.lines()
    if context.asleep:
        parts.append("It is asleep.")
    elif context.around.doing:
        parts.append(f"It is {context.around.doing}.")
    else:
        parts.append("It is not doing anything in particular.")
    parts += bulleted(
        "What happened lately, not to be repeated or echoed:", context.recent
    )
    parts += ["", "Make up one small happening."]
    return "\n".join(parts)


def parse_happening(
    text: str, recent: Sequence[str], species: str = ""
) -> Happening | None:
    """The happening the model made up, or None, logged, if it does not hold up."""
    data = json_object(text, "happening made up")
    if data is None:
        return None
    try:
        words = line_of(data["text"])
        needs = {}
        for item in data["needs"]:
            if item["need"] in needs or item["need"] not in NEEDS:
                raise ValueError(f"needs {data['needs']!r}")
            needs[item["need"]] = bool(item["stronger"])
        happening = made_up(words, needs, data["size"], bool(data["memorable"]))
    except (ValueError, KeyError, TypeError) as error:
        log.warning("The happening made up could not be used: %s", error)
        return None
    if not one_short_line(words, data["text"]):
        log.warning("The happening made up was not one short line: %r", words)
        return None
    if calls_it(species, words):
        log.warning("The happening made up called it the %s: %r", species, words)
        return None
    if too_close(words, recent):
        log.info("The happening made up was too like a recent one: %r", words)
        return None
    return happening
