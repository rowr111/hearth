from pathlib import Path

import pytest

from hearth.config import FrontDoorHost
from hearth.frontdoor.deploy import (
    FRONT_DOOR,
    DeployError,
    current_version,
    deploy,
    run_command,
)

HOST = FrontDoorHost(
    login="keeper@shell.example.org",
    web="example.org",
    folder="frontdoor",
    php="/usr/local/php86/bin/php",
)


class FakeHost:
    """Runs nothing: keeps each command, and what was in the code folder it was
    asked to copy, and answers the health check."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.copied: dict[str, str] = {}

    def __call__(self, command: list[str]) -> str:
        self.commands.append(command)
        if command[0] == "scp" and "-r" in command:
            src = Path(command[command.index("-r") + 1])
            self.copied = {
                p.relative_to(src).as_posix(): p.read_text(encoding="utf-8")
                for p in src.rglob("*")
                if p.is_file()
            }
        return "ok 1234abc\n" if "REQUEST_URI=/health" in command[-1] else ""


def test_the_code_goes_beside_the_web_folder_and_the_public_files_in_it():
    host = FakeHost()
    assert deploy(HOST, "1234abc", run=host) == "ok 1234abc"
    scps = [c for c in host.commands if c[0] == "scp"]
    assert scps[0][-1] == "keeper@shell.example.org:frontdoor/src.new"
    assert scps[1][-2:] == [
        str(FRONT_DOOR / "config.example.php"),
        "keeper@shell.example.org:frontdoor/",
    ]
    assert scps[2][-3:] == [
        str(FRONT_DOOR / "public" / "index.php"),
        str(FRONT_DOOR / "public" / ".htaccess"),
        "keeper@shell.example.org:example.org/",
    ]
    # Its code, with the version it is, and nothing else.
    assert host.copied["front_door.php"].startswith("<?php")
    assert host.copied["VERSION"] == "1234abc\n"


def test_keys_only_and_no_waiting_on_a_host_that_does_not_answer():
    host = FakeHost()
    deploy(HOST, "1234abc", run=host)
    for command in host.commands:
        assert command[1:5] == ["-o", "BatchMode=yes", "-o", "ConnectTimeout=20"]


def test_the_new_code_is_swapped_in_and_the_settings_made_only_once():
    host = FakeHost()
    deploy(HOST, "1234abc", run=host)
    swap = host.commands[-2][-1]
    assert "mv src.new src" in swap
    assert "if [ ! -e config.php ]; then cp config.example.php config.php" in swap
    assert "chmod 600 config.php" in swap
    # Nothing ever copies over the settings or what the front door keeps.
    for command in host.commands:
        assert not any(
            part.endswith("config.php") and "example" not in part
            for part in command
            if command[0] == "scp"
        )
        assert "rm -rf frontdoor/data" not in " ".join(command)


def test_its_health_is_asked_with_the_host_s_own_php():
    host = FakeHost()
    deploy(HOST, "1234abc", run=host)
    assert host.commands[-1][-1] == (
        "REQUEST_METHOD=GET REQUEST_URI=/health /usr/local/php86/bin/php "
        "example.org/index.php"
    )


def test_a_command_that_fails_says_why():
    with pytest.raises(DeployError, match=r"git failed \(128\): fatal: cannot change"):
        run_command(["git", "-C", "/no/such/folder/at/all", "status"])


def test_a_command_that_cannot_be_found_says_so():
    with pytest.raises(DeployError, match="Could not run"):
        run_command(["no-such-command-anywhere"])


def test_the_version_is_the_commit_it_is_at(tmp_path):
    assert current_version(tmp_path) == "unknown"
    assert current_version() not in ("", "unknown")
