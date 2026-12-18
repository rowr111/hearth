import copy

import pytest

from hearth.thinking.budget import Rates, Usage
from hearth.thinking.models import (
    MODELS_FILE,
    Models,
    ModelsError,
    ProviderSettings,
    load_models,
    parse_models,
)

LISTED = {
    "providers": {
        "claude": {
            "api": "anthropic",
            "key": "ANTHROPIC_API_KEY",
            "writing": "big",
            "routine": "small",
            "search": 0.01,
        },
        "local": {
            "api": "openai",
            "free": True,
            "effort": False,
            "length": "max_tokens",
            "extra": {"think": False},
        },
    },
    "prices": {
        "big": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write": 8.0},
        "small": {"input": 0.1, "output": 0.5},
        "other": {"input": 1.0, "output": 2.0},
    },
}


def test_the_real_models_load_with_claude_s_own_priced():
    models = load_models()
    assert MODELS_FILE.name == "models.toml"
    claude = models.providers["claude"]
    assert (claude.api, claude.key) == ("anthropic", "ANTHROPIC_API_KEY")
    assert claude.writing in models.rates
    assert claude.routine in models.rates
    assert claude.search > 0
    # Anthropic's own fallbacks, for when the big model refuses, are priced too.
    for fallback in ("claude-opus-5", "claude-opus-4-8"):
        assert fallback in models.rates


def test_the_real_presets_are_reached_the_openai_way_and_priced_or_free():
    models = load_models()
    for name, key in (("openai", "OPENAI_API_KEY"), ("gemini", "GEMINI_API_KEY")):
        chosen = models.choose(name)  # priced, or this would refuse
        assert (chosen.api, chosen.key, chosen.free) == ("openai", key, False)
    assert models.choose("gemini").address.startswith("https://")
    local = models.providers["local"]
    assert (local.api, local.free, local.address, local.writing) == (
        "openai",
        True,
        None,
        "",
    )


def test_a_free_provider_needs_an_address_and_its_models_from_env():
    models = parse_models(LISTED)
    with pytest.raises(ModelsError, match="HEARTH_PROVIDER_ADDRESS"):
        models.choose("local", "qwen", "qwen")
    with pytest.raises(ModelsError, match=r"no writing model.*HEARTH_WRITING_MODEL"):
        models.choose("local", address="http://localhost:1234/v1")
    with pytest.raises(ModelsError, match=r"no routine model.*HEARTH_ROUTINE_MODEL"):
        models.choose("local", "qwen", address="http://localhost:1234/v1")
    chosen = models.choose("local", "qwen-9b", "qwen-4b", "http://localhost:1234/v1")
    assert (chosen.writing, chosen.routine) == ("qwen-9b", "qwen-4b")
    assert (chosen.effort, chosen.length, chosen.extra) == (
        False,
        "max_tokens",
        {"think": False},
    )
    # Free: any model it names costs nothing, though none has prices listed.
    prices = models.prices(chosen)
    assert prices.free
    assert prices.cost("qwen-9b", Usage(1000, 1000)) == 0.0


def test_an_address_from_env_wins_over_the_file_s():
    data = copy.deepcopy(LISTED)
    data["providers"]["claude"]["address"] = "https://example.org/v1"
    chosen = parse_models(data).choose("claude", address="https://elsewhere.org/v1")
    assert chosen.address == "https://elsewhere.org/v1"


def test_a_provider_that_is_not_free_names_its_own_models():
    data = copy.deepcopy(LISTED)
    data["providers"]["claude"].pop("routine")
    with pytest.raises(ModelsError, match="'routine'"):
        parse_models(data)


def test_a_provider_s_own_models_are_used_unless_others_are_chosen():
    models = parse_models(LISTED)
    own = ProviderSettings(
        name="claude",
        api="anthropic",
        writing="big",
        routine="small",
        search=0.01,
        key="ANTHROPIC_API_KEY",
    )
    assert models.choose("claude") == own
    chosen = models.choose("claude", routine="other")
    assert (chosen.writing, chosen.routine, chosen.key) == ("big", "other", own.key)
    assert models.choose("claude", writing="other").writing == "other"


def test_a_provider_may_have_an_address_and_need_no_key():
    data = copy.deepcopy(LISTED)
    data["providers"]["claude"].pop("key")
    data["providers"]["claude"]["address"] = "https://example.org/v1"
    chosen = parse_models(data).choose("claude")
    assert (chosen.address, chosen.key) == ("https://example.org/v1", None)


@pytest.mark.parametrize(
    ("chosen", "setting"),
    [
        ({"writing": "mystery-1"}, "HEARTH_WRITING_MODEL"),
        ({"routine": "mystery-1"}, "HEARTH_ROUTINE_MODEL"),
    ],
)
def test_a_model_chosen_without_prices_is_refused(chosen, setting):
    with pytest.raises(ModelsError, match=f"{setting} is 'mystery-1'.*no prices"):
        parse_models(LISTED).choose("claude", **chosen)


def test_a_provider_not_listed_is_refused_naming_the_choices():
    with pytest.raises(
        ModelsError, match=r"HEARTH_PROVIDER is 'gemini'.*claude, local"
    ):
        parse_models(LISTED).choose("gemini")


@pytest.mark.parametrize("provider", [None, ""])
def test_no_provider_is_assumed(provider):
    with pytest.raises(ModelsError, match=r"HEARTH_PROVIDER is not set.*claude, local"):
        parse_models(LISTED).choose(provider)


def test_the_prices_carry_the_writing_model_and_the_search_price():
    models = parse_models(LISTED)
    prices = models.prices(models.choose("claude", writing="other"))
    assert prices.writing_model == "other"
    assert prices.search == 0.01
    assert prices.rates["small"] == Rates(input=0.1, output=0.5)
    assert prices.cost("small", Usage(0, 0, web_searches=2)) == pytest.approx(0.02)


def _broken(change):
    data = copy.deepcopy(LISTED)
    change(data)
    return data


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"prices": LISTED["prices"]}, "at least one"),
        (_broken(lambda d: d["providers"].update(claude="big")), "must be a table"),
        (_broken(lambda d: d["providers"]["claude"].pop("writing")), "'writing'"),
        (_broken(lambda d: d["providers"]["claude"].update(search=-1)), "'search'"),
        (_broken(lambda d: d["providers"]["claude"].pop("api")), "'api'"),
        (_broken(lambda d: d["providers"]["claude"].update(api="smoke")), "'api'"),
        (_broken(lambda d: d["providers"]["claude"].update(key="")), "'key'"),
        (_broken(lambda d: d["providers"]["claude"].update(adress="x")), "'adress'"),
        (_broken(lambda d: d["providers"]["local"].update(free="yes")), "'free'"),
        (_broken(lambda d: d["providers"]["local"].update(effort=1)), "'effort'"),
        (_broken(lambda d: d["providers"]["local"].update(length="n")), "'length'"),
        (_broken(lambda d: d["providers"]["local"].update(extra=[])), "'extra'"),
        (_broken(lambda d: d["prices"].pop("small")), "'small'.*no \\[prices\\]"),
        (_broken(lambda d: d["prices"]["big"].pop("output")), "'output' is missing"),
        (_broken(lambda d: d["prices"]["big"].update(input="4")), "'input' must"),
        (_broken(lambda d: d["prices"]["big"].update(input=-1.0)), "'input' must"),
        (_broken(lambda d: d["prices"]["big"].update(tip=1.0)), "\\['tip'\\]"),
        (_broken(lambda d: d.update(prices=[])), "'prices' must be a table"),
    ],
)
def test_a_broken_list_of_models_is_refused(data, problem):
    with pytest.raises(ModelsError, match=problem):
        parse_models(data)


def test_a_missing_list_of_models_is_a_clear_error(tmp_path):
    with pytest.raises(ModelsError, match="No list of models"):
        load_models(tmp_path / "models.toml")


def test_a_list_that_is_not_toml_is_refused(tmp_path):
    path = tmp_path / "models.toml"
    path.write_text("[providers.claude\n", encoding="utf-8")
    with pytest.raises(ModelsError, match="not valid TOML"):
        load_models(path)


def test_models_are_kept_by_name():
    models = parse_models(LISTED)
    assert isinstance(models, Models)
    assert set(models.rates) == {"big", "small", "other"}
