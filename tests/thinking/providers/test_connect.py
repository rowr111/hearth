"""Reaching the chosen provider: no call is made here, only the client built."""

from dataclasses import replace

import pytest
from fakes import CLAUDE

from hearth.thinking.providers.claude import ClaudeProvider
from hearth.thinking.providers.connect import connect


def test_claude_is_reached_with_its_key_from_the_setting_named(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    provider = connect(CLAUDE, timeout=12.0, retries=1)
    assert isinstance(provider, ClaudeProvider)
    assert (provider.writing_model, provider.routine_model) == (
        CLAUDE.writing,
        CLAUDE.routine,
    )
    client = provider.client
    assert client.api_key == "sk-test"
    assert (client.timeout, client.max_retries) == (12.0, 1)


def test_another_setting_and_address_can_be_named(monkeypatch):
    monkeypatch.setenv("HEARTH_TEST_KEY", "sk-other")
    settings = replace(CLAUDE, key="HEARTH_TEST_KEY", address="https://example.org")
    client = connect(settings, timeout=5.0, retries=0).client
    assert client.api_key == "sk-other"
    assert str(client.base_url).startswith("https://example.org")


def test_an_api_hearth_cannot_reach_is_refused():
    with pytest.raises(ValueError, match="'smoke'"):
        connect(replace(CLAUDE, api="smoke"), timeout=5.0, retries=0)
