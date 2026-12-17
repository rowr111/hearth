"""A run that cannot start says why in a line, before it touches anything."""

from hearth.cli import main
from hearth.thinking.models import load_models


def test_a_model_run_without_its_provider_s_key_stops_before_it_starts(
    tmp_path, monkeypatch, capsys
):
    key = load_models().choose("claude").key
    assert key
    monkeypatch.setenv("HEARTH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HEARTH_PROVIDER", "claude")
    monkeypatch.delenv(key, raising=False)
    assert main(["run", "--mind", "model"]) == 1
    said = capsys.readouterr().err
    assert said.splitlines() == [said.strip()]
    assert key in said
    assert not (tmp_path / "hearth.sqlite3").exists()
