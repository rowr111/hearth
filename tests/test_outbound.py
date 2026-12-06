"""Asking the world outside for what an address answers with, faked: these tests
never reach the network. The weather's, the search's and the books' own tests try
the ways an answer can fail. Here, which failures are asked again, and how often."""

import http.client
import io
import logging
import urllib.error

import pytest

from hearth import outbound
from hearth.outbound import USER_AGENT, get, get_json

URL = "https://example.org/"


class AskError(Exception):
    pass


@pytest.fixture
def answers(monkeypatch):
    """Every request sent, with its time limit, and the answers to give, in order:
    an answer, or a failure, raised."""
    sent, replies = [], []

    def urlopen(request, timeout):
        sent.append((request, timeout))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(reply)

    monkeypatch.setattr(outbound.urllib.request, "urlopen", urlopen)
    return sent, replies


def test_it_names_itself_plainly_and_keeps_to_its_time_limit(answers):
    sent, replies = answers
    replies.append(b"moss")
    assert get("https://example.org/", AskError, "Example", 7) == b"moss"
    [(request, timeout)] = sent
    assert request.full_url == "https://example.org/"
    assert request.get_header("User-agent") == USER_AGENT
    assert timeout == 7


def test_an_answer_over_the_most_asked_for_is_refused(answers):
    _, replies = answers
    replies += [b"12345", b"123456"]
    assert get("https://example.org/", AskError, "Example", 7, most=5) == b"12345"
    with pytest.raises(AskError, match="Example answered with over 5 bytes"):
        get("https://example.org/", AskError, "Example", 7, most=5)


def test_json_is_read_and_anything_else_refused(answers):
    _, replies = answers
    replies += [b'{"moss": 1}', b"<html>moss</html>"]
    assert get_json("https://example.org/", AskError, "Example", 7) == {"moss": 1}
    with pytest.raises(AskError, match="Example did not answer in JSON"):
        get_json("https://example.org/", AskError, "Example", 7)


# --- Asking again -------------------------------------------------------------------


def test_no_connection_is_asked_again_and_said_so(answers, caplog):
    sent, replies = answers
    replies += [urllib.error.URLError("no network"), b"moss"]
    with caplog.at_level(logging.INFO, logger="hearth.outbound"):
        assert get(URL, AskError, "Example", 7) == b"moss"
    assert len(sent) == 2
    assert "Asking Example again in 0 seconds: " in caplog.text


def test_it_waits_a_moment_before_asking_again(answers, monkeypatch):
    waited = []
    monkeypatch.setattr(outbound, "TRY_AGAIN_AFTER", 2.0)
    monkeypatch.setattr(outbound.time, "sleep", waited.append)
    _, replies = answers
    replies += [ConnectionResetError("reset"), b"moss"]
    assert get(URL, AskError, "Example", 7) == b"moss"
    assert waited == [2.0]


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.URLError("no network"),
        ConnectionResetError("reset"),
        urllib.error.HTTPError(URL, 503, "Busy", None, None),
        urllib.error.HTTPError(URL, 429, "Too Many Requests", None, None),
    ],
)
def test_what_may_pass_by_itself_is_asked_again_only_once(answers, failure):
    sent, replies = answers
    replies += [failure, failure, b"moss"]
    with pytest.raises(AskError):
        get(URL, AskError, "Example", 7)
    assert len(sent) == 2


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError("timed out"),
        urllib.error.URLError(TimeoutError("timed out")),
        urllib.error.HTTPError(URL, 404, "Not Found", None, None),
        http.client.IncompleteRead(b"mo"),
    ],
)
def test_what_will_not_pass_by_itself_is_not_asked_again(answers, failure):
    sent, replies = answers
    replies += [failure, b"moss"]
    with pytest.raises(AskError):
        get(URL, AskError, "Example", 7)
    assert len(sent) == 1
