"""What hearth says about itself whenever it asks anything of the world outside: of
the weather service, the search service, or a page on the web; and asking for what
an address answers with (get, get_json), as the weather, the search and the books'
fetching do.

And how every request hearth makes, these, the models' and a page's, is tried again
when it fails in a way that may pass by itself, as when the computer has just woken
and the network is not back yet: once, a moment later (try_again_once)."""

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

# A plain name for this program, and nothing about who runs it.
USER_AGENT = "hearth (a personal project)"
# Seconds to wait before trying again a request that failed in a way that may pass
# by itself: long enough for a network that has just come back to be ready. It is
# tried again once only.
TRY_AGAIN_AFTER = 2.0
# A server asking for fewer requests, for now.
TOO_MANY_REQUESTS = 429
# From here up, a server's own errors, often over in a moment.
SERVER_ERRORS = 500


def busy(status: int) -> bool:
    """Whether a server answering `status` is busy or failing for now, and may
    answer if asked again."""
    return status == TOO_MANY_REQUESTS or status >= SERVER_ERRORS


def try_again_once[T](
    attempt: Callable[[], T], passing: Callable[[Exception], bool], service: str
) -> T:
    """What `attempt` returns. If it raises a problem that `passing` says may pass
    by itself (no connection, or a server busy for now), `service` ("Open-Meteo")
    is asked once more after TRY_AGAIN_AFTER seconds, and whatever that raises is
    raised."""
    try:
        return attempt()
    except Exception as problem:
        if not passing(problem):
            raise
        log.info("Asking %s again in %g seconds: %s", service, TRY_AGAIN_AFTER, problem)
    time.sleep(TRY_AGAIN_AFTER)
    return attempt()


def get(
    url: str,
    error: type[Exception],
    service: str,
    timeout: float,
    most: int | None = None,
) -> bytes:
    """What `url` answers with. Raises `error` if `service` ("Open-Meteo") answers
    with an error, cannot be reached, or cuts its answer short; or, with `most`
    given, if the answer runs over `most` bytes. One that may pass by itself is
    asked once more first (see try_again_once)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    def read() -> bytes:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.read() if most is None else answer.read(most + 1)

    try:
        data = try_again_once(read, _may_pass, service)
    except urllib.error.HTTPError as problem:
        raise error(f"{service} answered {problem.code}") from problem
    # A reply cut short or garbled raises http.client's own errors, which are
    # not OSErrors.
    except (OSError, http.client.HTTPException) as problem:
        raise error(f"could not reach {service}: {problem}") from problem
    if most is not None and len(data) > most:
        raise error(f"{service} answered with over {most:,} bytes")
    return data


def _may_pass(problem: Exception) -> bool:
    """Whether what asking an address raised may pass by itself: no connection (but
    not a wait that ran out), or a server busy for now."""
    if isinstance(problem, urllib.error.HTTPError):
        return busy(problem.code)
    if isinstance(problem, urllib.error.URLError):
        return not isinstance(problem.reason, TimeoutError)
    return isinstance(problem, ConnectionError)


def get_json(url: str, error: type[Exception], service: str, timeout: float) -> Any:
    """What `url` answers with, read as JSON. Raises `error` as get does, or if the
    answer is not JSON."""
    data = get(url, error, service, timeout)
    try:
        return json.loads(data)
    except ValueError as problem:
        raise error(f"{service} did not answer in JSON: {problem}") from problem
