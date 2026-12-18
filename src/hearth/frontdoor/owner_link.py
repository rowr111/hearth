"""The owner's link to the front door, made by the front door's own owner_link.php
and printed once; the front door keeps only its hash. A new link stops the old one
and logs out every device it logged in.
"""

import shlex
from pathlib import Path

from hearth.config import FrontDoorHost
from hearth.frontdoor.deploy import FRONT_DOOR, SSH_OPTIONS, Run, run_command
from hearth.frontdoor.local import LocalError, sqlite_options, write_config

OWNER_LINK = "owner_link.php"


def owner_link_here(
    php: str, folder: Path, address: str, front_door: Path = FRONT_DOOR
) -> str:
    """Make the owner's link on the local front door, with the `php` command: the link.
    Raises LocalError if it cannot be made."""
    config = write_config(folder, front_door)
    script = front_door / "src" / OWNER_LINK
    command = [php, *sqlite_options(php), str(script), address, str(config)]
    return run_command(command, LocalError).strip()


def owner_link_on_host(
    host: FrontDoorHost, address: str, run: Run | None = None
) -> str:
    """Make the owner's link on the front door's web host, over SSH: the link. Raises
    DeployError if it cannot be made."""
    run = run or run_command
    script = f"{host.folder}/src/{OWNER_LINK}"
    command = f"{shlex.quote(host.php)} {shlex.quote(script)} {shlex.quote(address)}"
    return run(["ssh", *SSH_OPTIONS, host.login, command]).strip()
