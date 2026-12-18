"""What a model job asks a model (a Request), and what comes back (an Answer),
whichever provider answers. Each attempt billed is told to the caller at once,
so it counts even if a later part of the call fails.
"""

from base64 import b64encode
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from hearth.thinking.budget import Usage

# How much effort to spend on an answer.
type Effort = Literal["low", "medium", "high"]
# How an answer ended: in full, refused, or cut short (for any other reason).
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
    """A picture to look at, before the prompt: its bytes, and their kind
    ("image/webp"). A model that cannot see one answers with an error."""

    data: bytes
    kind: str

    def base64(self) -> str:
        return b64encode(self.data).decode("ascii")


@dataclass(frozen=True, slots=True)
class Request:
    """`repeated`: the system prompt comes again unchanged, for a provider that can
    keep it between calls; `schema` is the JSON the answer must follow."""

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
    """`reason` is the provider's own word for how it stopped. For a look-up, `text`
    is only what it said after its last search or page, and `read` the pages it
    opened or cited."""

    text: str
    stopped: Stopped
    reason: str
    read: tuple[Page, ...] = ()
    found: tuple[Page, ...] = ()
    searches: int = 0
    pages: int = 0


class Provider(Protocol):
    """A way to reach models: a big one for writing, a small one for routine work, and
    whether it can look things up on the web while answering."""

    writing_model: str
    routine_model: str
    can_look_up: bool

    def send(self, request: Request, doing: str, bill: Bill) -> Answer:
        """The answer, however it ended; `bill` is told each attempt billed, and `doing`
        ("write") is for the log. Raises Unreachable if no answer could be had."""
        ...
