"""What a model job asks a model, and what comes back, whichever provider answers.

A job builds a Request: the model, the system prompt (and whether it comes again
unchanged call after call, so a provider that can keep it between calls should), the
one prompt, how long the answer may be (the provider adds THINKING_ROOM for any
thinking first), how much effort to spend on it, and, when
the job needs them, a JSON schema the answer must follow, limits for looking things
up on the web while answering, and a picture to look at, with its kind, which goes
before the prompt (a model that cannot see one answers with an error, as Unreachable
says).
The provider sends it its own way and gives
back an Answer: the text, how it stopped, and, for a look-up, the pages it read or
found and how many searches and pages it took.

Each attempt a provider is billed for is told to the caller as soon as it is known,
with the model that made it (see calls), so it is counted even if a later part of
the same call fails. A model that cannot be reached, or answers with an error,
raises Unreachable: nothing was paid.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from hearth.thinking.budget import Usage

# How much effort to spend on an answer.
type Effort = Literal["low", "medium", "high"]
# How an answer ended: in full, refused, or cut short (out of room, or for any
# other reason the provider gives).
type Stopped = Literal["done", "refused", "cut short"]
# Told each attempt a call was billed for: the model that made it, and what it used.
type Bill = Callable[[str, Usage], None]
# A model may think before it answers, and its thinking counts toward how long the
# answer may be, so a provider gives it this much more room than the job asks for.
THINKING_ROOM = 4096


class Unreachable(Exception):
    """The model could not be reached, or answered with an error: nothing was paid."""


@dataclass(frozen=True, slots=True)
class LookUp:
    """Looking things up on the web while answering: at most `searches` searches,
    and `pages` pages read, each cut to `page_tokens`."""

    searches: int
    pages: int
    page_tokens: int


@dataclass(frozen=True, slots=True)
class Picture:
    """A picture to look at: its bytes, and their kind ("image/webp")."""

    data: bytes
    kind: str


@dataclass(frozen=True, slots=True)
class Request:
    """`repeated` says the system prompt comes again unchanged call after call, so
    a provider that can keep it between calls should. `schema` is the JSON schema
    the answer must follow, if any, `look_up` the limits for looking things up on
    the web while answering, if it may, and `image` a picture to look at with the
    prompt, if any."""

    model: str
    system: str
    prompt: str
    max_tokens: int
    effort: Effort
    schema: Mapping[str, Any] | None = None
    repeated: bool = False
    look_up: LookUp | None = None
    image: Picture | None = None


@dataclass(frozen=True, slots=True)
class Page:
    """A page on the web, and its title, if it has one."""

    title: str | None
    url: str


@dataclass(frozen=True, slots=True)
class Answer:
    """`text` is what it said; for a look-up, what it said after its last search or
    page read, so what it said along the way ("I'll search for that") is left out.
    `stopped` is how it ended, and `reason` the provider's own word for it, for the
    log. For a look-up, `read` are the pages it opened or cited, `found` what its
    searches came up with, in order, and `searches` and `pages` how many it made
    and read."""

    text: str
    stopped: Stopped
    reason: str
    read: tuple[Page, ...] = ()
    found: tuple[Page, ...] = ()
    searches: int = 0
    pages: int = 0


class Provider(Protocol):
    """A way to reach models: its big model, for writing, and its small one, for
    choices and the other routine work; and whether it can look things up on the
    web while answering (see LookUp)."""

    writing_model: str
    routine_model: str
    can_look_up: bool

    def send(self, request: Request, doing: str, bill: Bill) -> Answer:
        """Send `request` and read back the answer, however it ended, telling
        `bill` each attempt it was billed for. `doing` says what the call was for,
        in the log ("write", "reflect"). Raises Unreachable if the model could not
        be reached or answered with an error."""
        ...
