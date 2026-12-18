"""What the resident thinks with: simple rules, for free, or the chosen provider's
models."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Self

from hearth.config import SearchChoice, SearchWay
from hearth.content import Content
from hearth.languages import ENGLISH
from hearth.records import Records
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.memory import Memory
from hearth.resident.identity import Identity
from hearth.searching.opening import PageOpener
from hearth.searching.searxng import SearXNG
from hearth.site.townwords import load_town_words
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget
from hearth.thinking.crafts.composing import Composer, ModelComposer, ScriptedComposer
from hearth.thinking.crafts.painting import ModelPainter, Painter, ScriptedPainter
from hearth.thinking.crafts.revisiting import (
    ModelRevisiter,
    Revisiter,
    ScriptedRevisiter,
)
from hearth.thinking.crafts.tidying import ModelTidier, ScriptedTidier, Tidier
from hearth.thinking.looking import (
    Looker,
    ModelLooker,
    ScriptedLooker,
    SearchingLooker,
)
from hearth.thinking.mind import Mind, ModelMind, ScriptedMind
from hearth.thinking.models import ProviderSettings
from hearth.thinking.night.reflection import (
    ModelReflector,
    Reflector,
    ScriptedReflector,
)
from hearth.thinking.providers.connect import connect
from hearth.thinking.reading import ModelReader, Reader, ScriptedReader
from hearth.thinking.screening import (
    ModelScreener,
    PictureScreener,
    Screener,
    ScriptedPictureScreener,
)
from hearth.thinking.town.finder import Finder, ModelFinder
from hearth.thinking.town.gift_ideas import IdeaMaker, ModelIdeaMaker, ScriptedIdeaMaker
from hearth.thinking.town.happener import Happener, ModelHappener, ScriptedHappener
from hearth.thinking.town.mending import Mender, ModelMender, ScriptedMender
from hearth.thinking.town.offering import ModelOfferer, Offerer, ScriptedOfferer
from hearth.thinking.translator import ModelTranslator, Translator
from hearth.thinking.writer import ModelWriter, ScriptedWriter, Writer
from hearth.town.finds import Find
from hearth.town.world import Town

# Seconds a model call may take, by its use; one that runs out is not tried again.
API_TIMEOUT = 60.0
WRITING_TIMEOUT = 180.0
PAINTING_TIMEOUT = 300.0
COMPOSING_TIMEOUT = 240.0

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class Thinkers:
    """Its mind, and a thinker for each part of the loop: one left out is off, but
    the tidier, mender, revisiter and idea maker go by simple rules."""

    mind: Mind
    writer: Writer | None = None
    reflector: Reflector | None = None
    # None: the old terminal is not offered.
    looker: Looker | None = None
    reader: Reader | None = None
    tidier: Tidier = field(default_factory=ScriptedTidier)
    painter: Painter | None = None
    picture_screener: PictureScreener | None = None
    composer: Composer | None = None
    mender: Mender = field(default_factory=ScriptedMender)
    revisiter: Revisiter = field(default_factory=ScriptedRevisiter)
    happener: Happener | None = None
    finder: Finder | None = None
    offerer: Offerer | None = None
    idea_maker: IdeaMaker = field(default_factory=ScriptedIdeaMaker)
    # None: the pages are not translated.
    translator: Translator | None = None
    # None: friends' notes wait unchecked.
    screener: Screener | None = None

    @classmethod
    def scripted(cls, content: Content) -> Self:
        """Simple rules, for free; the loop's own finder picks from the listed finds."""
        return cls(
            mind=ScriptedMind(),
            writer=ScriptedWriter(),
            reflector=ScriptedReflector(),
            looker=ScriptedLooker(),
            reader=ScriptedReader(),
            # Its plain paintings are its own, so they pass their check.
            painter=ScriptedPainter(),
            picture_screener=ScriptedPictureScreener(),
            composer=ScriptedComposer(),
            # Happenings and visitors' gifts come from the lists.
            happener=ScriptedHappener(content.happenings),
            offerer=ScriptedOfferer(content.gifts),
        )

    @classmethod
    def from_models(
        cls,
        chosen: ProviderSettings,
        budget: Budget,
        resident: Identity,
        content: Content,
        records: Records,
        memory: Memory,
        search: SearchChoice,
    ) -> Self:
        """The chosen provider's models, within `budget`, with the listed gifts for
        when they cannot make up the day's."""
        character = records.character
        quick = Brain(connect(chosen, API_TIMEOUT), budget)
        writing = Brain(connect(chosen, WRITING_TIMEOUT), budget)
        # A look-up waits as long as writing does.
        way = search.way_for(chosen.name, writing.provider.can_look_up)
        address = search.searxng_address
        looker: Looker | None
        if way is SearchWay.CLAUDE:
            looker = ModelLooker(writing, resident, character=character)
            log.info("Look-ups: with Claude's own web search.")
        elif way is SearchWay.SEARXNG and address is not None:
            looker = SearchingLooker(
                writing,
                resident,
                character,
                search=SearXNG(address),
                opener=PageOpener(),
            )
            log.info("Look-ups: through SearXNG at %s.", address)
        else:
            looker = None
            log.info(
                "Look-ups: off (the %s provider cannot search, and "
                "HEARTH_SEARXNG_ADDRESS is not set).",
                chosen.name,
            )
        knowledge = Knowledge(
            content.town, records, resident.keeper, names=resident.names_taken()
        )
        # Notes and paintings are checked on the quick connection.
        screener = ModelScreener(quick, resident)
        return cls(
            mind=ModelMind(quick, resident, memory, records, knowledge=knowledge),
            writer=ModelWriter(writing, resident, character=character),
            reflector=ModelReflector(writing, resident),
            looker=looker,
            # These ask the small model, but wait as long as writing does.
            reader=ModelReader(writing, resident, character=character),
            tidier=ModelTidier(writing, resident, character=character),
            revisiter=ModelRevisiter(writing, resident, character=character),
            painter=ModelPainter(
                Brain(connect(chosen, PAINTING_TIMEOUT), budget),
                resident,
                character=character,
            ),
            picture_screener=screener,
            composer=ModelComposer(
                Brain(connect(chosen, COMPOSING_TIMEOUT), budget),
                resident,
                character=character,
            ),
            # Quick choices as a move is chosen: happenings, finds, gifts, mending.
            happener=ModelHappener(quick, resident, content.happenings),
            finder=(
                ModelFinder(quick, resident, records.finds)
                if records.finds is not None
                else None
            ),
            offerer=ModelOfferer(quick, resident, content.gifts),
            mender=ModelMender(quick, resident, character=character),
            # The big model thinks up the day's gift ideas.
            idea_maker=ModelIdeaMaker(writing, resident),
            translator=ModelTranslator(
                writing, resident, _town_terms(content.town, content.finds)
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
