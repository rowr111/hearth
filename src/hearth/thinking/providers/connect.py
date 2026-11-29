"""Reaching the chosen provider: a client for its kind of API, at its address, with
its key from .env (the setting models/models.toml names), as a Provider."""

import os

import anthropic

from hearth.thinking.models import ProviderSettings
from hearth.thinking.providers.claude import ClaudeProvider
from hearth.thinking.providers.request import Provider


def connect(settings: ProviderSettings, timeout: float, retries: int) -> Provider:
    """The provider `settings` describe, waiting up to `timeout` seconds for one try
    at a call, and trying it again up to `retries` times."""
    key = os.environ.get(settings.key) if settings.key else None
    if settings.api == "anthropic":
        client = anthropic.Anthropic(
            api_key=key,
            base_url=settings.address,
            timeout=timeout,
            max_retries=retries,
        )
        return ClaudeProvider(client, settings.writing, settings.routine)
    raise ValueError(f"No way to reach a provider through the {settings.api!r} API.")
