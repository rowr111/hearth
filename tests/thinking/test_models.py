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


def test_a_provider_not_listed_is_refused():
    with pytest.raises(ModelsError, match="HEARTH_PROVIDER is 'gemini'"):
        parse_models(LISTED).choose("gemini")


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
