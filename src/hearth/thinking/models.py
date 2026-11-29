"""The models hearth knows (models/models.toml): how to reach each provider and its
two models, and what every model costs.

A provider is reached through a kind of API, at its own address or that API's usual
one, with a key held in .env under the name the file gives (never the key itself).
It has a big model, for writing, and a small one, for everything else, used unless
.env chooses others (see config); .env also chooses the provider. Every model that
can be used, chosen or a provider's own, must have its prices listed, since the
daily allowance counts every call (see budget). The file is checked when hearth
starts, as the town's content is, and a provider it does not list, or a model chosen
without a price, stops it there, saying so.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from hearth.config import PROJECT_ROOT
from hearth.thinking.budget import Prices, Rates
from hearth.toml_files import is_number, load_toml, text

MODELS_FILE = PROJECT_ROOT / "models" / "models.toml"
# How the file is named in what hearth says when it refuses to start.
LISTED_IN = "models/models.toml"
# What a model's prices are, those it must have first.
PRICE_KEYS = ("input", "output", "cache_read", "cache_write")
NEEDED_PRICES = ("input", "output")
# The kinds of API a provider can be reached through (see providers.connect), what a
# provider's entry may say, and what a server may call the most an answer may be.
APIS = ("anthropic", "openai")
PROVIDER_KEYS = (
    "api",
    "address",
    "key",
    "writing",
    "routine",
    "search",
    "free",
    "effort",
    "length",
    "extra",
)
LENGTHS = ("max_completion_tokens", "max_tokens")


class ModelsError(Exception):
    """The list of models (models/models.toml) has a mistake in it, or a provider or
    model chosen is not listed there, or has no price, or something the provider
    needs from .env is not set."""


@dataclass(frozen=True, slots=True)
class ProviderSettings:
    """How to reach a provider, and which of its models to use: `api` is the kind of
    API it is reached through, `address` where, if not that API's usual address, and
    `key` the name of the setting in .env that holds its key, if it needs one;
    `writing` is its big model and `routine` its small one (empty when the file names
    none, for .env to name); and `search` what one web search costs through it.

    A `free` provider is one run on one's own machine: every model costs nothing,
    and it has no usual address, so one must be given. Through the openai kind of
    API: `effort` says whether to send how much effort to spend, `length` what the
    server calls the most an answer may be, and `extra` the fields it takes with
    every request beyond the usual ones (such as one turning a model's thinking
    off)."""

    name: str
    api: str
    writing: str
    routine: str
    search: float = 0.0
    address: str | None = None
    key: str | None = None
    free: bool = False
    effort: bool = True
    length: str = "max_completion_tokens"
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Models:
    """Each provider's settings, by the provider's name, and every model's rates, by
    the model's name."""

    providers: Mapping[str, ProviderSettings]
    rates: Mapping[str, Rates]

    def choose(
        self,
        provider: str | None,
        writing: str | None = None,
        routine: str | None = None,
        address: str | None = None,
    ) -> ProviderSettings:
        """The provider's settings, with `writing`, `routine` and `address` in place
        of its own where given (as chosen in .env). Raises ModelsError if no
        provider is chosen or it is not listed, a free one has no address, a model
        is not named, or one chosen for a provider that is not free has no
        price."""
        choices = ", ".join(sorted(self.providers))
        if not provider:
            raise ModelsError(
                "HEARTH_PROVIDER is not set: set it in .env to one of the providers "
                f"{LISTED_IN} lists: {choices}."
            )
        own = self.providers.get(provider)
        if own is None:
            raise ModelsError(
                f"HEARTH_PROVIDER is {provider!r}, which {LISTED_IN} does not list: "
                f"choose one of {choices}."
            )
        chosen = replace(
            own,
            writing=writing or own.writing,
            routine=routine or own.routine,
            address=address or own.address,
        )
        if chosen.free and not chosen.address:
            raise ModelsError(
                f"The {provider} provider runs on your own machine: set "
                "HEARTH_PROVIDER_ADDRESS in .env to where its server listens."
            )
        for setting, model, which in (
            ("HEARTH_WRITING_MODEL", chosen.writing, "writing"),
            ("HEARTH_ROUTINE_MODEL", chosen.routine, "routine"),
        ):
            if not model:
                raise ModelsError(
                    f"The {provider} provider names no {which} model: set {setting} "
                    "in .env, as its server names the model."
                )
            if not chosen.free and model not in self.rates:
                raise ModelsError(
                    f"{setting} is {model!r}, which has no prices in {LISTED_IN}: "
                    "add them there, or choose another."
                )
        return chosen

    def prices(self, chosen: ProviderSettings) -> Prices:
        """What every model costs, as the budget counts it, with the chosen writing
        model's share and the provider's price for a search (nothing at all, with a
        free provider)."""
        return Prices(
            self.rates,
            search=chosen.search,
            writing_model=chosen.writing,
            free=chosen.free,
        )


def load_models(path: Path = MODELS_FILE) -> Models:
    data = load_toml(path, ModelsError, missing=f"No list of models at {path}.")
    return parse_models(data)


def parse_models(data: Mapping[str, Any]) -> Models:
    rates = _rates(data.get("prices", {}))
    raw_providers = data.get("providers", {})
    if not isinstance(raw_providers, Mapping) or not raw_providers:
        raise ModelsError("'providers' must list at least one [providers.<name>].")
    providers = {name: _provider(name, raw) for name, raw in raw_providers.items()}
    for name, own in providers.items():
        if own.free:
            continue
        for model in (own.writing, own.routine):
            if model not in rates:
                raise ModelsError(
                    f"providers.{name} uses {model!r}, which has no [prices] entry."
                )
    return Models(providers, rates)


def _provider(name: str, raw: Any) -> ProviderSettings:
    where = f"providers.{name}"
    if not isinstance(raw, Mapping):
        raise ModelsError(f"{where} must be a table.")
    unknown = sorted(set(raw) - set(PROVIDER_KEYS))
    if unknown:
        raise ModelsError(f"In {where}, {unknown} are not settings hearth knows.")
    api = text(raw, "api", where, ModelsError)
    if api not in APIS:
        raise ModelsError(f"In {where}, 'api' must be one of {list(APIS)}.")
    search = raw.get("search", 0.0)
    if not is_number(search) or search < 0:
        raise ModelsError(f"In {where}, 'search' must be a price of zero or more.")
    free = _yes_or_no(raw, "free", False, where)
    effort = _yes_or_no(raw, "effort", True, where)
    length = raw.get("length", "max_completion_tokens")
    if length not in LENGTHS:
        raise ModelsError(f"In {where}, 'length' must be one of {list(LENGTHS)}.")
    extra = raw.get("extra", {})
    if not isinstance(extra, Mapping):
        raise ModelsError(f"In {where}, 'extra' must be a table of fields.")

    def named(key: str) -> str | None:
        return text(raw, key, where, ModelsError) if key in raw else None

    # A provider that is not free names its own models; a free one may leave them
    # to .env, since they are named as its server names them.
    writing = named("writing") if free else text(raw, "writing", where, ModelsError)
    routine = named("routine") if free else text(raw, "routine", where, ModelsError)
    return ProviderSettings(
        name=name,
        api=api,
        writing=writing or "",
        routine=routine or "",
        search=float(search),
        address=named("address"),
        key=named("key"),
        free=free,
        effort=effort,
        length=length,
        extra=dict(extra),
    )


def _yes_or_no(raw: Mapping[str, Any], key: str, default: bool, where: str) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise ModelsError(f"In {where}, '{key}' must be true or false.")
    return value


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
