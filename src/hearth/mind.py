"""The mind: chooses one to three of the moves the world offers.

Every mind returns the same kind of decision, so the loop treats them all alike. The
scripted mind follows simple rules and costs nothing, which makes it useful for
watching and testing the world. The Claude mind asks Claude to choose, within the
daily allowance, and goes on autopilot when it cannot.
"""

import logging
import random
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

import anthropic

from hearth import prompts
from hearth.budget import Budget, Usage
from hearth.clock import part_of_day, to_local
from hearth.identity import Identity
from hearth.memory import Memory
from hearth.moves import Activity, Go, Move
from hearth.needs import FEELINGS, STRENGTHS, Needs
from hearth.world import MAX_MOVES_PER_CHOICE, World

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Decision:
    """What the mind considered, the moves it chose (by label), and why."""

    consider: str
    moves: tuple[str, ...]
    because: str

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
        need = max(
            target.satisfies, key=lambda n: needs.levels[n] * target.satisfies[n]
        )
        what = " and ".join(move.label for move in plan)
        strength = next(
            (word for threshold, word in STRENGTHS if needs.levels[need] >= threshold),
            None,
        )
        if strength is None:
            because = f"Nothing is pressing, so I'll {what}."
        else:
            because = f"I feel {strength} {FEELINGS[need]}, so I'll {what}."
        return Decision(
            consider=f"I could {_join_or(ideas)}.",
            moves=tuple(move.label for move in plan),
            because=because,
        )

    def _options_after_walking(
        self, world: World, go: Go, needs: Needs
    ) -> list[tuple[float, tuple[Move, ...], Activity]]:
        arrival = world.clock.now() + timedelta(minutes=go.minutes / world.speed)
        part = part_of_day(to_local(arrival))
        destination = world.town.places[go.destination]
        return [
            (self._appeal(activity, needs) * WALK_FACTOR, (go, activity), activity)
            for activity in destination.activities
            if activity.possible_in(part) and world.condition_met(activity)
        ]

    def _appeal(self, activity: Activity, needs: Needs) -> float:
        """How much an activity would help, weighted by how strong each need is."""
        value = sum(
            needs.levels[need] * amount for need, amount in activity.satisfies.items()
        )
        if activity.label in needs.recent[-REPEAT_LOOKBACK:]:
            value *= REPEAT_FACTOR
        return value * self.rng.uniform(*JITTER)


def _join_or(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " or " + items[-1]


# Claude mind: routine moves use the small model, at low effort to keep its thinking
# short. The answer is a few dozen words, so MAX_TOKENS mostly leaves room to think.
ROUTINE_MODEL = "claude-haiku-5-5"
EFFORT = "low"
MAX_TOKENS = 2048
RECENT_FEED = 8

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
    ) -> None:
        self.client = client
        self.system = prompts.system_prompt(identity)
        self.memory = memory
        self.budget = budget
        self.autopilot = autopilot if autopilot is not None else ScriptedMind()

    def decide(self, world: World, needs: Needs) -> Decision:
        if self.budget.exhausted():
            return self._carry_on(world, needs, TIRED)

        labels = [move.label for move in world.offered_moves()]
        now = world.clock.now()
        situation = prompts.situation_prompt(
            world.observe(),
            needs.describe(),
            self.memory.recall(world.state.location, now),
            self.memory.recent_feed(RECENT_FEED),
            now,
        )
        try:
            response = self.client.messages.create(
                model=ROUTINE_MODEL,
                max_tokens=MAX_TOKENS,
                system=[
                    {
                        "type": "text",
                        "text": self.system,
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

        self.budget.record(ROUTINE_MODEL, _usage(response.usage))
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
        return Decision(
            consider=answer.consider, moves=answer.moves, because=answer.because
        )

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
            )
        fallback = self.autopilot.decide(world, needs)
        return Decision(
            consider=f"{why}.", moves=fallback.moves, because=fallback.because
        )


def _usage(usage: Any) -> Usage:
    return Usage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
    )
