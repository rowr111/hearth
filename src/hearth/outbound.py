"""What hearth says about itself whenever it asks anything of the world outside: of
the weather service, the search service, or a page on the web; and asking for what
an address answers with (get, get_json), as the weather, the search and the books'
fetching do."""

import http.client
import json
import urllib.error
import urllib.request
from typing import Any

# A plain name for this program, and nothing about who runs it.
USER_AGENT = "hearth (a personal project)"


def get(
    url: str,
    error: type[Exception],
    service: str,
    timeout: float,
    most: int | None = None,
) -> bytes:
    """What `url` answers with. Raises `error` if `service` ("Open-Meteo") answers
    with an error, cannot be reached, or cuts its answer short; or, with `most`
    given, if the answer runs over `most` bytes."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            data = answer.read() if most is None else answer.read(most + 1)
    except urllib.error.HTTPError as problem:
        raise error(f"{service} answered {problem.code}") from problem
    # A reply cut short or garbled raises http.client's own errors, which are
    # not OSErrors.
    except (OSError, http.client.HTTPException) as problem:
        raise error(f"could not reach {service}: {problem}") from problem
    if most is not None and len(data) > most:
        raise error(f"{service} answered with over {most:,} bytes")
    return data


def get_json(url: str, error: type[Exception], service: str, timeout: float) -> Any:
    """What `url` answers with, read as JSON. Raises `error` as get does, or if the
    answer is not JSON."""
    data = get(url, error, service, timeout)
    try:
        return json.loads(data)
    except ValueError as problem:
        raise error(f"{service} did not answer in JSON: {problem}") from problem
