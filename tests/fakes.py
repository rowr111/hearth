"""Fakes the tests share: a model client that never calls the real API, the
answers it gives, a provider that answers as it is told, a mind that always makes
the same choice, a search service and a page opener that never reach the network,
and a screener that gives every note the same verdict; and Claude's own models and
every model's prices, as models/models.toml lists them. And the app as small as a
build could leave it, for the pages it shows; and a town, its resident and a
moment, for the tests that need just one; and a world's circumstances, as given.
"""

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
    """A world's circumstances as a test gives them (see town.world's
    Circumstances): each what is given, or nothing; `conditions_now`, `extras_at`
    and `notices_at` are asked each time, so a test can count the asking."""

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


class FakeSearch:
    """A search service that comes up with `results` (or raises them, if they are
    an exception), keeping every search asked for."""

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
    """Opens the pages in `pages`, by address (raising any that is an exception),
    keeping every address it was asked to open; any other page raises OpenError."""

    def __init__(self, pages: dict[str, Fetched | Exception]) -> None:
        self.pages = pages
        self.opened: list[str] = []

    def open(self, url: str) -> Fetched:
        self.opened.append(url)
        page = self.pages.get(url, OpenError(f"no such page: {url}"))
        if isinstance(page, Exception):
            raise page
        return page


PASSES = Verdict(True)


class FakeScreener:
    """Gives every note, and every painting, it checks the same verdict (None: it
    cannot be checked yet), keeping the text of each note, and the picture and
    title of each painting, it was asked to check."""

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
    """The app as a build leaves it in `folder`, read as hearth reads it: its page,
    a script and a stylesheet, and files of types hearth does not serve."""
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_bytes(APP_PAGE)
    (folder / "assets" / "index-abc.js").write_bytes(APP_SCRIPT)
    (folder / "assets" / "index-abc.css").write_bytes(APP_STYLES)
    (folder / "assets" / "index-abc.js.map").write_bytes(b"{}")
    (folder / "notes.txt").write_bytes(b"not for serving")
    app = load_built_app(folder)
    assert app is not None
    return app


# A town and its resident, at a moment: the resident the tests of its character
# and its thinking use, and what the public view's pages, and what hearth sends the
# front door, are made from.
TOWN = load_town()
RESIDENT = Identity("Juniper", "raccoon")
# The owner's lines the tests of its character and its thinking give it.
RESIDENT_LINES = (CharacterLine("Juniper mends things."),)
NOW = datetime(2026, 11, 30, 15).astimezone()
