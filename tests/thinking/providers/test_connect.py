"""Reaching the chosen provider: no call is made here, only the client built."""

from dataclasses import replace

import pytest
from fakes import CLAUDE, MODELS

from hearth.thinking.providers.claude import ClaudeProvider
from hearth.thinking.providers.connect import NO_KEY, connect
from hearth.thinking.providers.openai_compatible import OpenAICompatibleProvider


def test_claude_is_reached_with_its_key_from_the_setting_named(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    provider = connect(CLAUDE, timeout=12.0)
    assert isinstance(provider, ClaudeProvider)
    assert (provider.writing_model, provider.routine_model) == (
        CLAUDE.writing,
        CLAUDE.routine,
    )
    client = provider.client
    assert client.api_key == "sk-test"
    assert (client.timeout, client.max_retries) == (12.0, 0)


def test_another_setting_and_address_can_be_named(monkeypatch):
    monkeypatch.setenv("HEARTH_TEST_KEY", "sk-other")
    settings = replace(CLAUDE, key="HEARTH_TEST_KEY", address="https://example.org")
    client = connect(settings, timeout=5.0).client
    assert client.api_key == "sk-other"
    assert str(client.base_url).startswith("https://example.org")


def test_an_openai_style_server_is_reached_at_its_address_with_its_settings(
    monkeypatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "g-test")
    gemini = MODELS.choose("gemini")
    provider = connect(gemini, timeout=30.0)
    assert isinstance(provider, OpenAICompatibleProvider)
    assert not provider.can_look_up
    assert provider.client.api_key == "g-test"
    assert (provider.client.timeout, provider.client.max_retries) == (30.0, 0)
    assert str(provider.client.base_url) == gemini.address
    assert (provider.length, provider.effort) == ("max_tokens", True)


def test_a_server_on_one_s_own_machine_gets_a_stand_in_key():
    local = MODELS.choose("local", "qwen", "qwen", "http://localhost:1234/v1")
    provider = connect(local, timeout=30.0)
    assert provider.client.api_key == NO_KEY
    assert str(provider.client.base_url) == "http://localhost:1234/v1/"
    assert (provider.writing_model, provider.effort) == ("qwen", False)


def test_a_key_of_only_spaces_is_no_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "  ")
    provider = connect(MODELS.choose("gemini"), timeout=30.0)
    assert provider.client.api_key == NO_KEY


def test_an_api_hearth_cannot_reach_is_refused():
    with pytest.raises(ValueError, match="'smoke'"):
        connect(replace(CLAUDE, api="smoke"), timeout=5.0)
