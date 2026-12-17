"""The gifts offered each real day to each giver, made up by the small model in one
answer, leaning on a few of the day's ideas but never offering one. Any that does
not hold up, or all when the model cannot be asked, is picked from the list.
"""

import logging
import random
from collections.abc import Mapping, Sequence
from typing import Protocol

from hearth.resident.identity import Identity
from hearth.thinking.answers import json_object, list_of, object_schema
from hearth.thinking.brain import Brain, Question
from hearth.thinking.made_up import (
    BROKEN_THING,
    MAX_WORDS,
    MAX_WRONG_WORDS,
    MENDABLE,
    THING,
    made_up_thing,
)
from hearth.thinking.prompts import bulleted, town_named
from hearth.town.gifts import (
    EACH_KIND,
    EXAMPLES_SHOWN,
    GIFT_KINDS,
    THEMES_SHOWN,
    Gift,
    GiftIdeas,
    GiftKind,
    pick_listed,
)
from hearth.words import has_link

log = logging.getLogger(__name__)

MAX_TOKENS = 1024
# The call's purpose, in the log, and what it is too tired to do past its allowance.
DOING = "make up the day's gifts"
# How a gift is written, as the instructions show it: never offered, and none of the
# list's.
WRITTEN = (
    Gift("food", "a fig roll", "a fig roll in a paper twist"),
    Gift("mend", "a music tin", "a music tin painted with roses", "its crank sticks"),
)
# Each kind as the prompts name many of them.
KINDS_NAMED: Mapping[GiftKind, str] = {
    "food": "food",
    "trinket": "trinkets",
    "mend": "things to mend",
}
OFFERINGS_SCHEMA = object_schema(
    {"food": list_of(THING), "trinket": list_of(THING), "mend": list_of(BROKEN_THING)}
)


class Offerer(Protocol):
    def offer(
        self,
        avoid: Sequence[str],
        rng: random.Random,
        ideas: GiftIdeas | None = None,
    ) -> list[tuple[Gift, bool]]:
        """One giver's gifts for a real day, EACH_KIND of each kind in GIFT_KINDS
        order, each with whether it was made up; none like `avoid` (what they were
        offered lately) when that can be helped."""
        ...


class ScriptedOfferer:
    """With simple rules: all from the list, the day's ideas aside."""

    def __init__(self, gifts: Sequence[Gift]) -> None:
        self.gifts = tuple(gifts)

    def offer(
        self,
        avoid: Sequence[str],
        rng: random.Random,
        ideas: GiftIdeas | None = None,
    ) -> list[tuple[Gift, bool]]:
        return self.fill([], avoid, rng)

    def fill(
        self, made: Sequence[Gift], avoid: Sequence[str], rng: random.Random
    ) -> list[tuple[Gift, bool]]:
        """The gifts `made` up, topped up from the list to EACH_KIND of each
        kind."""
        offered: list[tuple[Gift, bool]] = []
        taken = [*avoid, *(gift.name for gift in made)]
        # The day's names so far, which no other of its gifts may have.
        days = {gift.name for gift in made}
        for kind in GIFT_KINDS:
            own = [gift for gift in made if gift.kind == kind][:EACH_KIND]
            needed = EACH_KIND - len(own)
            listed = pick_listed(self.gifts, kind, needed, taken, rng, days)
            taken += [gift.name for gift in listed]
            days |= {gift.name for gift in listed}
            offered += [(gift, True) for gift in own]
            offered += [(gift, False) for gift in listed]
        return offered


class ModelOfferer:
    """The small model makes up the day's gifts, shown a few of the day's ideas; any
    it cannot, or that do not hold up, are listed ones instead."""

    def __init__(self, brain: Brain, identity: Identity, gifts: Sequence[Gift]) -> None:
        self.brain = brain
        self.identity = identity
        self.scripted = ScriptedOfferer(gifts)

    def offer(
        self,
        avoid: Sequence[str],
        rng: random.Random,
        ideas: GiftIdeas | None = None,
    ) -> list[tuple[Gift, bool]]:
        examples, themes = drawn(ideas, self.scripted.gifts, rng)
        text = self.brain.ask_small_model(
            Question(
                system=offerer_system_prompt(self.identity),
                prompt=offer_prompt(avoid, examples, themes),
                max_tokens=MAX_TOKENS,
                schema=OFFERINGS_SCHEMA,
                doing=DOING,
                to=DOING,
            )
        )
        # Nothing like what they were offered lately, nor like an example shown.
        never = [*avoid, *(name for names in examples.values() for name in names)]
        never += [gift.name for gift in WRITTEN]
        species = self.identity.species
        made = parse_offerings(text, never, species) if text is not None else []
        return self.scripted.fill(made, never, rng)


def drawn(
    ideas: GiftIdeas | None, listed: Sequence[Gift], rng: random.Random
) -> tuple[dict[GiftKind, list[str]], list[str]]:
    """A few examples of each kind and themes from the `ideas` dealt to this set,
    in a random order; with none, examples from the `listed` gifts and no themes."""
    if ideas is None:
        names = {
            kind: [g.name for g in listed if g.kind == kind] for kind in GIFT_KINDS
        }
        themes: Sequence[str] = ()
    else:
        names = {kind: list(ideas.examples.get(kind, ())) for kind in GIFT_KINDS}
        themes = ideas.themes
    examples = {
        kind: rng.sample(names[kind], min(EXAMPLES_SHOWN, len(names[kind])))
        for kind in GIFT_KINDS
    }
    return examples, rng.sample(list(themes), min(THEMES_SHOWN, len(themes)))


def gift_kinds(species: str) -> str:
    """What each kind of gift is and no gift may be, for the gifts' and the ideas'
    instructions."""
    return (
        f"Food is something small to eat that a {species} would enjoy, and wash in "
        "the stream before eating. Nothing that would harm an animal, such as "
        "chocolate, and nothing with alcohol in it.\n\n"
        "A trinket is something small and ordinary to keep on a shelf, small "
        f"enough for a {species} to carry in its paws. Nothing alive, valuable, "
        "sharp or dangerous; no money, letters or messages; nothing magical.\n\n"
        f"Something to mend is a trinket like that with {MENDABLE}\n\n"
        "Gifts may be warm, kind or simply plain; funny or a bit odd is fine, but "
        "never mean. Keep them gentle and right for anyone of any age."
    )


def offerer_system_prompt(identity: Identity) -> str:
    species, town = identity.species, identity.town
    food, mend = WRITTEN
    return (
        f"You make up the gifts visitors may leave for a {species} that lives on its "
        f"own in {town_named(town, 'quiet little town')}. Each day each visitor has "
        f"{EACH_KIND} of each kind of their own to choose from, and a gift chosen is "
        "left in the hollow of an old willow by the stream, for the "
        f"{species} to find.\n\n"
        f"{gift_kinds(species)}\n\n"
        "You are shown a few examples of each kind. They only show what a kind can "
        "be: never offer one of them, nor anything much like one. When you are "
        "given themes, let the gifts lean toward them, each toward one or another "
        "as it fits; not every gift needs one. A theme is only a direction: each "
        "gift is still a real, ordinary thing, and needs none of a theme's words. "
        "No two gifts may be alike, nor like any you are told this visitor was "
        "offered lately.\n\n"
        "Say what is wrong with something to mend in a short lowercase clause of "
        f"at most {MAX_WRONG_WORDS} words that reads on its own, with no full stop "
        '("two of its ribs are bent", "its key will not turn"); its name and the '
        "rest of its line never say what is wrong with it.\n\n"
        'Give each its name, a few words beginning with "a", "an" or "some" '
        f'("{food.name}"), and the rest of its line: the short, plain lowercase '
        "words that follow its name to say how it looks "
        f'("{rest_of(food)}"), with no full stop, never the name again. Together '
        f'they make one line of at most {MAX_WORDS} words ("{food.text}"), read '
        'in its log after "found", so it describes the thing and is not a '
        "sentence of its own, and it never says where the thing is, as that is "
        "always the hollow. Something to mend is written the same way, with what "
        f'is wrong with it said apart: "{mend.name}", "{rest_of(mend)}", '
        f'"{mend.wrong}". {food.name.capitalize()} and {mend.name} only show how a '
        "gift is written, and are never offered. No links or web addresses. Never "
        f"name the {species} or call it the {species}."
    )


def rest_of(gift: Gift) -> str:
    """The rest of a gift's line, after its name."""
    return gift.text.removeprefix(gift.name).strip()


def offer_prompt(
    avoid: Sequence[str],
    examples: Mapping[GiftKind, Sequence[str]] | None = None,
    themes: Sequence[str] = (),
) -> str:
    """The ask for one giver's gifts: what they were offered lately (`avoid`), the
    `examples` shown and the `themes` to lean toward."""
    shown = examples or {}
    ask = (
        f"Make up today's gifts: {EACH_KIND} of each kind, food, trinkets and "
        "things to mend."
    )
    parts = [*bulleted("Offered lately, not to be repeated:", avoid)]
    for kind in GIFT_KINDS:
        heading = f"Examples of {KINDS_NAMED[kind]}, never to be offered:"
        parts += bulleted(heading, shown.get(kind, ()))
    parts += [*bulleted("Themes to lean toward:", themes), "", ask]
    return "\n".join(parts).strip()


def parse_offerings(text: str, avoid: Sequence[str], species: str = "") -> list[Gift]:
    """The gifts made up that hold up, at most EACH_KIND of each kind in GIFT_KINDS
    order, with no link and none like `avoid` or another of the day's. Any left out
    is logged."""
    data = json_object(text, "day's gifts")
    if data is None:
        return []
    gifts: list[Gift] = []
    taken = list(avoid)
    for kind in GIFT_KINDS:
        answered = data.get(kind)
        if not isinstance(answered, list):
            log.warning("The day's gifts had no list of %s.", kind)
            continue
        good = 0
        for entry in answered:
            if good == EACH_KIND:
                break
            thing = made_up_thing(entry, kind == "mend", taken, species, "gift made up")
            if thing is None:
                continue
            if any(has_link(words) for words in thing if words):
                log.warning("The gift made up held a link: %r", thing.line)
                continue
            gifts.append(
                Gift(kind=kind, name=thing.name, text=thing.line, wrong=thing.wrong)
            )
            taken.append(thing.name)
            good += 1
    return gifts
