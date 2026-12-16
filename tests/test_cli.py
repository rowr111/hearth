"""The command line says what went wrong in a line, not a traceback."""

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
