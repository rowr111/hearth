"""Fakes the tests share, none of which reach the network or a real model, and the
town, resident, moment and model prices most tests use."""

import io
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from hearth.resident.identity import CharacterLine, Identity
from hearth.searching.opening import Fetched, OpenError
from hearth.searching.searxng import Result
from hearth.site.web import BuiltApp, load_built_app
from hearth.thinking.budget import Usage
from hearth.thinking.mind import Decision
from hearth.thinking.models import load_models
from hearth.thinking.providers.claude import ClaudeProvider
from hearth.thinking.providers.request import Answer, Bill, Request
from hearth.thinking.screening import Verdict
from hearth.town.moves import Activity
from hearth.town.weather import Weather
from hearth.town.world import ChoreState, load_town

MODELS = load_models()
CLAUDE = MODELS.choose("claude")
WRITING_MODEL, ROUTINE_MODEL = CLAUDE.writing, CLAUDE.routine
PRICES = MODELS.prices(CLAUDE)


@dataclass
class Given:
    """A world's Circumstances as a test gives them; `conditions_now`, `extras_at` and
    `notices_at` are called each time, so a test can count the calls."""

    conditions_now: Callable[[], frozenset[str]] = frozenset
    extras_at: Callable[[str], Sequence[Activity]] = lambda place: ()
    weather_now: Weather | None = None
    chore_states: Mapping[str, ChoreState] = field(default_factory=dict)
    stale_now: frozenset[str] = frozenset()
    enough_now: frozenset[str] = frozenset()
    notices_at: Callable[[str], Sequence[str]] = lambda place: ()

    def conditions(self) -> frozenset[str]:
        return self.conditions_now()

    def extras(self, place: str) -> Sequence[Activity]:
        return self.extras_at(place)

    def weather(self) -> Weather | None:
        return self.weather_now

    def chores(self) -> Mapping[str, ChoreState]:
        return self.chore_states

    def stale(self) -> frozenset[str]:
        return self.stale_now

    def enough(self) -> frozenset[str]:
        return self.enough_now

    def notices(self, place: str) -> Sequence[str]:
        return self.notices_at(place)


class FakeEndpoint:
    """One way the client sends requests: it keeps each, and answers with the next of
    the replies both ways share, raising one that is an exception."""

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
    """A model client answering with `replies` in order, through either endpoint."""

    def __init__(self, *replies: Any) -> None:
        shared = list(replies)
        self.messages = FakeEndpoint(shared)
        self.beta = SimpleNamespace(messages=FakeEndpoint(shared))


def usage(input_tokens: int = 1000, output_tokens: int = 200, **more: Any) -> Any:
    """What an answer used: tokens in and out, no cache, and anything else in `more`."""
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
    """A model's answer of `text`, after a thinking block unless not `thinking`."""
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
    """A provider answering with `answers` in order (raising exceptions), keeping each
    request and billing each of `billed` before each answer; its models are Claude's."""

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


class FakeSearch:
    """A search service giving `results` (or raising them), keeping each search."""

    def __init__(self, results: list[Result] | Exception) -> None:
        self.results = results
        self.searched: list[str] = []

    def search(self, words: str) -> list[Result]:
        self.searched.append(words)
        if isinstance(self.results, Exception):
            raise self.results
        return list(self.results)


def html_page(url: str, html: str) -> Fetched:
    """A page as it came, in HTML, at `url`."""
    return Fetched(url, "text/html", "utf-8", html.encode())


class FakeOpener:
    """Opens `pages` by address, keeping each address asked; others raise OpenError."""

    def __init__(self, pages: dict[str, Fetched | Exception]) -> None:
        self.pages = pages
        self.opened: list[str] = []

    def open(self, url: str) -> Fetched:
        self.opened.append(url)
        page = self.pages.get(url, OpenError(f"no such page: {url}"))
        if isinstance(page, Exception):
            raise page
        return page


class FakeWeb:
    """The web, faked: every request sent, with its time limit, and the replies to
    give, in order: a reply's bytes, or a failure, raised."""

    def __init__(self) -> None:
        self.sent: list[tuple[urllib.request.Request, float]] = []
        self.replies: list[bytes | Exception] = []

    def urlopen(self, request: urllib.request.Request, timeout: float) -> io.BytesIO:
        self.sent.append((request, timeout))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(reply)


PASSES = Verdict(True)


class FakeScreener:
    """Gives every note and painting the same verdict (None: not checkable yet),
    keeping what it was asked to check."""

    def __init__(self, verdict: Verdict | None = PASSES) -> None:
        self.verdict = verdict
        self.checked: list[str] = []
        self.pictures: list[tuple[bytes, str]] = []

    def screen(self, text: str) -> Verdict | None:
        self.checked.append(text)
        return self.verdict

    def screen_picture(self, picture: bytes, title: str) -> Verdict | None:
        self.pictures.append((picture, title))
        return self.verdict


class Choose:
    """A mind that always chooses `label`."""

    def __init__(self, label: str) -> None:
        self.label = label

    def decide(self, world: Any, needs: Any) -> Decision:
        return Decision(consider="", moves=(self.label,), because="")


# The app's page, as small as can be: it only loads its script.
APP_PAGE = b'<!doctype html><script type="module" src="/assets/index-abc.js"></script>'
APP_SCRIPT = b"console.log('hi');"
APP_STYLES = b"body { margin: 0; }"


def built_app(folder: Path) -> BuiltApp:
    """The app as a build leaves it in `folder`, with files hearth does not serve."""
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_bytes(APP_PAGE)
    (folder / "assets" / "index-abc.js").write_bytes(APP_SCRIPT)
    (folder / "assets" / "index-abc.css").write_bytes(APP_STYLES)
    (folder / "assets" / "index-abc.js.map").write_bytes(b"{}")
    (folder / "notes.txt").write_bytes(b"not for serving")
    app = load_built_app(folder)
    assert app is not None
    return app


# A town, its resident and a moment, for the tests that need just one.
TOWN = load_town()
RESIDENT = Identity("Juniper", "raccoon")
# The owner's lines the tests of its character and its thinking give it.
RESIDENT_LINES = (CharacterLine("Juniper mends things."),)
NOW = datetime(2026, 11, 30, 15).astimezone()
