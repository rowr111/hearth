"""The gifts offered each real day: made up by the small model, or picked from the
list (see town.gifts).

Once a real day for each giver (the owner, and each friend who visits; see
loop.gifts), the model is told what they were offered lately, which none may be
like, and makes up EACH_KIND gifts of each kind for them in one answer: food the
resident would wash in the stream and eat, a small trinket it could keep, and
something with a small fault it could mend at a workbench. Warm, kind or
plain, funny or a bit odd, never mean, and right for anyone of any age. Each has a
name ("a honey cake") and how coming across it reads, after "found" ("a honey cake
wrapped in a fig leaf"); something to mend says what is wrong with it too ("its key
will not turn").

What it says is checked as a find made up is (see finder's made_up_thing), with no
link in it, and none like another of the day's. Any that does not hold up, or all of
them when the model cannot be asked (the day's allowance, a model that cannot be
reached, an answer that stopped early), is picked from the list instead, as it
always is with simple rules, so there are always EACH_KIND of each kind.
"""

import logging
import random
from collections.abc import Sequence
from typing import Protocol

from hearth.thinking.answers import json_object, list_of, object_schema
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask_small_model
from hearth.thinking.finder import MAX_WORDS, MAX_WRONG_WORDS, made_up_thing
from hearth.thinking.prompts import bulleted, town_named
from hearth.thinking.providers.request import Provider
from hearth.town.gifts import EACH_KIND, GIFT_KINDS, Gift, pick_listed
from hearth.words import has_link

log = logging.getLogger(__name__)

MAX_TOKENS = 1024
# What the call is for, in the log, and what the resident is too tired to do when
# the day's allowance does not allow it.
DOING = "make up the day's gifts"

GIFT = {"name": {"type": "string"}, "text": {"type": "string"}}
OFFERINGS_SCHEMA = object_schema(
    {
        "food": list_of(GIFT),
        "trinket": list_of(GIFT),
        "mend": list_of({**GIFT, "wrong": {"type": "string"}}),
    }
)


class Offerer(Protocol):
    def offer(
        self, avoid: Sequence[str], rng: random.Random
    ) -> list[tuple[Gift, bool]]:
        """The gifts to offer one giver on a real day, EACH_KIND of each kind in
        GIFT_KINDS order, none like the names to `avoid` (what they were offered
        lately) when that can be helped, each with whether it was made up."""
        ...


class ScriptedOfferer:
    """With simple rules: EACH_KIND of each kind from the list."""

    def __init__(self, gifts: Sequence[Gift]) -> None:
        self.gifts = tuple(gifts)

    def offer(
        self, avoid: Sequence[str], rng: random.Random
    ) -> list[tuple[Gift, bool]]:
        return self.fill([], avoid, rng)

    def fill(
        self, made: Sequence[Gift], avoid: Sequence[str], rng: random.Random
    ) -> list[tuple[Gift, bool]]:
        """The gifts the model `made` up, with as many from the list as each kind
        needs to have EACH_KIND, in GIFT_KINDS order, each with whether it was made
        up."""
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
    """The small model makes up the day's gifts; any it cannot, or that do not hold
    up, are listed ones instead."""

    def __init__(
        self,
        provider: Provider,
        species: str,
        budget: Budget,
        gifts: Sequence[Gift],
        town: str | None = None,
    ) -> None:
        self.provider = provider
        self.species = species
        self.budget = budget
        self.scripted = ScriptedOfferer(gifts)
        self.town = town

    def offer(
        self, avoid: Sequence[str], rng: random.Random
    ) -> list[tuple[Gift, bool]]:
        text = ask_small_model(
            self.provider,
            self.budget,
            offerer_system_prompt(self.species, self.town),
            offer_prompt(avoid),
            MAX_TOKENS,
            OFFERINGS_SCHEMA,
            DOING,
            DOING,
        )
        made = parse_offerings(text, avoid, self.species) if text is not None else []
        return self.scripted.fill(made, avoid, rng)


def offerer_system_prompt(species: str, town: str | None = None) -> str:
    return (
        f"You make up the gifts visitors may leave for a {species} that lives on its "
        f"own in {town_named(town, 'quiet little town')}. Each day each visitor has "
        f"{EACH_KIND} of each kind of their own to choose from, and a gift chosen is "
        "left in the hollow of an old willow by the stream, for the "
        f"{species} to find.\n\n"
        f"Food is something small to eat that a {species} would enjoy, and wash in "
        "the stream before eating: a honey cake, a handful of blackberries, a boiled "
        "egg. Nothing that would harm an animal, such as chocolate, and nothing "
        "with alcohol in it.\n\n"
        "A trinket is something small and ordinary to keep on a shelf: a glass "
        f"marble, a brass bell, a paper crane. It is small enough for a {species} to "
        "carry in its paws. Nothing alive, valuable, sharp or dangerous; no money, "
        "letters or messages; nothing magical.\n\n"
        "Something to mend is a trinket like that with a small, everyday fault that "
        "patient paws and simple tools could mend at a workbench: a hinge come "
        "loose, a button missing, a cog that slips. Never anything sharp, jagged or "
        "dangerous, such as broken glass. Say what is wrong with it in a short "
        f"lowercase clause of at most {MAX_WRONG_WORDS} words that reads on its "
        'own, with no full stop ("two of its ribs are bent", "its key will not '
        'turn").\n\n'
        "Gifts may be warm, kind or simply plain; funny or a bit odd is fine, but "
        "never mean. Keep them gentle and right for anyone of any age. No two may "
        "be alike, nor like any you are told this visitor was offered lately.\n\n"
        'Give each its name, a few words beginning with "a", "an" or "some" ("a '
        'honey cake"), and how it looks: one lowercase line of at most '
        f'{MAX_WORDS} words that begins with its name ("a honey cake wrapped in a '
        'fig leaf"), with no full stop. The line is read in its log after "found", '
        "so it describes the thing and is not a sentence of its own, and it never "
        "says where the thing is, as that is always the hollow. No links or web "
        f"addresses. Never name the {species} or call it the {species}."
    )


def offer_prompt(avoid: Sequence[str]) -> str:
    ask = (
        f"Make up today's gifts: {EACH_KIND} of each kind, food, trinkets and "
        "things to mend."
    )
    parts = [*bulleted("Offered lately, not to be repeated:", avoid), "", ask]
    return "\n".join(parts).strip()


def parse_offerings(text: str, avoid: Sequence[str], species: str = "") -> list[Gift]:
    """The gifts the model made up that hold up, at most EACH_KIND of each kind, in
    GIFT_KINDS order: each checked as a find made up is (see finder's
    made_up_thing), with no link in it, and none like what it must not be like
    (`avoid`) or another of the day's. Any that does not hold up is left out,
    logged."""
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
            name, line, wrong = thing
            if any(has_link(words) for words in (name, line, wrong or "")):
                log.warning("The gift made up held a link: %r", line)
                continue
            gifts.append(Gift(kind=kind, name=name, text=line, wrong=wrong))
            taken.append(name)
            good += 1
    return gifts
