"""The mind: chooses one to three of the moves the world offers.

Every mind returns the same kind of decision, so the loop treats them all alike. The
scripted mind follows simple rules and costs nothing, which makes it useful for
watching and testing the world.
"""

import random
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from hearth.clock import part_of_day, to_local
from hearth.moves import Activity, Go, Move
from hearth.needs import FEELINGS, STRENGTHS, Needs
from hearth.world import MAX_MOVES_PER_CHOICE, World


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
            if activity.possible_in(part)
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
