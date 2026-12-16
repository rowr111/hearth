"""The front door run on this machine. It is run, with what hearth sends it, in
test_front_door."""

import subprocess

import pytest

from hearth.cli import build_parser
from hearth.frontdoor import local
from hearth.frontdoor.local import (
    DEFAULT_PORT,
    LocalError,
    find_php,
    sqlite_options,
    start_front_door,
)


class Started:
    """What a process would have been started with, in place of starting it."""

    def __init__(self, command, env):
        self.command = command
        self.env = env


def test_its_settings_point_to_its_code_and_keep_no_secret(tmp_path, monkeypatch):
    monkeypatch.setattr(local.subprocess, "Popen", Started)
    monkeypatch.setattr(local, "sqlite_options", lambda php: ("-d", "sqlite"))
    code = tmp_path / "it's here"
    started = start_front_door("php", tmp_path / "door", "the secret", 8781, code)
    config = (tmp_path / "door" / "config.php").read_text(encoding="utf-8")
    # Its code's folder, with the quote in its name written as PHP reads it.
    src = (code / "src").as_posix().replace("'", "\\'")
    assert f"'src' => '{src}'," in config
    assert "'data' => __DIR__," in config
    assert "the secret" not in config
    assert started.env["HEARTH_FRONT_DOOR_SECRET"] == "the secret"
    assert started.env["HEARTH_FRONT_DOOR_CONFIG"] == str(
        tmp_path / "door" / "config.php"
    )
    public = code / "public"
    assert started.command == [
        "php",
        "-d",
        "sqlite",
        "-q",
        "-S",
        "127.0.0.1:8781",
        "-t",
        str(public),
        str(public / "index.php"),
    ]


class FakePHP:
    """PHP's list of what it has on (`php -m`), with PDO SQLite on only when it is
    `on` already, or when it is told to load it; and each command it is run with."""

    def __init__(self, on: bool = False, loads: bool = True) -> None:
        self.on = on
        self.loads = loads
        self.commands: list[list[str]] = []

    def __call__(self, command, **_):
        self.commands.append(command)
        told = "extension=pdo_sqlite" in command and self.loads
        listed = "Core\nPDO\npdo_sqlite\n" if self.on or told else "Core\nPDO\n"
        return subprocess.CompletedProcess(command, 0, listed, "")


@pytest.fixture
def php(monkeypatch):
    """PHP, faked, and what sqlite_options remembered of it forgotten."""
    local.sqlite_options.cache_clear()
    yield lambda fake: monkeypatch.setattr(local.subprocess, "run", fake)
    local.sqlite_options.cache_clear()


def test_php_with_sqlite_on_is_told_nothing(php):
    php(FakePHP(on=True))
    assert sqlite_options("php") == ()


def test_php_with_sqlite_off_is_told_to_load_it_from_beside_it(php, tmp_path):
    fake = FakePHP()
    php(fake)
    command = tmp_path / "php-8.6.0" / "php.exe"
    options = sqlite_options(str(command))
    assert options == (
        "-d",
        f"extension_dir={tmp_path / 'php-8.6.0' / 'ext'}",
        "-d",
        "extension=pdo_sqlite",
    )
    assert fake.commands == [[str(command), "-m"], [str(command), *options, "-m"]]
    # Asked once a run.
    sqlite_options(str(command))
    assert len(fake.commands) == 2


def test_php_without_sqlite_cannot_run_it(php):
    php(FakePHP(loads=False))
    with pytest.raises(LocalError, match="extension=pdo_sqlite"):
        sqlite_options("php")


def test_php_is_the_one_chosen_or_the_one_on_the_path(monkeypatch):
    assert find_php({"HEARTH_PHP": "C:/php/php.exe"}) == "C:/php/php.exe"
    monkeypatch.setattr(local.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert find_php({}) == "/usr/bin/php"
    assert find_php({"HEARTH_PHP": "  "}) == "/usr/bin/php"
    monkeypatch.setattr(local.shutil, "which", lambda name: None)
    assert find_php({}) is None


def test_it_is_served_on_its_own_port_by_default():
    args = build_parser().parse_args(["front-door", "serve"])
    assert args.port == DEFAULT_PORT == 8780
    serving = build_parser().parse_args(["front-door", "serve", "--port", "9000"])
    assert serving.port == 9000
