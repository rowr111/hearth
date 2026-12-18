"""Asking the model: a Brain sends each call through a provider and pays for every
attempt from the day's allowance.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from hearth.resident.character import Character
from hearth.resident.identity import Identity
from hearth.thinking import prompts
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.providers.request import (
    Answer,
    Effort,
    Picture,
    Provider,
    Request,
    Unreachable,
)

log = logging.getLogger(__name__)

# Logged when the allowance does not allow a call, with what it was to do ("write").
TOO_TIRED = "Too tired to %s: the day's allowance is spent."
# Logged when an answer stops early, with what it was to do and the provider's why.
STOPPED_EARLY = "Could not %s: the answer stopped early (%s)."


@dataclass(frozen=True, slots=True)
class Question:
    """What a thinker asks a model. `schema` is None for plain text; `doing` ("make up a
    tune") and `to` ("play") are for the log, `to` when it is too tired."""

    system: str
    prompt: str
    max_tokens: int
    schema: Mapping[str, Any] | None
    doing: str
    to: str
    image: Picture | None = None


@dataclass(frozen=True, slots=True)
class Brain:
    """A provider's models, asked within the day's allowance (`budget`)."""

    provider: Provider
    budget: Budget

    def allowed(self, model: str, to: str) -> bool:
        """Whether `model` is allowed; if not, logs being too tired `to` ("paint")."""
        if self.budget.allows(model):
            return True
        log.info(TOO_TIRED, to)
        return False

    def writing_model(self, to: str) -> str | None:
        """The big model while allowed, then the small one, then None (logged)."""
        for model in (self.provider.writing_model, self.provider.routine_model):
            if self.budget.allows(model):
                return model
        log.info(TOO_TIRED, to)
        return None

    def can_ask_big_model(self) -> bool:
        """Whether the allowance allows the big model now."""
        return self.budget.allows(self.provider.writing_model)

    def ask_big_model(self, question: Question) -> str | None:
        """The big model's answer at medium effort; None if not allowed, unreachable or
        stopped early."""
        return self._ask_model(self.provider.writing_model, "medium", question)

    def ask_small_model(self, question: Question) -> str | None:
        """As ask_big_model, from the small model at low effort."""
        return self._ask_model(self.provider.routine_model, "low", question)

    def _ask_model(self, model: str, effort: Effort, question: Question) -> str | None:
        if not self.allowed(model, question.to):
            return None
        request = Request(
            model=model,
            system=question.system,
            prompt=question.prompt,
            max_tokens=question.max_tokens,
            effort=effort,
            schema=question.schema,
            image=question.image,
        )
        return self.ask_or_none(request, question.doing)

    def ask(
        self, request: Request, doing: str, translating: bool = False
    ) -> str | None:
        """Send `request` and return the answer's text, or None if it stopped early
        (still paid for). Raises Unreachable if the model could not be reached."""
        answer = self.call(request, doing, translating)
        if answer.stopped != "done":
            log.warning(STOPPED_EARLY, doing, answer.reason)
            return None
        return answer.text

    def ask_or_none(self, request: Request, doing: str) -> str | None:
        """As ask, but None too if the model could not be reached."""
        try:
            return self.ask(request, doing)
        except Unreachable:
            return None

    def call(self, request: Request, doing: str, translating: bool = False) -> Answer:
        """The whole answer, however it stopped. An answer from a model with no known
        price (a provider's fallback) is paid at the asked-for model's rates."""

        def bill(model: str, usage: Usage) -> None:
            if not self.budget.knows(model):
                log.info("Answered by %s; priced at %s rates.", model, request.model)
                model = request.model
            self.budget.record(model, usage, translating)

        return self.provider.send(request, doing, bill)

    def call_or_none(self, request: Request, doing: str) -> Answer | None:
        """The whole answer if done or refused, so a caller can tell a refusal; None if
        unreachable or cut short."""
        try:
            answer = self.call(request, doing)
        except Unreachable:
            return None
        if answer.stopped == "cut short":
            log.warning(STOPPED_EARLY, doing, answer.reason)
            return None
        return answer


@dataclass(frozen=True, slots=True)
class ModelThinker:
    """Asks the model as the resident, holding to its character's lines."""

    brain: Brain
    identity: Identity
    character: Character | None = None

    @property
    def held_texts(self) -> list[str]:
        return prompts.held_texts(self.character)
