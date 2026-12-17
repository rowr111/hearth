"""Searching the web with SearXNG, a search service the owner runs, asked for JSON
in English with safe search at its strictest, as the town is all-ages. Its address
is the owner's own, so it is not checked as a page's is.
"""

import urllib.parse
from dataclasses import dataclass
from typing import Any, Protocol

from hearth.outbound import get_json
from hearth.words import one_line

TIMEOUT_SECONDS = 10
# Strict: SearXNG's safe search goes 0 (none), 1 (moderate), 2 (strict).
SAFE_SEARCH = 2
LANGUAGE = "en"
# The most results kept from one search, best first.
MAX_RESULTS = 8


class SearchError(Exception):
    """The search service could not be reached, or did not answer as it should."""


@dataclass(frozen=True, slots=True)
class Result:
    """One page a search came up with; its title or snippet may be empty."""

    url: str
    title: str
    snippet: str


class Search(Protocol):
    def search(self, words: str) -> list[Result]:
        """What searching for `words` comes up with, best first; raises SearchError."""
        ...


class SearXNG:
    """A SearXNG at `address` (such as http://localhost:8888)."""

    def __init__(self, address: str) -> None:
        self.address = address.rstrip("/")

    def search(self, words: str) -> list[Result]:
        query = urllib.parse.urlencode(
            {
                "q": words,
                "format": "json",
                "language": LANGUAGE,
                "safesearch": SAFE_SEARCH,
            }
        )
        # 403 is what it answers while the JSON format is not turned on.
        data = get_json(
            f"{self.address}/search?{query}", SearchError, "SearXNG", TIMEOUT_SECONDS
        )
        return results_in(data)


def results_in(data: Any) -> list[Result]:
    """SearXNG's results, best first: at most MAX_RESULTS, each a web address with a
    site, once; raises SearchError if it lists none."""
    raw = data.get("results") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        raise SearchError("SearXNG's answer has no results list")
    results: list[Result] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if not isinstance(url, str) or url in seen:
            continue
        # A link with no site to it cannot be opened (some engines give such links).
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            continue
        seen.add(url)
        results.append(
            Result(url, _text(item.get("title")), _text(item.get("content")))
        )
        if len(results) == MAX_RESULTS:
            break
    return results


def _text(value: object) -> str:
    return one_line(value) if isinstance(value, str) else ""
