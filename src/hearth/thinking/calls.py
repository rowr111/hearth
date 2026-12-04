"""Calling the model: one way for the mind, the writers and nightly reflection.

A call is sent through a provider (see providers), every attempt it was billed for
is added to the day's allowance (see budget), and its text is returned, or None if
it stopped early (refused, or cut short), which is still paid for. A caller that
needs more than the text, such as where a look-up read it, can have the whole
answer instead. If the model cannot be reached, or answers with an error, nothing is
paid and Unreachable is raised, so the caller can carry on without it, or try again
later.

Writing uses the provider's big model while the day's allowance allows it, then its
small one. A call the day's allowance does not allow is not made, and is logged as
the resident too tired for it. Making something of its own in the workshop asks
only the big model (ask_big_model), and the quick choices and short notes only the
small one (ask_small_model).
"""

import logging
from collections.abc import Mapping
from typing import Any

from hearth.thinking.budget import Budget, Usage
from hearth.thinking.providers.request import (
    Answer,
    Picture,
    Provider,
    Request,
    Unreachable,
)

log = logging.getLogger(__name__)

# What is logged when the day's allowance does not allow a call, with what it was to
# do ("write").
TOO_TIRED = "Too tired to %s: the day's allowance is spent."
# What is logged when an answer stops early, with what the call was to do ("write")
# and the provider's own word for why.
STOPPED_EARLY = "Could not %s: the answer stopped early (%s)."


def writing_model(provider: Provider, budget: Budget, to: str) -> str | None:
    """The model to write with: the big one while the day's allowance allows it,
    then the small one, then none, logged as too tired `to` ("write")."""
    for model in (provider.writing_model, provider.routine_model):
        if budget.allows(model):
            return model
    log.info(TOO_TIRED, to)
    return None


def allowed(budget: Budget, model: str, to: str) -> bool:
    """Whether the day's allowance allows a call to `model`; if not, it is logged
    as too tired `to` ("paint")."""
    if budget.allows(model):
        return True
    log.info(TOO_TIRED, to)
    return False


def ask(
    provider: Provider,
    budget: Budget,
    request: Request,
    doing: str,
    translating: bool = False,
) -> str | None:
    """Send `request` and return the answer's text, or None if it stopped early.
    Every attempt it was billed for is recorded first, as translating the pages if
    it was (see Budget.record). `doing` says what the call was for, in the log
    ("write", "reflect"). Raises Unreachable if the model could not be reached or
    answered with an error."""
    answer = call(provider, budget, request, doing, translating)
    if answer.stopped != "done":
        log.warning(STOPPED_EARLY, doing, answer.reason)
        return None
    return answer.text


def ask_or_none(
    provider: Provider, budget: Budget, request: Request, doing: str
) -> str | None:
    """As ask, but None too if the model could not be reached or answered with an
    error, for a caller that carries on without it."""
    try:
        return ask(provider, budget, request, doing)
    except Unreachable:
        return None


def can_ask_big_model(provider: Provider, budget: Budget) -> bool:
    """Whether the day's allowance allows the big model now, so what asks only it
    (see ask_big_model) has it in it to make something."""
    return budget.allows(provider.writing_model)


def ask_big_model(
    provider: Provider,
    budget: Budget,
    system: str,
    prompt: str,
    max_tokens: int,
    schema: Mapping[str, Any],
    doing: str,
    to: str,
    image: Picture | None = None,
) -> str | None:
    """The answer's text, from the big model at medium effort; or None if there is
    none: the day's allowance does not allow the big model (logged as too tired
    `to`, "paint"), it could not be reached, or the answer stopped early (see
    ask). `doing` is what the call is for, in the log."""
    model = provider.writing_model
    if not allowed(budget, model, to):
        return None
    request = Request(
        model=model,
        system=system,
        prompt=prompt,
        max_tokens=max_tokens,
        effort="medium",
        schema=schema,
        image=image,
    )
    return ask_or_none(provider, budget, request, doing)


def ask_small_model(
    provider: Provider,
    budget: Budget,
    system: str,
    prompt: str,
    max_tokens: int,
    schema: Mapping[str, Any] | None,
    doing: str,
    to: str,
    image: Picture | None = None,
) -> str | None:
    """As ask_big_model, but from the small model at low effort, and with no
    `schema` for an answer in plain text."""
    model = provider.routine_model
    if not allowed(budget, model, to):
        return None
    request = Request(
        model=model,
        system=system,
        prompt=prompt,
        max_tokens=max_tokens,
        effort="low",
        schema=schema,
        image=image,
    )
    return ask_or_none(provider, budget, request, doing)


def call_or_none(
    provider: Provider, budget: Budget, request: Request, doing: str
) -> Answer | None:
    """As call, for a caller that carries on without an answer but needs to know
    when the model refused: the whole answer if it was done or refused; or None if
    the model could not be reached or answered with an error, or the answer was cut
    short (logged as ask logs it)."""
    try:
        answer = call(provider, budget, request, doing)
    except Unreachable:
        return None
    if answer.stopped == "cut short":
        log.warning(STOPPED_EARLY, doing, answer.reason)
        return None
    return answer


def call(
    provider: Provider,
    budget: Budget,
    request: Request,
    doing: str,
    translating: bool = False,
) -> Answer:
    """Send `request` and return the whole answer, however it stopped, for a caller
    that needs more of it than its text. Every attempt it was billed for is
    recorded as soon as it is known, as ask says; one made by a model whose price
    is not known (a provider's own fallback, say) is priced as the model asked for.
    Raises Unreachable as ask does."""

    def bill(model: str, usage: Usage) -> None:
        if not budget.knows(model):
            log.info("Answered by %s; priced at %s rates.", model, request.model)
            model = request.model
        budget.record(model, usage, translating)

    return provider.send(request, doing, bill)
