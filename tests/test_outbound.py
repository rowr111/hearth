"""Asking the world outside for what an address answers with, faked: these tests
never reach the network. The weather's, the search's and the books' own tests try
the ways an answer can fail."""

import io

import pytest

from hearth import outbound
from hearth.outbound import USER_AGENT, get, get_json


class AskError(Exception):
    pass


@pytest.fixture
def answers(monkeypatch):
    """Every request sent, with its time limit, and the answers to give, in order."""
    sent, replies = [], []

    def urlopen(request, timeout):
        sent.append((request, timeout))
        return io.BytesIO(replies.pop(0))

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
