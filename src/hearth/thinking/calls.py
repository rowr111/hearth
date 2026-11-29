"""Calling the model: one way for the mind, the writers and nightly reflection.

A call is sent, every attempt it was billed for is added to the day's allowance (see
budget), and its text is returned, or None if it stopped early (refused, or cut
short), which is still paid for. A caller that needs more than the text, such as
where a look-up read it, can have the whole response instead. If the model cannot be
reached, or answers with an error, nothing is paid and Unreachable is raised, so the
caller can carry on without it, or try again later.

Writing uses the big model while the day's allowance allows it, then the small one.
A request to the big model that it refuses is re-run on Anthropic's own fallback
model within the same call, instead of simply stopping.
"""

import logging
from dataclasses import replace
from typing import Any

import anthropic

from hearth.thinking.budget import RATES, Budget, Usage

log = logging.getLogger(__name__)

WRITING_MODEL = "claude-opus-5-5"
ROUTINE_MODEL = "claude-haiku-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class Unreachable(Exception):
    """The model could not be reached, or answered with an error: nothing was paid."""


def writing_model(budget: Budget) -> str | None:
    """The model to write with: the big one while the day's allowance allows it,
    then the small one, then none."""
    for model in (WRITING_MODEL, ROUTINE_MODEL):
        if budget.allows(model):
            return model
    return None


def ask(
    client: anthropic.Anthropic,
    budget: Budget,
    request: dict[str, Any],
    doing: str,
    translating: bool = False,
) -> str | None:
    """Send `request` and return the answer's text, or None if it stopped early.
    Every attempt it was billed for is recorded first, as translating the pages if
    it was (see Budget.record). `doing` says what the call was for, in the log
    ("write", "reflect"). Raises Unreachable if the model could not be reached or
    answered with an error."""
    response = call(client, budget, request, doing, translating)
    if response.stop_reason != "end_turn":
        log.warning(
            "Could not %s: the answer stopped early (%s).", doing, response.stop_reason
        )
        return None
    return "".join(block.text for block in response.content if block.type == "text")


def call(
    client: anthropic.Anthropic,
    budget: Budget,
    request: dict[str, Any],
    doing: str,
    translating: bool = False,
) -> Any:
    """Send `request` and return the whole response, however it stopped, for a
    caller that needs more of it than its text. Every attempt it was billed for is
    recorded first, as ask says. Raises Unreachable as ask does."""
    model = request["model"]
    try:
        if model == WRITING_MODEL:
            # Anthropic's own fallback: a refused request is re-run on another
            # model within the same call, with the same answer shape, instead of
            # simply stopping.
            response = client.beta.messages.create(
                **request, betas=[FALLBACK_BETA], fallbacks="default"
            )
        else:
            response = client.messages.create(**request)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
        log.error(
            "Could not %s: the API key was not accepted (%s): %s",
            doing,
            error.status_code,
            error.message,
        )
        raise Unreachable from error
    except anthropic.APIStatusError as error:
        log.warning(
            "Could not %s: the API answered %s: %s",
            doing,
            error.status_code,
            error.message,
        )
        raise Unreachable from error
    except anthropic.APIConnectionError as error:
        log.warning("Could not %s: could not reach the API: %s", doing, error)
        raise Unreachable from error
    for served, usage in attempts(response, model):
        budget.record(served, usage, translating)
    return response


def attempts(response: Any, requested: str) -> list[tuple[str, Usage]]:
    """Each attempt a response was billed for, with the model that made it. When a
    refused request fell back, its usage lists every attempt, each billed at its own
    model's rates (one declined before any output may not really be billed: counting
    it anyway errs on the side of spending less); otherwise there was one. A model
    whose rates are not known is priced as the one asked for. Web searches are
    counted once, for the whole response, with its last attempt."""
    listed = [
        entry
        for entry in getattr(response.usage, "iterations", None) or []
        if entry.type in ("message", "fallback_message")
    ]
    if listed:
        made = [
            (entry.model or requested, replace(Usage.from_api(entry), web_searches=0))
            for entry in listed
        ]
        searches = Usage.from_api(response.usage).web_searches
        last_model, last_usage = made[-1]
        made[-1] = (last_model, replace(last_usage, web_searches=searches))
    else:
        made = [(getattr(response, "model", requested), Usage.from_api(response.usage))]
    priced = []
    for model, usage in made:
        if model not in RATES:
            log.info("Answered by %s; priced at %s rates.", model, requested)
            model = requested
        priced.append((model, usage))
    return priced
