"""What the resident thinks with: simple rules, for free, or the chosen provider's
models."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from hearth.config import choose_search
from hearth.languages import ENGLISH
from hearth.records import Records
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.memory import Memory
from hearth.resident.identity import Identity
from hearth.searching.opening import PageOpener
from hearth.searching.searxng import SearXNG
from hearth.site.townwords import load_town_words
from hearth.thinking.budget import Budget
from hearth.thinking.composing import Composer, ModelComposer, ScriptedComposer
from hearth.thinking.finder import Finder, ModelFinder
from hearth.thinking.gift_ideas import IdeaMaker, ModelIdeaMaker
from hearth.thinking.happener import Happener, ModelHappener, ScriptedHappener
from hearth.thinking.looking import (
    Looker,
    ModelLooker,
    ScriptedLooker,
    SearchingLooker,
)
from hearth.thinking.mending import Mender, ModelMender, ScriptedMender
from hearth.thinking.mind import Mind, ModelMind, ScriptedMind
from hearth.thinking.models import ProviderSettings
from hearth.thinking.offering import ModelOfferer, Offerer, ScriptedOfferer
from hearth.thinking.painting import ModelPainter, Painter, ScriptedPainter
from hearth.thinking.providers.connect import connect
from hearth.thinking.reading import ModelReader, Reader, ScriptedReader
from hearth.thinking.reflection import ModelReflector, Reflector, ScriptedReflector
from hearth.thinking.revisiting import ModelRevisiter, Revisiter, ScriptedRevisiter
from hearth.thinking.screening import (
    ModelScreener,
    PictureScreener,
    Screener,
    ScriptedPictureScreener,
)
from hearth.thinking.tidying import ModelTidier, ScriptedTidier, Tidier
from hearth.thinking.translator import ModelTranslator, Translator
from hearth.thinking.writer import ModelWriter, ScriptedWriter, Writer
from hearth.town.finds import Find
from hearth.town.gifts import Gift
from hearth.town.happenings import Happening
from hearth.town.world import Town

# Seconds a model call may take, by its use; one that runs out is not tried again.
API_TIMEOUT = 60.0
WRITING_TIMEOUT = 180.0
PAINTING_TIMEOUT = 300.0
COMPOSING_TIMEOUT = 240.0

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class Thinkers:
    """Its mind, and a thinker for each part of the loop, if it has one."""

    mind: Mind
    writer: Writer | None = None
    reflector: Reflector | None = None
    # None: the old terminal is not offered.
    looker: Looker | None = None
    reader: Reader | None = None
    tidier: Tidier | None = None
    painter: Painter | None = None
    picture_screener: PictureScreener | None = None
    composer: Composer | None = None
    mender: Mender | None = None
    revisiter: Revisiter | None = None
    happener: Happener | None = None
    finder: Finder | None = None
    offerer: Offerer | None = None
    # None: gifts are made without the day's ideas.
    idea_maker: IdeaMaker | None = None
    # None: the pages are not translated.
    translator: Translator | None = None
    # None: friends' notes wait unchecked.
    screener: Screener | None = None

    @classmethod
    def scripted(cls, happenings: Sequence[Happening], gifts: Sequence[Gift]) -> Self:
        """Simple rules, for free; the loop's own finder picks from the listed
        finds."""
        return cls(
            mind=ScriptedMind(),
            writer=ScriptedWriter(),
            reflector=ScriptedReflector(),
            looker=ScriptedLooker(),
            reader=ScriptedReader(),
            tidier=ScriptedTidier(),
            # Its plain paintings are its own, so they pass their check.
            painter=ScriptedPainter(),
            picture_screener=ScriptedPictureScreener(),
            composer=ScriptedComposer(),
            mender=ScriptedMender(),
            revisiter=ScriptedRevisiter(),
            # Happenings and visitors' gifts come from the lists.
            happener=ScriptedHappener(happenings),
            offerer=ScriptedOfferer(gifts),
        )

    @classmethod
    def from_models(
        cls,
        chosen: ProviderSettings,
        budget: Budget,
        resident: Identity,
        town: Town,
        happenings: Sequence[Happening],
        finds: Sequence[Find],
        gifts: Sequence[Gift],
        records: Records,
        memory: Memory,
        search: str | None,
        searxng_address: str | None,
    ) -> Self:
        """The chosen provider's models, within `budget`. `finds` go into the
        translator's glossary; `gifts` stand in when the model cannot make up the
        day's."""
        character = records.character
        quick = connect(chosen, API_TIMEOUT)
        writing = connect(chosen, WRITING_TIMEOUT)
        # A look-up waits as long as writing does.
        way = choose_search(search, chosen.name, writing.can_look_up, searxng_address)
        looker: Looker | None
        if way == "claude":
            looker = ModelLooker(writing, resident, budget, character=character)
            log.info("Look-ups: with Claude's own web search.")
        elif way == "searxng" and searxng_address is not None:
            looker = SearchingLooker(
                writing,
                resident,
                budget,
                SearXNG(searxng_address),
                PageOpener(),
                character=character,
            )
            log.info("Look-ups: through SearXNG at %s.", searxng_address)
        else:
            looker = None
            log.info(
                "Look-ups: off (the %s provider cannot search, and "
                "HEARTH_SEARXNG_ADDRESS is not set).",
                chosen.name,
            )
        knowledge = Knowledge(
            town, records, resident.keeper, names=resident.names_taken()
        )
        # Notes and paintings are checked on the quick connection.
        screener = ModelScreener(quick, resident, budget)
        return cls(
            mind=ModelMind(
                quick, resident, memory, budget, records, knowledge=knowledge
            ),
            writer=ModelWriter(writing, resident, budget, character=character),
            reflector=ModelReflector(writing, resident, budget),
            looker=looker,
            # These ask the small model, but wait as long as writing does.
            reader=ModelReader(writing, resident, budget, character=character),
            tidier=ModelTidier(writing, resident, budget, character=character),
            revisiter=ModelRevisiter(writing, resident, budget, character=character),
            painter=ModelPainter(
                connect(chosen, PAINTING_TIMEOUT),
                resident,
                budget,
                character=character,
            ),
            picture_screener=screener,
            composer=ModelComposer(
                connect(chosen, COMPOSING_TIMEOUT),
                resident,
                budget,
                character=character,
            ),
            # Quick choices, made as a move is chosen: happenings, finds, gifts, mending.
            happener=ModelHappener(
                quick, resident.species, budget, happenings, resident.town
            ),
            finder=(
                ModelFinder(
                    quick, resident.species, budget, records.finds, resident.town
                )
                if records.finds is not None
                else None
            ),
            offerer=ModelOfferer(quick, resident.species, budget, gifts, resident.town),
            mender=ModelMender(quick, resident, budget, character=character),
            # The big model thinks up the day's gift ideas.
            idea_maker=ModelIdeaMaker(writing, resident.species, budget, resident.town),
            translator=ModelTranslator(
                writing, resident, budget, _town_terms(town, finds)
            ),
            screener=screener,
        )


def _town_terms(town: Town, finds: Sequence[Find]) -> dict[str, str]:
    """The town's places, activities and finds, English to Japanese."""
    words = load_town_words(town, finds)
    english, japanese = words[ENGLISH], words["ja"]
    terms = {
        english.places[key].name: place.name for key, place in japanese.places.items()
    }
    for label, activity in japanese.activities.items():
        terms[label] = activity.label
        terms[english.activities[label].doing] = activity.doing
    terms |= dict(japanese.finds)
    return terms
