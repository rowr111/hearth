"""The mind: chooses one to three of the moves the world offers.

Every mind returns the same kind of decision, so the loop treats them all alike. The
scripted mind follows simple rules and costs nothing, which makes it useful for
watching and testing the world. The Claude mind asks Claude to choose, within the
daily allowance, and goes on autopilot when it cannot.
"""

import logging
import random
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, Protocol

import anthropic

from hearth.mail.letters import KEEPER
from hearth.remembering.diary import Diary, excerpt
from hearth.remembering.fixation import content_words
from hearth.remembering.knowledge import Knowledge, Moment, craft_key, place_key
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.resident.character import Character
from hearth.resident.growth import Growth
from hearth.resident.identity import Identity
from hearth.resident.interests import Interests
from hearth.resident.interests import describe as interest_text
from hearth.resident.needs import FEELINGS, STRENGTHS, Needs
from hearth.resident.practice import Practice
from hearth.resident.threads import Threads, describe
from hearth.thinking import prompts
from hearth.thinking.budget import Budget, Usage
from hearth.town.clock import reflection_day
from hearth.town.finds import Finds
from hearth.town.moves import Activity, Go, Move
from hearth.town.world import MAX_MOVES_PER_CHOICE, World
from hearth.words import join

log = logging.getLogger(__name__)

# Which mind made a decision: Claude, autopilot (the Claude mind carrying on by simple
# rules when it cannot ask Claude), or the free scripted mind, which any other mind
# that follows rules counts as.
MadeBy = Literal["claude", "autopilot", "scripted"]


@dataclass(frozen=True, slots=True)
class Decision:
    """What the mind considered, the moves it chose (by label), and why, a moment it
    wants to remember, in its own words, if any, and which mind made it."""

    consider: str
    moves: tuple[str, ...]
    because: str
    remember: str | None = None
    made_by: MadeBy = "scripted"

    def __post_init__(self) -> None:
        if not 1 <= len(self.moves) <= MAX_MOVES_PER_CHOICE:
            raise ValueError(f"A decision has 1 to {MAX_MOVES_PER_CHOICE} moves.")


class Mind(Protocol):
    def decide(self, world: World, needs: Needs) -> Decision:
        """Choose from what the world offers right now. Only called when idle."""
        ...


# Scripted mind: walking somewhere first makes an activity a little less appealing,
# and so does having done it in the last few activities.
WALK_FACTOR = 0.8
REPEAT_LOOKBACK = 3
REPEAT_FACTOR = 0.3
JITTER = (0.75, 1.25)
# A need weaker than "a little" (in needs' words) is not felt, so it pulls no choice:
# with nothing felt, the scripted mind picks something at random, as an idle creature
# might, instead of easing a need it barely has.
FELT = min(threshold for threshold, _ in STRENGTHS)


class ScriptedMind:
    """Eases the strongest needs with what is here, or walks next door to find it."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng if rng is not None else random.Random()

    def decide(self, world: World, needs: Needs) -> Decision:
        offered = world.offered_moves()
        if not offered:
            raise ValueError("Nothing is on offer to choose from.")

        options: list[tuple[float, tuple[Move, ...], Activity]] = []
        for move in offered:
            if isinstance(move, Activity):
                options.append((self._appeal(move, needs), (move,), move))
            elif isinstance(move, Go):
                options += self._options_after_walking(world, move, needs)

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
        self, world: World, go: Go, needs: Needs
    ) -> list[tuple[float, tuple[Move, ...], Activity]]:
        arrival = world.clock.now() + timedelta(minutes=go.minutes)
        destination = world.town.places[go.destination]
        return [
            (self._appeal(activity, needs) * WALK_FACTOR, (go, activity), activity)
            for activity in world.activities_on_offer(destination, arrival)
        ]

    def _appeal(self, activity: Activity, needs: Needs) -> float:
        """How much an activity would help, weighted by how strong each need it eases
        is, counting only the needs it feels (FELT and up)."""
        value = sum(
            needs.levels[need] * amount
            for need, amount in activity.satisfies.items()
            if needs.levels[need] >= FELT
        )
        if activity.label in needs.recent[-REPEAT_LOOKBACK:]:
            value *= REPEAT_FACTOR
        return value * self.rng.uniform(*JITTER)


# Claude mind: routine moves use the small model, at low effort to keep its thinking
# short. The answer is a few dozen words, so MAX_TOKENS mostly leaves room to think.
ROUTINE_MODEL = "claude-haiku-5-5"
EFFORT = "low"
MAX_TOKENS = 2048
RECENT_FEED = 8
# How many of its own recent diary entries lend a line each, so its thoughts sound
# like it.
VOICE_LINES = 2
# How many of the things it has kept are named: the latest ones.
KEPT_SHOWN = 12

TIRED = "I'm too tired to think much"
FOGGY = "My thoughts are foggy just now"


class ClaudeMind:
    """Asks Claude to choose from what is on offer, and goes on autopilot when it
    cannot: when the day's allowance is spent, or the API fails or refuses."""

    def __init__(
        self,
        client: anthropic.Anthropic,
        identity: Identity,
        memory: Memory,
        budget: Budget,
        autopilot: Mind | None = None,
        growth: Growth | None = None,
        diary: Diary | None = None,
        character: Character | None = None,
        nights: Nights | None = None,
        finds: Finds | None = None,
        threads: Threads | None = None,
        interests: Interests | None = None,
        practice: Practice | None = None,
        knowledge: Knowledge | None = None,
    ) -> None:
        self.client = client
        self.identity = identity
        self.memory = memory
        self.budget = budget
        self.autopilot = autopilot if autopilot is not None else ScriptedMind()
        self.growth = growth
        self.diary = diary
        self.character = character
        self.nights = nights
        self.finds = finds
        self.threads = threads
        self.interests = interests
        self.practice = practice
        self.knowledge = knowledge

    def decide(self, world: World, needs: Needs) -> Decision:
        if self.budget.exhausted():
            return self._carry_on(world, needs, TIRED)

        # Everything a plan may name: what is on offer here, and what can follow
        # each walk, as listed under it.
        observation = world.observe()
        labels = list(observation.labels)
        now = world.clock.now()
        beliefs = [b.text for b in self.growth.beliefs()] if self.growth else []
        own_lines = self.character.own_texts() if self.character else []
        night = self.nights.latest() if self.nights else None
        people = {KEEPER: self.identity.keeper}
        threads = (
            [describe(t, people) for t in self.threads.open_threads()]
            if self.threads
            else []
        )
        interests = (
            [interest_text(i) for i in self.interests.active(reflection_day(now))]
            if self.interests
            else []
        )
        system = prompts.system_prompt(
            self.identity, beliefs, own_lines, night, now, threads, interests
        )
        recent = self.memory.recent_feed(RECENT_FEED)
        holding = self._holding(world)
        # What is in front of it brings back earlier days that shared it: what it
        # is holding, and what it noticed lately. Where it is already brings back
        # that place's memories, and what it did would only bring back the first
        # time it did each thing.
        cue = "\n".join(
            [holding or "", *(e.text for e in recent if e.kind == "noticed")]
        )
        practice = self.practice.described(now) if self.practice else None
        situation = prompts.situation_prompt(
            observation,
            needs.describe(),
            self.memory.recall(world.state.location, now, cue),
            recent,
            now,
            practice=practice,
            voice=self._voice(),
            holding=holding,
            kept=self._kept(),
            known=self._known(world, cue, practice or {}),
        )
        try:
            response = self.client.messages.create(
                model=ROUTINE_MODEL,
                max_tokens=MAX_TOKENS,
                system=[
                    {
                        "type": "text",
                        "text": system,
                        "cache_control": {"type": "ephemeral", "ttl": "1h"},
                    }
                ],
                messages=[{"role": "user", "content": situation}],
                output_config={
                    "effort": EFFORT,
                    "format": {
                        "type": "json_schema",
                        "schema": prompts.answer_schema(labels),
                    },
                },
            )
        except (
            anthropic.AuthenticationError,
            anthropic.PermissionDeniedError,
        ) as error:
            log.error(
                "The API key was not accepted (%s): %s",
                error.status_code,
                error.message,
            )
            return self._carry_on(world, needs, FOGGY)
        except anthropic.APIStatusError as error:
            log.warning("The API answered %s: %s", error.status_code, error.message)
            return self._carry_on(world, needs, FOGGY)
        except anthropic.APIConnectionError as error:
            log.warning("Could not reach the API: %s", error)
            return self._carry_on(world, needs, FOGGY)

        self.budget.record(ROUTINE_MODEL, Usage.from_api(response.usage))
        if response.stop_reason != "end_turn":
            log.warning("The answer stopped early (%s).", response.stop_reason)
            return self._carry_on(world, needs, FOGGY)
        text = next(
            (block.text for block in response.content if block.type == "text"), ""
        )
        answer = prompts.parse_answer(text, labels)
        if answer is None:
            log.warning("The answer could not be used.")
            return self._carry_on(world, needs, FOGGY)
        # A guard after the model, in code: only as much of the plan as can be
        # followed from here, in order, is kept.
        moves = world.possible_plan(answer.moves)
        if not moves:
            log.warning(
                "None of the plan can be followed: %s.", "; ".join(answer.moves)
            )
            return self._carry_on(world, needs, FOGGY)
        if moves != answer.moves:
            log.info(
                "Only part of the plan can be followed: %s, not %s.",
                "; ".join(moves),
                "; ".join(answer.moves),
            )
        # A moment to remember must name something in front of it, not one made
        # up: it shares a word with where it is, what it holds, or what just happened.
        remember = answer.remember
        scene = "\n".join(
            [
                observation.place,
                observation.surroundings,
                holding or "",
                *(entry.text for entry in recent),
            ]
        )
        if remember and not content_words(remember) & content_words(scene):
            remember = None
        return Decision(
            consider=answer.consider,
            moves=moves,
            because=answer.because,
            remember=remember,
            made_by="claude",
        )

    def _voice(self) -> list[str]:
        """A line from each of its latest diary entries."""
        if self.diary is None:
            return []
        return [excerpt(entry.text) for entry in self.diary.recent(VOICE_LINES)]

    def _holding(self, world: World) -> str | None:
        """What it is holding, if anything, and where it found it."""
        held = self.finds.held() if self.finds else None
        if held is None:
            return None
        place = world.town.places.get(held.place)
        return f"{held.name}, found {place.where}" if place else held.name

    def _kept(self) -> list[str]:
        """The names of the latest things it has found and kept."""
        kept = self.finds.kept() if self.finds else []
        return [found.name for found in kept[-KEPT_SHOWN:]]

    def _known(self, world: World, cue: str, practice: Mapping[str, str]) -> list[str]:
        """What it knows that matters most right now, lit by where it is and by what
        is in front of it. Where it is and how it stands at its crafts are already
        in the situation, so they are not handed over again."""
        if self.knowledge is None:
            return []
        place = world.state.location
        told = {place_key(place), *(craft_key(craft) for craft in practice)}
        moment = Moment(text=cue, place=place, told=frozenset(told))
        return self.knowledge.known(moment, world.clock.now())

    def _carry_on(self, world: World, needs: Needs, why: str) -> Decision:
        """Autopilot: carry on with the last activity if it is on offer, otherwise
        follow the simple rules."""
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
