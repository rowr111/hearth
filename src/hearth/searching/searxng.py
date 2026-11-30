"""Searching the web with SearXNG, a search service the owner runs (see the README).

hearth asks it for JSON, as its search API allows once the owner has turned that
format on: the words to search for, in English, with safe search at its strictest,
so what comes back suits an all-ages town as far as the engines can tell. It answers
with what the engines it asked came up with, best first: each a page's address, its
title and a snippet of it. Its address is the owner's own (see config), usually on
the same machine, so it is not checked as a page's is (see opening).
"""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from hearth.outbound import USER_AGENT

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
    """One page a search came up with: its address, its title and a snippet of it,
    either of which may be empty."""

    url: str
    title: str
    snippet: str


class Search(Protocol):
    def search(self, words: str) -> list[Result]:
        """What searching for `words` comes up with, best first. Raises
        SearchError if the search service cannot answer."""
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
        request = urllib.request.Request(
            f"{self.address}/search?{query}", headers={"User-Agent": USER_AGENT}
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            # 403 is what it answers while the JSON format is not turned on.
            raise SearchError(f"SearXNG answered {error.code}") from error
        # A reply cut short or garbled raises http.client's own errors, which are
        # not OSErrors.
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise SearchError(f"could not reach SearXNG: {error}") from error
        return results_in(data)


def results_in(data: Any) -> list[Result]:
    """The results in SearXNG's answer, best first, each with an http or https
    address that names a site, at most MAX_RESULTS and each address once. Raises
    SearchError if the answer has no list of results."""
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
    return " ".join(value.split()) if isinstance(value, str) else ""
