import os
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from front_door import NEEDS_PHP, PHP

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
        self.public: dict[str, str] = {}

    def __call__(self, command: list[str]) -> str:
        self.commands.append(command)
        if command[0] == "scp" and "-r" in command:
            src = Path(command[command.index("-r") + 1])
            self.copied = {
                p.relative_to(src).as_posix(): p.read_text(encoding="utf-8")
                for p in src.rglob("*")
                if p.is_file()
            }
        if command[0] == "scp" and any(Path(p).name == "index.php" for p in command):
            self.public = {
                Path(part).name: Path(part).read_text(encoding="utf-8")
                for part in command[5:-1]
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
    assert scps[2][-1] == "keeper@shell.example.org:example.org/"
    assert sorted(host.public) == [".htaccess", "index.php"]
    htaccess = (FRONT_DOOR / "public" / ".htaccess").read_text(encoding="utf-8")
    assert host.public[".htaccess"] == htaccess
    # Its code, with the version it is, and nothing else.
    assert host.copied["front_door.php"].startswith("<?php")
    assert host.copied["VERSION"] == "1234abc\n"


def test_only_a_file_for_the_certificate_s_renewal_is_served_as_it_is():
    """Apache alone reads the .htaccess, so its rules are read here: every request
    goes to index.php, but one for a file the host puts in the web folder to renew
    the site's certificate, by the name such a file has."""
    rules = (FRONT_DOOR / "public" / ".htaccess").read_text(encoding="utf-8")
    kept_out = [
        re.compile(line.split(" !", 1)[1])
        for line in rules.splitlines()
        if line.startswith("RewriteCond %{REQUEST_URI} !")
    ]

    def served_as_it_is(path):
        return any(pattern.search(path) for pattern in kept_out)

    assert served_as_it_is("/.well-known/acme-challenge/Xy_9-tOkEn")
    for path in (
        "/",
        "/health",
        "/.well-known/acme-challenge/",
        "/.well-known/acme-challenge/a/b",
        "/.well-known/acme-challenge/../config.php",
        "/.well-known/acme-challenge/shell.php",
        "/.well-known/other",
        "/x/.well-known/acme-challenge/token",
    ):
        assert not served_as_it_is(path), path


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
        "REQUEST_METHOD=GET REQUEST_URI=/health HTTPS=on HTTP_HOST=localhost "
        "/usr/local/php86/bin/php example.org/index.php"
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


@pytest.mark.parametrize(
    ("web", "folder", "line"),
    [
        ("example.org", "frontdoor", "$frontDoor = __DIR__ . '/../frontdoor';"),
        (
            "sites/example.org",
            "hearth/door",
            "$frontDoor = __DIR__ . '/../../hearth/door';",
        ),
        ("example.org", "/home/keeper/door", "$frontDoor = '/home/keeper/door';"),
        ("/var/www/site", "/srv/door", "$frontDoor = '/srv/door';"),
    ],
)
def test_the_website_is_told_where_the_front_door_s_folder_is(web, folder, line):
    host = FakeHost()
    deploy(replace(HOST, web=web, folder=folder), "1234abc", run=host)
    assert line in host.public["index.php"]
    assert host.public["index.php"].count("$frontDoor = ") == 1


def test_a_folder_the_website_could_not_find_is_refused():
    host = FakeHost()
    with pytest.raises(DeployError, match="HEARTH_FRONT_DOOR_FOLDER must be a path"):
        deploy(replace(HOST, web="/var/www/site"), "1234abc", run=host)
    assert host.commands == []


@NEEDS_PHP
def test_the_health_check_as_deploy_asks_it_answers_with_the_version(tmp_path):
    # The website and the front door's own folder, as deploy leaves them.
    host = FakeHost()
    deploy(replace(HOST, web="site", folder="door"), "1234abc", run=host)
    (tmp_path / "site").mkdir()
    index = tmp_path / "site" / "index.php"
    index.write_text(host.public["index.php"], encoding="utf-8")
    door = tmp_path / "door"
    shutil.copytree(FRONT_DOOR / "src", door / "src")
    (door / "src" / "VERSION").write_text("1234abc\n", encoding="utf-8")
    (door / "config.php").write_text(
        f"<?php\nreturn ['src' => '{(door / 'src').as_posix()}', "
        f"'data' => '{(door / 'data').as_posix()}', 'secret' => ''];\n",
        encoding="utf-8",
    )
    # Run as deploy asks it: with what its command sets, and nothing else of that.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in ("HTTPS", "HTTP_HOST", "HEARTH_FRONT_DOOR_CONFIG")
    }
    settings = host.commands[-1][-1].split(" /usr/local/php86/bin/php ")[0]
    for setting in settings.split():
        name, value = setting.split("=")
        environment[name] = value
    done = subprocess.run(
        [PHP, str(index)], env=environment, capture_output=True, text=True, check=True
    )
    assert done.stdout == "ok 1234abc\n"
