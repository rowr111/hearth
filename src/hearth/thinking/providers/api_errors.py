"""How a provider calls its API's library: once more if the call fails in a way that
may pass by itself, and logged, as Unreachable, if it still fails."""

import logging
from collections.abc import Callable
from dataclasses import dataclass

from hearth.outbound import busy, try_again_once
from hearth.thinking.providers.request import Unreachable

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ApiErrors:
    """The errors an API's library raises, and what the log calls the service ("the
    API"): `refused` for a key not accepted, `answered` for any error status,
    `unreached` for no connection, and `timed_out` for a wait that ran out."""

    service: str
    refused: tuple[type[Exception], ...]
    answered: type[Exception]
    unreached: type[Exception]
    timed_out: type[Exception]

    def call[T](self, attempt: Callable[[], T], doing: str) -> T:
        """What `attempt` returns. `doing` says what the call was for, in the log
        ("write"). Raises Unreachable if it fails, even when asked again."""
        try:
            return try_again_once(attempt, self.may_pass, self.service)
        except self.refused as error:
            log.error(
                "Could not %s: %s did not accept the key (%s): %s",
                doing,
                self.service,
                error.status_code,
                error.message,
            )
            raise Unreachable from error
        except self.answered as error:
            log.warning(
                "Could not %s: %s answered %s: %s",
                doing,
                self.service,
                error.status_code,
                error.message,
            )
            raise Unreachable from error
        except self.unreached as error:
            log.warning(
                "Could not %s: could not reach %s: %s", doing, self.service, error
            )
            raise Unreachable from error

    def may_pass(self, error: Exception) -> bool:
        """Whether failing so may pass by itself: no connection (but not a wait that
        ran out), or the service busy for now."""
        if isinstance(error, self.answered):
            return busy(error.status_code)
        return isinstance(error, self.unreached) and not isinstance(
            error, self.timed_out
        )
