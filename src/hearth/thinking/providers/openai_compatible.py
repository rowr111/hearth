"""Models behind an OpenAI-style API (Chat Completions): OpenAI itself, Gemini at
Google's compatible address, and models run on one's own machine (LM Studio,
llama.cpp, vLLM, Ollama and others).

Untested against a real server: written from the openai SDK (3.60) and the servers'
own documents, and checked only with a fake client (see its tests). Try it with a
short run before relying on it.

A request goes out as chat messages, the system prompt and then the prompt, with any
picture before it, as a data URL (a model that cannot see one answers with an
error). A schema
asks for JSON in exactly that shape (`response_format`, strict), how much effort to
spend goes as `reasoning_effort` where the server takes it, and the fields a server
takes beyond the usual ones (such as one turning a model's thinking off) go with
every request, as models/models.toml lists them. Nothing is cached on request: a
server that keeps a repeated start of a prompt does so itself, and says how much of
it was read back, which is billed at the cache price.

A model's thinking counts toward how long its answer may be, so the answer's room
is THINKING_ROOM more than the request asks for.

Reading the answer: a model that thinks before answering may leave its thinking in
the text, up to a </think>; that is taken out, and so are the code fences small
models often put around JSON. An answer that ran out of room was cut short; one the
model refused, or the server's content filter stopped, was refused. It cannot search
the web, so the old terminal stays quiet with it (see looking). If the model cannot
be reached, or answers with an error, nothing is paid and Unreachable is raised. One
that may pass by itself, no connection or the server busy, is asked once more first
(see outbound).
"""

import base64
import logging
import re
from collections.abc import Mapping
from functools import partial
from typing import Any

import openai

from hearth.outbound import busy, try_again_once
from hearth.thinking.budget import Usage
from hearth.thinking.providers.request import (
    THINKING_ROOM,
    Answer,
    Bill,
    Request,
    Stopped,
    Unreachable,
)

log = logging.getLogger(__name__)

# How the server says an answer ended, in plain terms; anything else cut it short.
STOPPED: dict[str, Stopped] = {"stop": "done", "content_filter": "refused"}
# Where a model's thinking, left in its answer, ends.
THINKING_ENDS = "</think>"
# JSON in code fences, as ```json ... ``` or ``` ... ```.
FENCED = re.compile(r"^```[a-z]*\s*(.*?)\s*```$", re.DOTALL)


class OpenAICompatibleProvider:
    """Models behind an OpenAI-style API, through an openai client (which holds the
    address, the key, and how long to wait and how often to try again), with its
    big model for writing and its small one for the rest (see models). `effort`
    says whether to send how much effort to spend, `length` what the server calls
    the most an answer may be, and `extra` the fields it takes with every request
    beyond the usual ones."""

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
        response = self._create(params, doing)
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

    def _create(self, params: dict[str, Any], doing: str) -> Any:
        try:
            return try_again_once(
                partial(self.client.chat.completions.create, **params),
                may_pass,
                "the server",
            )
        except (
            openai.AuthenticationError,
            openai.PermissionDeniedError,
        ) as error:
            log.error(
                "Could not %s: the key was not accepted (%s): %s",
                doing,
                error.status_code,
                error.message,
            )
            raise Unreachable from error
        except openai.APIStatusError as error:
            log.warning(
                "Could not %s: the server answered %s: %s",
                doing,
                error.status_code,
                error.message,
            )
            raise Unreachable from error
        except openai.APIConnectionError as error:
            log.warning("Could not %s: could not reach the server: %s", doing, error)
            raise Unreachable from error


def may_pass(error: Exception) -> bool:
    """Whether the server failing so may pass by itself: no connection (but not a
    wait that ran out), or the server busy for now."""
    if isinstance(error, openai.APIStatusError):
        return busy(error.status_code)
    return isinstance(error, openai.APIConnectionError) and not isinstance(
        error, openai.APITimeoutError
    )


def openai_request(
    request: Request, effort: bool, length: str, extra: Mapping[str, Any]
) -> dict[str, Any]:
    """A request as an OpenAI-style API takes it."""
    content: str | list[dict[str, Any]] = request.prompt
    if request.image is not None:
        picture = base64.b64encode(request.image.data).decode("ascii")
        address = f"data:{request.image.kind};base64,{picture}"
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
