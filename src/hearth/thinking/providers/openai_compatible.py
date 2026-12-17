"""Models behind an OpenAI-style API (Chat Completions): OpenAI itself, Gemini at
Google's compatible address, and models run on one's own machine (LM Studio,
llama.cpp, vLLM, Ollama and others). Not yet tried against a real server: checked
only with a fake client.

A picture goes before the prompt as a data URL, a schema asks for strict JSON, and
the fields a server takes beyond the usual ones go with every request (see
models/models.toml). A server that keeps a repeated start of a prompt does so by
itself, and what it reads back is billed at the cache price. Thinking left in an
answer, up to a </think>, is taken out, and so are code fences around JSON. It
cannot search the web.
"""

import re
from collections.abc import Mapping
from functools import partial
from typing import Any

import openai

from hearth.thinking.budget import Usage
from hearth.thinking.providers.api_errors import ApiErrors
from hearth.thinking.providers.request import (
    THINKING_ROOM,
    Answer,
    Bill,
    Request,
    Stopped,
)

# How the server says an answer ended, in plain terms; anything else cut it short.
STOPPED: dict[str, Stopped] = {"stop": "done", "content_filter": "refused"}
# Where a model's thinking, left in its answer, ends.
THINKING_ENDS = "</think>"
# JSON in code fences, as ```json ... ``` or ``` ... ```.
FENCED = re.compile(r"^```[a-z]*\s*(.*?)\s*```$", re.DOTALL)
# The errors openai's library raises.
ERRORS = ApiErrors(
    service="the server",
    refused=(openai.AuthenticationError, openai.PermissionDeniedError),
    answered=openai.APIStatusError,
    unreached=openai.APIConnectionError,
    timed_out=openai.APITimeoutError,
)


class OpenAICompatibleProvider:
    """Models through an openai client. `effort` says whether to send how much
    effort to spend, `length` what the server calls the most an answer may be, and
    `extra` the fields it takes with every request beyond the usual ones."""

    can_look_up = False

    def __init__(
        self,
        client: openai.OpenAI,
        writing_model: str,
        routine_model: str,
        effort: bool = True,
        length: str = "max_completion_tokens",
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        self.client = client
        self.writing_model = writing_model
        self.routine_model = routine_model
        self.effort = effort
        self.length = length
        self.extra = dict(extra or {})

    def send(self, request: Request, doing: str, bill: Bill) -> Answer:
        if request.look_up is not None:
            raise ValueError("This provider cannot look things up on the web.")
        params = openai_request(request, self.effort, self.length, self.extra)
        response = ERRORS.call(
            partial(self.client.chat.completions.create, **params), doing
        )
        # A server that says nothing of what it used is still counted, as a call.
        used = usage_of(response.usage) if response.usage else Usage(0, 0)
        bill(getattr(response, "model", None) or request.model, used)
        choice = response.choices[0]
        reason = choice.finish_reason or ""
        if getattr(choice.message, "refusal", None):
            return Answer("", "refused", "refusal")
        text = answer_text(
            choice.message.content or "", json=request.schema is not None
        )
        return Answer(text, STOPPED.get(reason, "cut short"), reason)


def openai_request(
    request: Request, effort: bool, length: str, extra: Mapping[str, Any]
) -> dict[str, Any]:
    """A request as an OpenAI-style API takes it."""
    content: str | list[dict[str, Any]] = request.prompt
    if request.image is not None:
        address = f"data:{request.image.kind};base64,{request.image.base64()}"
        content = [
            {"type": "image_url", "image_url": {"url": address}},
            {"type": "text", "text": request.prompt},
        ]
    params: dict[str, Any] = {
        "model": request.model,
        "messages": [
            {"role": "system", "content": request.system},
            {"role": "user", "content": content},
        ],
        length: request.max_tokens + THINKING_ROOM,
    }
    if effort:
        params["reasoning_effort"] = request.effort
    if request.schema is not None:
        params["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "answer",
                "schema": dict(request.schema),
                "strict": True,
            },
        }
    if extra:
        params["extra_body"] = dict(extra)
    return params


def usage_of(usage: Any) -> Usage:
    """What a call used, from a response's `usage`: the prompt's tokens count the
    ones read back from the server's cache, which are billed apart."""
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", None) or 0
    return Usage(
        input_tokens=max(0, usage.prompt_tokens - cached),
        output_tokens=usage.completion_tokens,
        cache_read_tokens=cached,
    )


def answer_text(content: str, json: bool = False) -> str:
    """The answer, without any thinking left before it, and, for JSON, without the
    code fences around it."""
    if THINKING_ENDS in content:
        content = content.rsplit(THINKING_ENDS, 1)[1]
    content = content.strip()
    if json:
        fenced = FENCED.match(content)
        if fenced:
            content = fenced.group(1)
    return content
