"""Reaching the chosen provider: a client for its API, with its key from .env. Each
API's library is slow to load, so it loads when its provider is first connected."""

import os

lazy import anthropic
lazy import openai

from hearth.config import given
from hearth.thinking.models import ProviderSettings
from hearth.thinking.providers.request import Provider
lazy from hearth.thinking.providers.claude import ClaudeProvider
lazy from hearth.thinking.providers.openai_compatible import OpenAICompatibleProvider

# The key sent to a server that wants none: the openai client will not go without.
NO_KEY = "none"
# The clients never retry: hearth does, once, for what may pass by itself.
NO_RETRIES = 0


def connect(settings: ProviderSettings, timeout: float) -> Provider:
    """The provider `settings` describe, waiting up to `timeout` seconds a try."""
    key = given(os.environ.get(settings.key)) if settings.key else None
    if settings.api == "anthropic":
        client = anthropic.Anthropic(
            api_key=key,
            base_url=settings.address,
            timeout=timeout,
            max_retries=NO_RETRIES,
        )
        return ClaudeProvider(client, settings.writing, settings.routine)
    if settings.api == "openai":
        client = openai.OpenAI(
            api_key=key or NO_KEY,
            base_url=settings.address,
            timeout=timeout,
            max_retries=NO_RETRIES,
        )
        return OpenAICompatibleProvider(
            client,
            settings.writing,
            settings.routine,
            effort=settings.effort,
            length=settings.length,
            extra=settings.extra,
        )
    raise ValueError(f"No way to reach a provider through the {settings.api!r} API.")
