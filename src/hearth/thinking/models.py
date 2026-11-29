"""The models hearth knows (models/models.toml): each provider's two models, and what
every model costs.

A provider has a big model, for writing, and a small one, for everything else, used
unless .env chooses others (see config). Every model that can be used, chosen or a
provider's own, must have its prices listed, since the daily allowance counts every
call (see budget). The file is checked when hearth starts, as the town's content is,
and a model chosen without a price stops it there, saying so.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hearth.config import PROJECT_ROOT
from hearth.thinking.budget import Prices, Rates
from hearth.town.content import is_number, load_toml, text

MODELS_FILE = PROJECT_ROOT / "models" / "models.toml"
# How the file is named in what hearth says when it refuses to start.
LISTED_IN = "models/models.toml"
# What a model's prices are, those it must have first.
PRICE_KEYS = ("input", "output", "cache_read", "cache_write")
NEEDED_PRICES = ("input", "output")


class ModelsError(Exception):
    """The list of models (models/models.toml) has a mistake in it, or a model
    chosen has no price there."""


@dataclass(frozen=True, slots=True)
class ProviderModels:
    """A provider's two models: `writing`, its big one, and `routine`, its small
    one; and what one web search costs through it."""

    writing: str
    routine: str
    search: float = 0.0


@dataclass(frozen=True, slots=True)
class Models:
    """Each provider's own models, by the provider's name, and every model's
    rates, by the model's name."""

    providers: Mapping[str, ProviderModels]
    rates: Mapping[str, Rates]

    def choose(
        self, provider: str, writing: str | None = None, routine: str | None = None
    ) -> ProviderModels:
        """The provider's models, with `writing` and `routine` in place of its own
        where given (as chosen in .env). Raises ModelsError if the provider is not
        listed, or a model chosen has no price."""
        own = self.providers.get(provider)
        if own is None:
            raise ModelsError(
                f"No models are listed for the provider {provider!r} in {LISTED_IN}."
            )
        chosen = ProviderModels(
            writing=writing or own.writing,
            routine=routine or own.routine,
            search=own.search,
        )
        for setting, model in (
            ("HEARTH_WRITING_MODEL", chosen.writing),
            ("HEARTH_ROUTINE_MODEL", chosen.routine),
        ):
            if model not in self.rates:
                raise ModelsError(
                    f"{setting} is {model!r}, which has no prices in {LISTED_IN}: "
                    "add them there, or choose another."
                )
        return chosen

    def prices(self, chosen: ProviderModels) -> Prices:
        """What every model costs, as the budget counts it, with the chosen writing
        model's share and the provider's price for a search."""
        return Prices(self.rates, search=chosen.search, writing_model=chosen.writing)


def load_models(path: Path = MODELS_FILE) -> Models:
    data = load_toml(path, ModelsError, missing=f"No list of models at {path}.")
    return parse_models(data)


def parse_models(data: Mapping[str, Any]) -> Models:
    rates = _rates(data.get("prices", {}))
    raw_providers = data.get("providers", {})
    if not isinstance(raw_providers, Mapping) or not raw_providers:
        raise ModelsError("'providers' must list at least one [providers.<name>].")
    providers = {
        name: _provider(raw, f"providers.{name}") for name, raw in raw_providers.items()
    }
    for name, own in providers.items():
        for model in (own.writing, own.routine):
            if model not in rates:
                raise ModelsError(
                    f"providers.{name} uses {model!r}, which has no [prices] entry."
                )
    return Models(providers, rates)


def _provider(raw: Any, where: str) -> ProviderModels:
    if not isinstance(raw, Mapping):
        raise ModelsError(f"{where} must be a table.")
    search = raw.get("search", 0.0)
    if not is_number(search) or search < 0:
        raise ModelsError(f"In {where}, 'search' must be a price of zero or more.")
    return ProviderModels(
        writing=text(raw, "writing", where, ModelsError),
        routine=text(raw, "routine", where, ModelsError),
        search=float(search),
    )


def _rates(raw_prices: Any) -> dict[str, Rates]:
    if not isinstance(raw_prices, Mapping):
        raise ModelsError("'prices' must be a table of [prices.\"<model>\"] entries.")
    rates = {}
    for model, raw in raw_prices.items():
        where = f'prices."{model}"'
        if not isinstance(raw, Mapping):
            raise ModelsError(f"{where} must be a table.")
        unknown = sorted(set(raw) - set(PRICE_KEYS))
        if unknown:
            raise ModelsError(f"In {where}, {unknown} are not prices hearth knows.")
        for key in NEEDED_PRICES:
            if key not in raw:
                raise ModelsError(f"In {where}, '{key}' is missing.")
        for key, value in raw.items():
            if not is_number(value) or value < 0:
                raise ModelsError(f"In {where}, '{key}' must be zero or more.")
        rates[model] = Rates(**{key: float(value) for key, value in raw.items()})
    return rates
