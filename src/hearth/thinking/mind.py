"""The mind: chooses one to three of the moves on offer, all minds alike. The scripted
mind follows free simple rules; the model mind asks a model within the daily
allowance, on autopilot when it cannot.
"""

import logging
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from hearth.mail.people import KEEPER
from hearth.records import Records
from hearth.remembering.keys import craft_key, place_key
from hearth.remembering.knowledge import Knowledge, Moment
from hearth.remembering.memory import Memory
from hearth.resident.identity import Identity
from hearth.resident.interests import describe as interest_text
from hearth.resident.needs import FEELINGS, STRENGTHS, Needs
from hearth.resident.threads import describe
from hearth.thinking import prompts
from hearth.thinking.brain import Brain
from hearth.thinking.providers.request import Request
from hearth.town.clock import reflection_day
from hearth.town.finds import COLLECTION_SIZE, Found
from hearth.town.gifts import from_whom
from hearth.town.moves import Activity, Go, Move
from hearth.town.world import MAX_MOVES_PER_CHOICE, World
from hearth.words import excerpt, join

log = logging.getLogger(__name__)

# Which mind made a decision: its model's name, "autopilot", or "scripted" (rules).
type MadeBy = str


@dataclass(frozen=True, slots=True)
class Decision:
    """What it considered, chose (by label) and why, a moment to remember, which mind
    made it, and what it would let go from a full collection, by name."""

    consider: str
    moves: tuple[str, ...]
    because: str
    remember: str | None = None
    made_by: MadeBy = "scripted"
    let_go: str | None = None

    def __post_init__(self) -> None:
        if not 1 <= len(self.moves) <= MAX_MOVES_PER_CHOICE:
            raise ValueError(f"A decision has 1 to {MAX_MOVES_PER_CHOICE} moves.")


class Mind(Protocol):
    def decide(self, world: World, needs: Needs) -> Decision:
        """Choose from what the world offers right now. Only called when idle."""
        ...


# Scripted mind: walking first, or having done it lately, makes an activity appeal less.
WALK_FACTOR = 0.8
REPEAT_LOOKBACK = 3
REPEAT_FACTOR = 0.3
JITTER = (0.75, 1.25)
# A need weaker than "a little" is not felt, so it pulls no choice; with nothing
# felt, it picks at random, as an idle creature might.
FELT = min(threshold for threshold, _ in STRENGTHS)


class ScriptedMind:
    """Eases the strongest needs with what is here, or walks next door to find it."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng if rng is not None else random.Random()

    def decide(self, world: World, needs: Needs) -> Decision:
        on_offer = world.on_offer()
        offered = on_offer.moves
        if not offered:
            raise ValueError("Nothing is on offer to choose from.")

        options: list[tuple[float, tuple[Move, ...], Activity]] = []
        for move in offered:
            if isinstance(move, Activity):
                options.append((self._appeal(move, needs), (move,), move))
            elif isinstance(move, Go):
                there = on_offer.after[move.label]
                options += self._options_after_walking(move, there, needs)

        best, plan, target = max(options, key=lambda option: option[0])
        if best <= 0:
            move = self.rng.choice(offered)
            return Decision(
                consider="Nothing in particular calls to me.",
                moves=(move.label,),
                because=f"I'll {move.label} and see what turns up.",
            )

        ranked = sorted(options, key=lambda option: option[0], reverse=True)
        ideas = list(dict.fromkeys(option[2].label for option in ranked))[:3]
        # The felt need the choice eases most is the reason for it.
        need = max(
            (n for n in target.satisfies if needs.levels[n] >= FELT),
            key=lambda n: needs.levels[n] * target.satisfies[n],
        )
        what = " and ".join(move.label for move in plan)
        strength = next(
            word for threshold, word in STRENGTHS if needs.levels[need] >= threshold
        )
        because = f"I feel {strength} {FEELINGS[need]}, so I'll {what}."
        return Decision(
            consider=f"I could {join(ideas, last=' or ')}.",
            moves=tuple(move.label for move in plan),
            because=because,
        )

    def _options_after_walking(
        self, go: Go, there: Sequence[Activity], needs: Needs
    ) -> list[tuple[float, tuple[Move, ...], Activity]]:
        return [
            (self._appeal(activity, needs) * WALK_FACTOR, (go, activity), activity)
            for activity in there
        ]

    def _appeal(self, activity: Activity, needs: Needs) -> float:
        """How much it would help, by the strength of each felt need it eases."""
        value = sum(
            needs.levels[need] * amount
            for need, amount in activity.satisfies.items()
            if needs.levels[need] >= FELT
        )
        if activity.label in needs.recent[-REPEAT_LOOKBACK:]:
            value *= REPEAT_FACTOR
        return value * self.rng.uniform(*JITTER)


# Model mind: the small model at low effort; the provider adds room to think.
EFFORT = "low"
MAX_TOKENS = 1024
RECENT_FEED = 8
# Its latest diary entries, a line from each, so its thoughts sound like it.
VOICE_LINES = 2
# The latest things it kept, a collection's worth, so it can say which to let go.
KEPT_SHOWN = COLLECTION_SIZE

TIRED = "I'm too tired to think much"
FOGGY = "My thoughts are foggy just now"


class ModelMind:
    """Its model chooses; on autopilot when the allowance is spent or it fails."""

    def __init__(
        self,
        brain: Brain,
        identity: Identity,
        memory: Memory,
        records: Records | None = None,
        knowledge: Knowledge | None = None,
        autopilot: Mind | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self.brain = brain
        self.identity = identity
        self.memory = memory
        self.records = records if records is not None else Records()
        self.knowledge = knowledge
        self.autopilot = autopilot if autopilot is not None else ScriptedMind()
        self.rng = rng if rng is not None else random.Random()

    def decide(self, world: World, needs: Needs) -> Decision:
        if self.brain.budget.exhausted():
            return self._carry_on(world, needs, TIRED)
        people = self._people()
        held = self.records.finds.held() if self.records.finds else None
        scene = prompts.Scene(
            # Shuffled each time, as a model leans toward what is listed first.
            world.observe().shuffled(self.rng),
            world.clock.now(),
            self.memory.recent_feed(RECENT_FEED),
            self._holding(world, held, people),
            kept=self._kept(),
            collection_full=self._collection_full(held),
        )
        labels = scene.observation.labels
        let_go = scene.could_let_go()
        outlook = self._outlook(scene.now, people)
        request = Request(
            model=self.brain.provider.routine_model,
            system=prompts.system_prompt(self.identity, outlook, scene.now),
            prompt=self._situation(world, needs, scene),
            max_tokens=MAX_TOKENS,
            effort=EFFORT,
            schema=prompts.answer_schema(labels, let_go),
            repeated=True,
        )
        text = self.brain.ask_or_none(request, "choose")
        if text is None:
            return self._carry_on(world, needs, FOGGY)
        answer = prompts.parse_answer(text, labels, let_go)
        if answer is None:
            log.warning("The answer could not be used.")
            return self._carry_on(world, needs, FOGGY)
        return self._follow(world, needs, scene, answer, request.model)

    def _people(self) -> Mapping[str, str]:
        """The people it knows, by internal key; just the owner without the table."""
        people = self.records.people
        if people is None:
            return {KEEPER: self.identity.keeper}
        return people.known(self.identity.keeper)

    def _outlook(self, now: datetime, people: Mapping[str, str]) -> prompts.Outlook:
        """What it carries from day to day: its beliefs, the lines it holds, its open
        threads and its interests, and its latest night."""
        records = self.records
        beliefs = records.beliefs.texts() if records.beliefs else []
        night = records.nights.latest() if records.nights else None
        threads = (
            [describe(t, people) for t in records.threads.open_threads()]
            if records.threads
            else []
        )
        interests = (
            [interest_text(i) for i in records.interests.active(reflection_day(now))]
            if records.interests
            else []
        )
        return prompts.Outlook(
            beliefs=beliefs,
            lines=prompts.held_texts(records.character),
            threads=threads,
            interests=interests,
            night=night,
        )

    def _situation(self, world: World, needs: Needs, scene: prompts.Scene) -> str:
        """What is true right now, and what comes back to it here."""
        cue = scene.cue()
        practice = self.records.practice
        described = practice.described(scene.now) if practice else None
        return prompts.situation_prompt(
            scene,
            needs.describe(),
            recollections=self.memory.recall(world.state.location, scene.now, cue),
            known=self._known(world, cue, described or {}),
            voice=self._voice(),
            practice=described,
        )

    def _collection_full(self, held: Found | None) -> bool:
        """Whether it holds something, not food, with its collection full, so it is
        asked what it would let go."""
        finds = self.records.finds
        return (
            held is not None
            and held.gift != "food"
            and finds is not None
            and finds.collection_full()
        )

    def _follow(
        self,
        world: World,
        needs: Needs,
        scene: prompts.Scene,
        answer: prompts.Answer,
        model: str,
    ) -> Decision:
        """As much of its plan as can be followed, and its moment to remember if the
        scene shows it; on autopilot when none of the plan can be followed."""
        moves = world.possible_plan(answer.moves)
        if not moves:
            log.warning(
                "None of the plan can be followed: %s.", "; ".join(answer.moves)
            )
            return self._carry_on(world, needs, FOGGY)
        if moves != answer.moves:
            log.info(
                "The plan as it can be followed: %s (it chose %s).",
                "; ".join(moves),
                "; ".join(answer.moves),
            )
        remember = answer.remember
        return Decision(
            consider=answer.consider,
            moves=moves,
            because=answer.because,
            remember=remember if remember and scene.shows(remember) else None,
            made_by=model,
            let_go=answer.let_go,
        )

    def _voice(self) -> list[str]:
        """A line from each of its latest diary entries."""
        diary = self.records.diary
        if diary is None:
            return []
        return [excerpt(entry.text) for entry in diary.recent(VOICE_LINES)]

    def _holding(
        self, world: World, held: Found | None, people: Mapping[str, str]
    ) -> str | None:
        """What it holds, if anything: where it was found, or who left it as a gift
        (by `people`), and what is wrong with it."""
        if held is None:
            return None
        place = world.town.places.get(held.place)
        if held.gift is not None:
            who = from_whom(held.given_by, people)
            said = f"{held.name}, a gift from {who}, left in the willow's hollow"
        else:
            said = f"{held.name}, found {place.where}" if place else held.name
        return f"{said}: {held.wrong}" if held.wrong else said

    def _kept(self) -> list[str]:
        """The names of the latest things in its collection."""
        finds = self.records.finds
        kept = finds.kept() if finds else []
        return [found.name for found in kept[-KEPT_SHOWN:]]

    def _known(self, world: World, cue: str, practice: Mapping[str, str]) -> list[str]:
        """What it knows that matters most here and now; where it is and its crafts
        are in the situation already."""
        if self.knowledge is None:
            return []
        place = world.state.location
        told = {place_key(place), *(craft_key(craft) for craft in practice)}
        moment = Moment(text=cue, place=place, told=frozenset(told))
        return self.knowledge.known(moment, world.clock.now())

    def _carry_on(self, world: World, needs: Needs, why: str) -> Decision:
        """Autopilot: the last activity again if it is on offer, else simple rules."""
        offered = {move.label for move in world.offered_moves()}
        last = needs.recent[-1] if needs.recent else None
        if last in offered:
            return Decision(
                consider=f"{why}.",
                moves=(last,),
                because=f"{why}, so I'll {last} again.",
                made_by="autopilot",
            )
        fallback = self.autopilot.decide(world, needs)
        return Decision(
            consider=f"{why}.",
            moves=fallback.moves,
            because=fallback.because,
            made_by="autopilot",
        )
