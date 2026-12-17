"""What a model job asks a model, and what comes back, whichever provider answers.

A job builds a Request, which the provider sends its own way, giving back an Answer.
Each attempt a provider is billed for is told to the caller as soon as it is known
(see brain), so it counts even if a later part of the same call fails. A model that
cannot be reached, or answers with an error, raises Unreachable: nothing was paid.
"""

from base64 import b64encode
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
    """A picture to look at, before the prompt: its bytes, and their kind
    ("image/webp"). A model that cannot see one answers with an error."""

    data: bytes
    kind: str

    def base64(self) -> str:
        """The picture's bytes as base64 text."""
        return b64encode(self.data).decode("ascii")


@dataclass(frozen=True, slots=True)
class Request:
    """`repeated` says the system prompt comes again unchanged, for a provider that
    can keep it between calls. `schema` is the JSON the answer must follow,
    `look_up` the limits on looking things up, and `image` a picture to look at."""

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
    """`text` is what it said (for a look-up, only after its last search or page).
    `stopped` is how it ended, and `reason` the provider's own word for it. For a
    look-up, `read` are the pages it opened or cited, `found` what its searches
    came up with, and `searches` and `pages` how many it made and read."""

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
