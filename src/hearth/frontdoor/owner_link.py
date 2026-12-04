"""The owner's link to the front door: made anew by the front door's own
owner_link.php, on the machine it runs on, and printed once. Making one stops the
link before it, and logs out every device that link logged in.

For the front door run here (see local), the script is run with this machine's
PHP; for the one on its web host, over SSH, with the host's PHP, as deploying asks
it for its health (see deploy). Either way, the link exists only in what is printed:
the front door keeps its hash alone.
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
    """Make the owner's link on the front door run here, which keeps what it is
    sent in `folder` and answers at `address`, with the `php` command: the link.
    Raises LocalError if it cannot be made."""
    config = write_config(folder, front_door)
    script = front_door / "src" / OWNER_LINK
    command = [php, *sqlite_options(php), str(script), address, str(config)]
    return run_command(command, LocalError).strip()


def owner_link_on_host(
    host: FrontDoorHost, address: str, run: Run | None = None
) -> str:
    """Make the owner's link on the front door on its web host, over SSH, which
    answers at `address`: the link. `run` runs a command and returns what it
    printed (the system's, by default). Raises DeployError if it cannot be made."""
    run = run or run_command
    script = f"{host.folder}/src/{OWNER_LINK}"
    command = f"{shlex.quote(host.php)} {shlex.quote(script)} {shlex.quote(address)}"
    return run(["ssh", *SSH_OPTIONS, host.login, command]).strip()
