"""Reaching the chosen provider: a client for its kind of API, at its address, with
its key from .env (the setting models/models.toml names), as a Provider."""

import os

import anthropic
import openai

from hearth.thinking.models import ProviderSettings
from hearth.thinking.providers.claude import ClaudeProvider
from hearth.thinking.providers.openai_compatible import OpenAICompatibleProvider
from hearth.thinking.providers.request import Provider

# The key sent to a server that wants none, as most on one's own machine do: the
# openai client will not go without one.
NO_KEY = "none"
# The clients never try a call again themselves: hearth does, once, for what may
# pass by itself (see outbound).
NO_RETRIES = 0


def connect(settings: ProviderSettings, timeout: float) -> Provider:
    """The provider `settings` describe, waiting up to `timeout` seconds for one try
    at a call; the client never tries it again itself, as hearth does (see
    outbound)."""
    key = os.environ.get(settings.key) if settings.key else None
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
