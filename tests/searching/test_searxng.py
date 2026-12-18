"""Searching with SearXNG, faked: these tests never reach a real search service."""

import http.client
import json
import urllib.error
import urllib.parse

import pytest

from hearth.outbound import USER_AGENT
from hearth.searching import searxng as searxng_module
from hearth.searching.searxng import (
    MAX_RESULTS,
    Result,
    SearchError,
    SearXNG,
    results_in,
)


def answer(*results):
    return json.dumps({"query": "moss", "results": list(results)}).encode()


def test_it_asks_for_json_in_english_with_the_strictest_safe_search(web):
    web.replies.append(answer())
    SearXNG("http://localhost:8888/").search("moss shady side")
    [(request, timeout)] = web.sent
    address, query = request.full_url.split("?", 1)
    assert address == "http://localhost:8888/search"
    assert urllib.parse.parse_qs(query) == {
        "q": ["moss shady side"],
        "format": ["json"],
        "language": ["en"],
        "safesearch": ["2"],
    }
    assert request.get_header("User-agent") == USER_AGENT
    assert timeout == searxng_module.TIMEOUT_SECONDS


def test_what_it_comes_up_with_is_kept_in_order(web):
    web.replies.append(
        answer(
            {"url": "https://a.org/moss", "title": "Moss \n facts", "content": "Damp."},
            {"url": "https://b.org/", "engine": "x"},
        )
    )
    assert SearXNG("http://localhost:8888").search("moss") == [
        Result("https://a.org/moss", "Moss facts", "Damp."),
        Result("https://b.org/", "", ""),
    ]


def test_only_web_pages_are_kept_each_once_and_only_so_many():
    raw = [
        {"url": "https://a.org/"},
        {"url": "https://a.org/"},
        {"url": "ftp://files.org/moss"},
        {"url": "javascript:alert(1)"},
        # As one engine gives its links, with no site in them.
        {"url": "http:///go/v1/AbQ6y56VHQ"},
        {"title": "no address"},
        "not a result",
        *({"url": f"http://c.org/{n}"} for n in range(MAX_RESULTS + 3)),
    ]
    results = results_in({"results": raw})
    assert [result.url for result in results] == [
        "https://a.org/",
        *(f"http://c.org/{n}" for n in range(MAX_RESULTS - 1)),
    ]


@pytest.mark.parametrize("data", [{}, {"results": "none"}, [], None])
def test_an_answer_without_results_is_a_search_error(data):
    with pytest.raises(SearchError, match="no results"):
        results_in(data)


@pytest.mark.parametrize(
    "failure",
    [
        # What it answers while its JSON format is not turned on.
        urllib.error.HTTPError("http://x", 403, "Forbidden", None, None),
        urllib.error.URLError("connection refused"),
        TimeoutError("timed out"),
        b"<html>not json</html>",
        http.client.IncompleteRead(b'{"results": '),
    ],
)
def test_a_search_service_failing_is_a_search_error(web, failure):
    # Twice, for a failure that is asked again.
    web.replies += [failure, failure]
    with pytest.raises(SearchError):
        SearXNG("http://localhost:8888").search("moss")
