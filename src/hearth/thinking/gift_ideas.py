"""The day's gift ideas: examples of each kind and themes, thought up by the big
model once a real day, none like those of the last IDEAS_WITHIN days. Each set of
gifts made that day is dealt a few, so no two are quite alike; the examples are
never offered, and none of it is ever shown. With too few that hold up the day has
none, as when the model cannot be asked.
"""

import logging
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, Protocol

from hearth.thinking.answers import json_object, line_of, object_schema
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask_big_model
from hearth.thinking.finder import ARTICLES, MAX_CHARS, MAX_NAME_WORDS
from hearth.thinking.offering import KINDS_NAMED, gift_kinds
from hearth.thinking.prompts import bulleted, town_named
from hearth.thinking.providers.request import Provider
from hearth.town.gifts import (
    EXAMPLES_SHOWN,
    GIFT_KINDS,
    IDEA_THEMES,
    IDEAS_EACH_KIND,
    THEMES_SHOWN,
    GiftIdeas,
    GiftKind,
)
from hearth.town.happenings import too_close
from hearth.words import has_link

log = logging.getLogger(__name__)

MAX_TOKENS = 4096
# The call's purpose, in the log, and what it is too tired to do past its allowance.
DOING = "think up the day's gift ideas"
# The most words in a theme.
MAX_THEME_WORDS = 5

NAMES = {"type": "array", "items": {"type": "string"}}
IDEAS_SCHEMA = object_schema({**dict.fromkeys(GIFT_KINDS, NAMES), "themes": NAMES})


class IdeaMaker(Protocol):
    def ideas(self, day: date, lately: Sequence[GiftIdeas]) -> GiftIdeas | None:
        """The ideas for a real `day`, none like those `lately`; or None."""
        ...


class ModelIdeaMaker:
    """The big model thinks up the day's gift ideas."""

    def __init__(
        self,
        provider: Provider,
        species: str,
        budget: Budget,
        town: str | None = None,
    ) -> None:
        self.provider = provider
        self.species = species
        self.budget = budget
        self.town = town

    def ideas(self, day: date, lately: Sequence[GiftIdeas]) -> GiftIdeas | None:
        text = ask_big_model(
            self.provider,
            self.budget,
            ideas_system_prompt(self.species, self.town),
            ideas_prompt(lately),
            MAX_TOKENS,
            IDEAS_SCHEMA,
            DOING,
            DOING,
        )
        return parse_ideas(text, day, lately) if text is not None else None


def ideas_system_prompt(species: str, town: str | None = None) -> str:
    return (
        "You think up ideas for the gifts visitors may leave for a "
        f"{species} that lives on its own in "
        f"{town_named(town, 'quiet little town')}. Each day, each visitor has gifts "
        "of their own to choose from, made up by another model, and a gift chosen "
        "is left in the hollow of an old willow by the stream, for the "
        f"{species} to find. So that no two visitors' gifts are alike, that model "
        "is shown a few of the day's ideas, dealt out in turn: a few examples of each "
        "kind of gift, which show it what a kind can be (it never offers them), and "
        "a few themes to lean toward. The ideas are never shown to anyone else.\n\n"
        f"{gift_kinds(species)}\n\n"
        "Think up examples of each kind as varied as you can: in color, material, "
        "size, where they might come from and how they feel, ordinary or a little "
        'odd. Give each only its name: a few words beginning with "a", "an" or '
        '"some", in lowercase. For something to mend, name the thing alone, never '
        "what is wrong with it: that is thought up with each gift.\n\n"
        "A theme is a few lowercase words that could set which way a visitor's "
        "gifts lean: a place, a material, a color, a shape, a time of year, a craft "
        f"or trade, a feeling. At most {MAX_THEME_WORDS} words each, as varied as "
        "the examples.\n\n"
        "No two ideas may be alike, nor like any you are told were thought up "
        "lately. No links or web addresses. Never name the "
        f"{species} or call it the {species}."
    )


def ideas_prompt(lately: Sequence[GiftIdeas]) -> str:
    examples, themes = _thought_up(lately)
    kinds = ", ".join(KINDS_NAMED[kind] for kind in GIFT_KINDS)
    ask = (
        f"Think up today's ideas: {IDEAS_EACH_KIND} examples of each kind ({kinds}) "
        f"and {IDEA_THEMES} themes."
    )
    parts = [
        *bulleted("Examples thought up lately, not to be repeated:", examples),
        *bulleted("Themes thought up lately, not to be repeated:", themes),
        "",
        ask,
    ]
    return "\n".join(parts).strip()


def parse_ideas(text: str, day: date, lately: Sequence[GiftIdeas]) -> GiftIdeas | None:
    """The ideas for `day` that hold up, none like another or those `lately`; or None
    if too few of any kind, or of themes, are left. Any left out is logged."""
    data = json_object(text, "day's gift ideas")
    if data is None:
        return None
    # Each against its own kind, as a theme ("brass") may share an example's words.
    names_taken, themes_taken = _thought_up(lately)
    examples: dict[GiftKind, tuple[str, ...]] = {
        kind: _kept(data.get(kind), _example, IDEAS_EACH_KIND, names_taken)
        for kind in GIFT_KINDS
    }
    themes = _kept(data.get("themes"), _theme, IDEA_THEMES, themes_taken)
    few = [kind for kind in GIFT_KINDS if len(examples[kind]) < EXAMPLES_SHOWN]
    if few or len(themes) < THEMES_SHOWN:
        log.warning(
            "The day's gift ideas were too few to use (%s).",
            ", ".join(f"{len(examples[k])} {k}" for k in GIFT_KINDS)
            + f", {len(themes)} themes",
        )
        return None
    return GiftIdeas(day=day, examples=examples, themes=themes)


def _thought_up(lately: Sequence[GiftIdeas]) -> tuple[list[str], list[str]]:
    """The examples, of every kind, and the themes of the ideas `lately`."""
    examples = [
        name
        for ideas in lately
        for kind in GIFT_KINDS
        for name in ideas.examples.get(kind, ())
    ]
    return examples, [theme for ideas in lately for theme in ideas.themes]


def _kept(
    answered: Any, holds: Callable[[str], bool], most: int, taken: list[str]
) -> tuple[str, ...]:
    """The first `most` of `answered` that hold up, tidied, none like another or
    `taken`, which each one kept joins."""
    if not isinstance(answered, list):
        log.warning("The day's gift ideas had a list missing.")
        return ()
    kept: list[str] = []
    for entry in answered:
        if len(kept) == most:
            break
        if not isinstance(entry, str):
            continue
        idea = line_of(entry)
        if not holds(idea):
            log.warning("The gift idea did not hold up: %r", idea)
            continue
        if too_close(idea, taken):
            log.info("The gift idea was too like one there is: %r", idea)
            continue
        kept.append(idea)
        taken.append(idea)
    return tuple(kept)


def _example(name: str) -> bool:
    """Whether an example's name holds up: a few words with an article, no link."""
    return (
        name.lower().startswith(ARTICLES)
        and len(name.split()) <= MAX_NAME_WORDS
        and len(name) <= MAX_CHARS
        and not has_link(name)
    )


def _theme(theme: str) -> bool:
    """Whether a theme holds up: a few words, with no link."""
    return (
        0 < len(theme.split()) <= MAX_THEME_WORDS
        and len(theme) <= MAX_CHARS
        and not has_link(theme)
    )
