"""What happens: the small happenings, made up by the model for the moment, or
picked from the list (see town.happenings).

The model is told where the resident is and how things stand (the place and what is
in it, the time of day, the weather, whether it is asleep and what it is doing), as
background it may use or leave aside, and the happenings of the last few days, which
none may be like. It makes up one passing moment: over as soon as it has happened,
with nothing that stays, nothing left behind, no one who speaks or stays, nothing to
answer or go looking for afterward, since the town could not follow any of it up;
gentle, and right for anyone of any age. It says which of the resident's needs it
touches and which way, how much (from a short list), and whether it is worth
remembering, and the town turns that into how far the needs move (see made_up), so
the model never sets the numbers.

What it says is checked: one short line, one or two real needs, not like a recent
happening. When the model cannot be asked (the day's allowance, a model that cannot
be reached, an answer that stopped early or does not hold up), a listed happening
happens instead, as it always does with simple rules.
"""

import json
import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask
from hearth.thinking.prompts import town_named
from hearth.thinking.providers.request import Provider, Request, Unreachable
from hearth.town.happenings import (
    MAX_NEEDS,
    SIZES,
    Happening,
    made_up,
    pick_listed,
    too_close,
)
from hearth.town.moves import NEEDS
from hearth.words import join, one_line

log = logging.getLogger(__name__)

MAX_TOKENS = 1024
# A happening is one line of at most this many words and characters.
MAX_WORDS = 16
MAX_CHARS = 120

HAPPENING_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "text": {"type": "string"},
        "needs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "need": {"type": "string", "enum": list(NEEDS)},
                    "stronger": {"type": "boolean"},
                },
                "required": ["need", "stronger"],
                "additionalProperties": False,
            },
        },
        "size": {"type": "string", "enum": list(SIZES)},
        "memorable": {"type": "boolean"},
    },
    "required": ["text", "needs", "size", "memorable"],
    "additionalProperties": False,
}


@dataclass(frozen=True, slots=True)
class HappeningContext:
    """Where the resident is and how things stand: the place's internal key (for
    the list, never shown) and how it is named and described, with what is in it;
    the part of the day and the time; the weather in words (empty when it is not
    known); whether it is asleep; what it is doing (empty for nothing in
    particular); and the happenings of the last few days, which none may be like."""

    place: str
    place_name: str
    description: str
    things: tuple[str, ...]
    part: str
    time: str
    weather: str
    asleep: bool
    doing: str
    recent: tuple[str, ...]


class Happener(Protocol):
    def happen(self, context: HappeningContext, rng: random.Random) -> Happening | None:
        """What happens now, or None if nothing can."""
        ...


class ScriptedHappener:
    """With simple rules: one of the listed happenings that could happen here and
    now, by weight."""

    def __init__(self, listed: Sequence[Happening]) -> None:
        self.listed = tuple(listed)

    def happen(self, context: HappeningContext, rng: random.Random) -> Happening | None:
        return pick_listed(
            self.listed,
            context.place,
            context.part,
            context.asleep,
            context.recent,
            rng,
        )


class ModelHappener:
    """The model makes up what happens, with the small model; when it cannot be
    asked, or its answer does not hold up, a listed happening happens instead."""

    def __init__(
        self,
        provider: Provider,
        species: str,
        budget: Budget,
        listed: Sequence[Happening],
        town: str | None = None,
    ) -> None:
        self.provider = provider
        self.species = species
        self.budget = budget
        self.scripted = ScriptedHappener(listed)
        self.town = town

    def happen(self, context: HappeningContext, rng: random.Random) -> Happening | None:
        model = self.provider.routine_model
        if self.budget.allows(model):
            made = self._make_up(context, model)
            if made is not None:
                return made
        return self.scripted.happen(context, rng)

    def _make_up(self, context: HappeningContext, model: str) -> Happening | None:
        request = Request(
            model=model,
            system=happener_system_prompt(self.species, self.town),
            prompt=happening_prompt(context),
            max_tokens=MAX_TOKENS,
            effort="low",
            schema=HAPPENING_SCHEMA,
            repeated=True,
        )
        try:
            text = ask(self.provider, self.budget, request, "make something happen")
        except Unreachable:
            return None
        if text is None:
            return None
        return parse_happening(text, context.recent, self.species)


def happener_system_prompt(species: str, town: str | None = None) -> str:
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
    parts = [f"Where it is: {context.place_name}. {context.description}"]
    if context.things:
        parts.append(f"Around it: {join(context.things)}.")
    parts.append(f"The time: {context.part}, {context.time}.")
    if context.weather:
        parts.append(f"The weather: {context.weather}")
    if context.asleep:
        parts.append("It is asleep.")
    elif context.doing:
        parts.append(f"It is {context.doing}.")
    else:
        parts.append("It is not doing anything in particular.")
    if context.recent:
        parts += ["", "What happened lately, not to be repeated or echoed:"]
        parts += [f"- {text}" for text in context.recent]
    parts += ["", "Make up one small happening."]
    return "\n".join(parts)


def parse_happening(
    text: str, recent: Sequence[str], species: str = ""
) -> Happening | None:
    """The happening the model made up, or None, logged, if it does not hold up:
    not the JSON asked for, more than one short line, needs that are not one or
    two of the real ones, each named once, the resident called by its kind ("the
    raccoon", since it reads as a line of its own), or too like a recent
    happening."""
    try:
        data = json.loads(text)
        words = one_line(data["text"]).strip().rstrip(".").strip()
        needs = {}
        for item in data["needs"]:
            if item["need"] in needs or item["need"] not in NEEDS:
                raise ValueError(f"needs {data['needs']!r}")
            needs[item["need"]] = bool(item["stronger"])
        happening = made_up(words, needs, data["size"], bool(data["memorable"]))
    except (ValueError, KeyError, TypeError) as error:
        log.warning("The happening made up could not be used: %s", error)
        return None
    if not words or len(words.split()) > MAX_WORDS or len(words) > MAX_CHARS:
        log.warning("The happening made up was not one short line: %r", words)
        return None
    if "\n" in data["text"].strip():
        log.warning("The happening made up was more than one line: %r", words)
        return None
    if species and f"the {species.lower()}" in words.lower():
        log.warning("The happening made up called it the %s: %r", species, words)
        return None
    if too_close(words, recent):
        log.info("The happening made up was too like a recent one: %r", words)
        return None
    return happening
