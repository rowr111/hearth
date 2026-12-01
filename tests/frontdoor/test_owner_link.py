"""The owner's link to the front door (see frontdoor.owner_link): made on the one run
here with PHP, or on its web host over SSH."""

import pytest
from front_door import NEEDS_PHP, PHP, SECRET, ask, free_port, wait_for

from hearth.cli import build_parser, main
from hearth.config import FrontDoorHost
from hearth.frontdoor.local import LocalError, start_front_door
from hearth.frontdoor.owner_link import owner_link_here, owner_link_on_host

HOST = FrontDoorHost("keeper@shell.example.org", "example.org", "frontdoor", "php")


@NEEDS_PHP
def test_the_owner_s_link_is_made_on_the_front_door_run_here(tmp_path):
    folder, port = tmp_path / "door", free_port()
    address = f"http://127.0.0.1:{port}"
    door = start_front_door(PHP, folder, SECRET, port)
    try:
        wait_for(port)
        first = owner_link_here(PHP, folder, address)
        assert first.startswith(f"{address}/welcome?invite=")
        path = first.removeprefix(address)
        status, _, body = ask(port, path)
        assert (status, "Welcome, the owner." in body) == (200, True)
        second = owner_link_here(PHP, folder, address)
        assert second != first
        assert ask(port, path)[0] == 404
        assert ask(port, second.removeprefix(address))[0] == 200
    finally:
        door.terminate()
        door.wait(timeout=10)


@NEEDS_PHP
@pytest.mark.parametrize("address", ["nonsense", "http://127.0.0.1:8780/door", ""])
def test_the_owner_s_link_needs_the_front_door_s_own_address(tmp_path, address):
    with pytest.raises(LocalError, match="the front door's own address"):
        owner_link_here(PHP, tmp_path, address)


def test_the_owner_s_link_on_the_host_is_made_over_ssh():
    commands = []

    def run(command):
        commands.append(command)
        return "https://example.org/welcome?invite=abc\n"

    link = owner_link_on_host(HOST, "https://example.org", run)
    assert link == "https://example.org/welcome?invite=abc"
    assert commands == [
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=20",
            "keeper@shell.example.org",
            "php frontdoor/src/owner_link.php https://example.org",
        ]
    ]


def test_the_owner_s_link_is_made_here_unless_asked_for_on_the_host():
    args = build_parser().parse_args(["front-door", "owner-link"])
    assert (args.host, args.port) == (False, 8780)
    assert build_parser().parse_args(["front-door", "owner-link", "--host"]).host


def test_on_the_host_it_needs_the_front_door_s_address(monkeypatch, capsys):
    monkeypatch.setenv("HEARTH_FRONT_DOOR_URL", "")
    assert main(["front-door", "owner-link", "--host"]) == 1
    assert "HEARTH_FRONT_DOOR_URL" in capsys.readouterr().err
