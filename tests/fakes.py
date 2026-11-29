"""Fakes the tests share: a model client that never calls the real API, the
answers it gives, a provider that answers as it is told, and a mind that always
makes the same choice; and Claude's own models and every model's prices, as
models/models.toml lists them."""

from types import SimpleNamespace
from typing import Any

from hearth.thinking.budget import Usage
from hearth.thinking.mind import Decision
from hearth.thinking.models import load_models
from hearth.thinking.providers.claude import ClaudeProvider
from hearth.thinking.providers.request import Answer, Bill, Request

MODELS = load_models()
CLAUDE = MODELS.choose("claude")
WRITING_MODEL, ROUTINE_MODEL = CLAUDE.writing, CLAUDE.routine
PRICES = MODELS.prices(CLAUDE)


class FakeEndpoint:
    """One of the client's ways to send a request: it keeps every request sent
    through it, and answers each with the next of the replies it shares with the
    client's other way, raising it if it is an exception."""

    def __init__(self, replies: list[Any]) -> None:
        self.replies = replies
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeClient:
    """A model client answering with `replies`, in order, however it is asked:
    through `messages`, as most calls are, or `beta.messages`, as the big model's
    are (see providers.claude)."""

    def __init__(self, *replies: Any) -> None:
        shared = list(replies)
        self.messages = FakeEndpoint(shared)
        self.beta = SimpleNamespace(messages=FakeEndpoint(shared))


def usage(input_tokens: int = 1000, output_tokens: int = 200, **more: Any) -> Any:
    """What an answer used: tokens in and out, none from or into the cache, and
    anything else in `more` (iterations, server_tool_use)."""
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
        **more,
    )


def reply(
    text: str = "Hello.",
    model: str | None = None,
    stop_reason: str = "end_turn",
    thinking: bool = True,
    **used: Any,
) -> Any:
    """An answer: `text`, after a thinking block as the models give one unless not
    `thinking`, how it stopped, and what it used (see usage); from `model`, if it
    says which."""
    content = [SimpleNamespace(type="text", text=text)]
    if thinking:
        content.insert(0, SimpleNamespace(type="thinking", thinking=""))
    answer = SimpleNamespace(
        content=content, stop_reason=stop_reason, usage=usage(**used)
    )
    if model is not None:
        answer.model = model
    return answer


def claude(client: Any) -> ClaudeProvider:
    """Claude, with its own models, through `client` (a FakeClient)."""
    return ClaudeProvider(client, WRITING_MODEL, ROUTINE_MODEL)


class FakeProvider:
    """A provider answering with `answers`, in order, raising any that is an
    exception; it keeps every request sent, and bills each of `billed` (a model and
    what it used) before each answer. Its models are Claude's, whose prices are
    known."""

    writing_model = WRITING_MODEL
    routine_model = ROUTINE_MODEL
    can_look_up = False

    def __init__(self, *answers: Any, billed: tuple[tuple[str, Usage], ...] = ()):
        self.answers = list(answers)
        self.billed = billed
        self.requests: list[Request] = []

    def send(self, request: Request, doing: str, bill: Bill) -> Answer:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        for model, usage in self.billed:
            bill(model, usage)
        return answer


class Choose:
    """A mind that always chooses `label`."""

    def __init__(self, label: str) -> None:
        self.label = label

    def decide(self, world: Any, needs: Any) -> Decision:
        return Decision(consider="", moves=(self.label,), because="")
