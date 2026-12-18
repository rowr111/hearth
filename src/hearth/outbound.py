"""Asking services outside (the weather, a search, a web page) for something, with a
User-Agent that names hearth only, never the owner; a request that fails in a way that
may pass by itself, as just after waking, is tried once more."""

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

USER_AGENT = "hearth (a personal project)"
# Seconds before trying a failed request again, long enough for a network that has
# just come back to be ready.
TRY_AGAIN_AFTER = 2.0
# A server asking for fewer requests, for now.
TOO_MANY_REQUESTS = 429
# From here up, a server's own errors, often over in a moment.
SERVER_ERRORS = 500


def busy(status: int) -> bool:
    """Whether a server answering `status` may answer if asked again."""
    return status == TOO_MANY_REQUESTS or status >= SERVER_ERRORS


def try_again_once[T](
    attempt: Callable[[], T], passing: Callable[[Exception], bool], service: str
) -> T:
    """What `attempt` returns, asking `service` once more after TRY_AGAIN_AFTER seconds
    if it raises what `passing` says may pass by itself."""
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
    """What `url` answers with, tried once more on a problem that may pass. Raises
    `error` on an error answer, no answer, one cut short, or one over `most` bytes."""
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
    """Whether `problem` may pass by itself: no connection (not a timeout), or busy."""
    if isinstance(problem, urllib.error.HTTPError):
        return busy(problem.code)
    if isinstance(problem, urllib.error.URLError):
        return not isinstance(problem.reason, TimeoutError)
    return isinstance(problem, ConnectionError)


def get_json(url: str, error: type[Exception], service: str, timeout: float) -> Any:
    """`url`'s answer read as JSON; raises `error` as get does, or if it is not JSON."""
    data = get(url, error, service, timeout)
    try:
        return json.loads(data)
    except ValueError as problem:
        raise error(f"{service} did not answer in JSON: {problem}") from problem
