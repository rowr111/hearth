"""The command line says what went wrong in a line, not a traceback, and starts
without the models' libraries."""

import json
import subprocess
import sys

import pytest

from hearth import cli
from hearth.frontdoor.deploy import DeployError
from hearth.site.townwords import TownWordsError
from hearth.site.words import WordsError


@pytest.mark.parametrize("kind", [WordsError, TownWordsError, DeployError])
def test_a_hearth_error_is_said_in_one_line(kind, monkeypatch, capsys):
    def broken(args):
        raise kind("something is amiss")

    monkeypatch.setattr(cli, "_fetch_books", broken)
    assert cli.main(["books", "fetch"]) == 1
    said = capsys.readouterr().err
    assert said.splitlines() == [said.strip()]
    assert "something is amiss" in said


# Run in a Python of its own, as this one has loaded everything already.
STARTING = """
import json, sys
import hearth.words
words_alone = "hearth.cli" not in sys.modules
import hearth.cli
from hearth.thinking.models import ProviderSettings
from hearth.thinking.providers.connect import connect
def libraries():
    return sorted(name for name in ("anthropic", "openai") if name in sys.modules)
with_cli = libraries()
settings = ProviderSettings(
    name="test", api="anthropic", writing="big", routine="small", key="HEARTH_TEST_KEY"
)
connect(settings, timeout=1.0)
print(json.dumps([words_alone, with_cli, libraries()]))
"""


def test_a_model_s_library_loads_only_once_its_provider_is_connected(monkeypatch):
    monkeypatch.setenv("HEARTH_TEST_KEY", "sk-test")
    done = subprocess.run(
        [sys.executable, "-c", STARTING], check=False, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [True, [], ["anthropic"]]
