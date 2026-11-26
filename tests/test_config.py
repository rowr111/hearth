import pytest

from hearth.config import (
    DEFAULT_DAILY_ALLOWANCE_USD,
    PROJECT_ROOT,
    ConfigError,
    DataPaths,
    load_config,
)


def test_missing_settings_use_defaults():
    config = load_config({})
    assert config.paths.root == PROJECT_ROOT / "data"
    assert config.daily_allowance_usd == DEFAULT_DAILY_ALLOWANCE_USD


def test_empty_settings_use_defaults():
    config = load_config({"HEARTH_DATA_DIR": "", "HEARTH_DAILY_ALLOWANCE_USD": ""})
    assert config.paths.root == PROJECT_ROOT / "data"
    assert config.daily_allowance_usd == DEFAULT_DAILY_ALLOWANCE_USD


def test_relative_data_dir_is_inside_the_project():
    config = load_config({"HEARTH_DATA_DIR": "elsewhere/data"})
    assert config.paths.root == PROJECT_ROOT / "elsewhere" / "data"


def test_absolute_data_dir_is_kept(tmp_path):
    config = load_config({"HEARTH_DATA_DIR": str(tmp_path)})
    assert config.paths.root == tmp_path


def test_allowance_is_read():
    assert load_config({"HEARTH_DAILY_ALLOWANCE_USD": "2.5"}).daily_allowance_usd == 2.5


def test_zero_allowance_is_allowed():
    assert load_config({"HEARTH_DAILY_ALLOWANCE_USD": "0"}).daily_allowance_usd == 0


@pytest.mark.parametrize("value", ["lots", "-1", "nan", "inf"])
def test_bad_allowance_is_refused(value):
    with pytest.raises(ConfigError, match="HEARTH_DAILY_ALLOWANCE_USD"):
        load_config({"HEARTH_DAILY_ALLOWANCE_USD": value})


def test_create_makes_the_folder_tree(tmp_path):
    paths = DataPaths(tmp_path / "data")
    paths.create()
    for folder in paths.folders():
        assert folder.is_dir()
    assert (tmp_path / "data" / "works" / "instruments").is_dir()
    paths.create()  # running it again is harmless


def test_database_lives_at_the_top_of_the_data_folder(tmp_path):
    assert DataPaths(tmp_path).database == tmp_path / "hearth.sqlite3"
