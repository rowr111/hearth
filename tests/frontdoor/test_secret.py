"""The secret hearth and its front door share (see frontdoor.secret)."""

import os
import stat

import pytest

from hearth.config import ConfigError
from hearth.frontdoor.secret import load_secret


def test_the_secret_is_made_once_and_kept(tmp_path):
    path = tmp_path / "front-door-secret"
    secret = load_secret(path)
    assert len(secret) >= 43
    assert path.read_text(encoding="utf-8") == secret + "\n"
    assert load_secret(path) == secret
    assert load_secret(tmp_path / "another") != secret


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps no such permissions")
def test_only_this_user_can_read_the_secret(tmp_path):
    path = tmp_path / "front-door-secret"
    load_secret(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_an_empty_secret_is_refused(tmp_path):
    path = tmp_path / "front-door-secret"
    path.write_text("\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="is empty"):
        load_secret(path)
