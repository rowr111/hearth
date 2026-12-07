"""Claude, through Anthropic's API: the first provider.

A request goes out as Anthropic's own: a system prompt that comes again unchanged is
kept in Anthropic's cache for an hour, the effort and any JSON schema go in its
output settings, a look-up gets its web search and web fetch tools, with their
limits, and a picture goes before the prompt, as an image. The models think before
answering when they choose to, so the answer's room is THINKING_ROOM more than the
request asks for. A request to the big model that it refuses is re-run on
Anthropic's own fallback model within the same call, instead of simply stopping.
When searching runs long, the API pauses the turn, and it is carried on.

Every attempt a response was billed for is told to the caller, at its own model's
rates (see attempts). If the model cannot be reached, or answers with an error,
nothing is paid and Unreachable is raised. One that may pass by itself, no
connection or the API busy, is asked once more first (see outbound).
"""

import base64
import logging
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from typing import Any

import anthropic

from hearth.outbound import busy, try_again_once
from hearth.thinking.budget import Usage
from hearth.thinking.providers.request import (
    THINKING_ROOM,
    Answer,
    Bill,
    LookUp,
    Page,
    Request,
    Stopped,
    Unreachable,
)

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# How long a repeated system prompt is kept in Anthropic's cache.
CACHED = {"type": "ephemeral", "ttl": "1h"}
# When its searching runs long, the API pauses the turn; it is carried on at most this
# many times.
MAX_CONTINUATIONS = 2
# How Anthropic says an answer ended, in plain terms; anything else cut it short.
STOPPED: dict[str, Stopped] = {"end_turn": "done", "refusal": "refused"}


def search_tool(look_up: LookUp) -> dict[str, Any]:
    """The basic version of the web search tool: the small model calls it directly,
    and each search counts against its own limit."""
    return {
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": look_up.searches,
    }


def fetch_tool(look_up: LookUp) -> dict[str, Any]:
    """The basic version of the web fetch tool: each page counts against its own
    limit, and is cut to the most a page may be."""
    return {
        "type": "web_fetch_20250910",
        "name": "web_fetch",
        "max_uses": look_up.pages,
        "max_content_tokens": look_up.page_tokens,
    }


class ClaudeProvider:
    """Claude, through an Anthropic client (which holds the key, and how long to
    wait and how often to try again), with its big model for writing and its small
    one for the rest (see models). It searches the web and reads pages itself, with
    Anthropic's tools."""

    can_look_up = True

    def __init__(
        self, client: anthropic.Anthropic, writing_model: str, routine_model: str
    ) -> None:
        self.client = client
        self.writing_model = writing_model
        self.routine_model = routine_model

    def send(self, request: Request, doing: str, bill: Bill) -> Answer:
        params = anthropic_request(request)
        question = params["messages"][0]
        content: list[Any] = []
        responses = []
        for _ in range(1 + (MAX_CONTINUATIONS if request.look_up else 0)):
            response = self._create(params, doing)
            for served, usage in attempts(response, request.model):
                bill(served, usage)
            responses.append(response)
            content += response.content
            if response.stop_reason != "pause_turn":
                break
            # A paused turn is carried on by sending back all it has said so far,
            # just as it was.
            paused = {"role": "assistant", "content": list(content)}
            params = {**params, "messages": [question, paused]}
        reason = responses[-1].stop_reason
        read, found = pages_in(content)
        return Answer(
            text=answer_text(content),
            stopped=STOPPED.get(reason, "cut short"),
            reason=reason,
            read=read,
            found=found,
            searches=sum(usage_of(r.usage).web_searches for r in responses),
            pages=sum(_pages_read(r.usage) for r in responses),
        )

    def _create(self, params: dict[str, Any], doing: str) -> Any:
        try:
            return try_again_once(partial(self._post, params), may_pass, "the API")
        except (
            anthropic.AuthenticationError,
            anthropic.PermissionDeniedError,
        ) as error:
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

    def _post(self, params: dict[str, Any]) -> Any:
        """One try at a call."""
        if params["model"] == self.writing_model:
            # Anthropic's own fallback: a refused request is re-run on another
            # model within the same call, with the same answer shape, instead of
            # simply stopping.
            return self.client.beta.messages.create(
                **params, betas=[FALLBACK_BETA], fallbacks="default"
            )
        return self.client.messages.create(**params)


def may_pass(error: Exception) -> bool:
    """Whether the API failing so may pass by itself: no connection (but not a wait
    that ran out), or the API busy for now."""
    if isinstance(error, anthropic.APIStatusError):
        return busy(error.status_code)
    return isinstance(error, anthropic.APIConnectionError) and not isinstance(
        error, anthropic.APITimeoutError
    )


def anthropic_request(request: Request) -> dict[str, Any]:
    """A request as Anthropic's API takes it."""
    system: str | list[dict[str, Any]] = request.system
    if request.repeated:
        system = [{"type": "text", "text": request.system, "cache_control": CACHED}]
    output: dict[str, Any] = {"effort": request.effort}
    if request.schema is not None:
        output["format"] = {"type": "json_schema", "schema": dict(request.schema)}
    content: str | list[dict[str, Any]] = request.prompt
    if request.image is not None:
        picture = base64.b64encode(request.image.data).decode("ascii")
        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": request.image.kind,
                    "data": picture,
                },
            },
            {"type": "text", "text": request.prompt},
        ]
    params: dict[str, Any] = {
        "model": request.model,
        "max_tokens": request.max_tokens + THINKING_ROOM,
        "system": system,
        "messages": [{"role": "user", "content": content}],
        "output_config": output,
    }
    if request.look_up is not None:
        params["tools"] = [search_tool(request.look_up), fetch_tool(request.look_up)]
    return params


def attempts(response: Any, requested: str) -> list[tuple[str, Usage]]:
    """Each attempt a response was billed for, with the model that made it. When a
    refused request fell back, its usage lists every attempt, each billed at its own
    model's rates (one declined before any output may not really be billed: counting
    it anyway errs on the side of spending less); otherwise there was one. A model
    whose rates are not known is priced as the one asked for (see calls). Web
    searches are counted once, for the whole response, with its last attempt."""
    listed = [
        entry
        for entry in getattr(response.usage, "iterations", None) or []
        if entry.type in ("message", "fallback_message")
    ]
    if listed:
        made = [
            (entry.model or requested, replace(usage_of(entry), web_searches=0))
            for entry in listed
        ]
        searches = usage_of(response.usage).web_searches
        last_model, last_usage = made[-1]
        made[-1] = (last_model, replace(last_usage, web_searches=searches))
        return made
    return [(getattr(response, "model", requested), usage_of(response.usage))]


def usage_of(usage: Any) -> Usage:
    """The token counts, and web searches, from an API response's `usage`."""
    server_tools = getattr(usage, "server_tool_use", None)
    return Usage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", None) or 0,
        cache_write_tokens=getattr(usage, "cache_creation_input_tokens", None) or 0,
        web_searches=getattr(server_tools, "web_search_requests", None) or 0,
    )


def answer_text(content: Sequence[Any]) -> str:
    """The answer: what it said after the last thing it searched or read, so what it
    said along the way ("I'll search for that") is left out."""
    last_tool = max(
        (index for index, block in enumerate(content) if _is_tool(block)), default=-1
    )
    return "".join(
        block.text for block in content[last_tool + 1 :] if block.type == "text"
    )


def pages_in(content: Sequence[Any]) -> tuple[tuple[Page, ...], tuple[Page, ...]]:
    """The pages it read (opened, or cited from its searches), and what its searches
    came up with, each in order."""
    read: list[Page] = []
    found: list[Page] = []
    for block in content:
        if block.type == "web_fetch_tool_result":
            fetched = block.content
            if getattr(fetched, "type", None) == "web_fetch_result":
                document = getattr(fetched, "content", None)
                read.append(Page(getattr(document, "title", None), fetched.url))
        elif block.type == "web_search_tool_result":
            # An error comes as one object instead of a list of results.
            if isinstance(block.content, list):
                found += [
                    Page(result.title, result.url)
                    for result in block.content
                    if getattr(result, "type", None) == "web_search_result"
                ]
        elif block.type == "text":
            for citation in getattr(block, "citations", None) or []:
                if citation.type == "web_search_result_location":
                    read.append(Page(citation.title, citation.url))
    return tuple(read), tuple(found)


def _is_tool(block: Any) -> bool:
    return block.type == "server_tool_use" or block.type.endswith("_tool_result")


def _pages_read(usage: Any) -> int:
    server_tools = getattr(usage, "server_tool_use", None)
    return getattr(server_tools, "web_fetch_requests", None) or 0
