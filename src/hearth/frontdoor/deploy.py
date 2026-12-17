"""Deploying the front door: copying its code to its web host, over SSH.

The front door (the project's frontdoor folder) is plain PHP. Its one public file and
its .htaccess go in the host's web folder, the public file told where the front
door's own folder is (see folder_line); its code goes in that folder of its own,
outside the web folder, where no request can reach it. The code is copied in beside
the old and then swapped in, so the site never runs half of each. The settings
(config.php) and what the front door keeps (data/) are never touched: the first
time, config.php is made from config.example.php, to fill in on the host.

It uses the system's own ssh and scp, with keys only (it never asks for a password),
and ends by asking the deployed front door for its health on the host itself, with
the host's own PHP, so it works before the site's address does.
"""

import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from hearth.config import PROJECT_ROOT, FrontDoorHost
from hearth.errors import HearthError

FRONT_DOOR = PROJECT_ROOT / "frontdoor"
# The files that go in the web folder, and nothing else does.
PUBLIC_FILES = ("index.php", ".htaccess")
# The line in index.php that says where the front door's own folder is, as it comes,
# which deploy writes for where it puts the folder (see folder_line).
FOLDER_LINE = "$frontDoor = __DIR__ . '/../frontdoor';"
# Never ask for a password or anything else (keys only), and give up on a host that
# does not answer.
SSH_OPTIONS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=20")

type Run = Callable[[list[str]], str]


class DeployError(HearthError):
    """The front door could not be deployed."""


def deploy(
    host: FrontDoorHost,
    version: str,
    run: Run | None = None,
    front_door: Path = FRONT_DOOR,
) -> str:
    """Deploy the front door to `host` as `version`, and return what its health
    check answers there. `run` runs a command and returns what it printed (the
    system's, by default)."""
    run = run or run_command
    folder, web = shlex.quote(host.folder), shlex.quote(host.web)
    target = host.login
    ssh = ["ssh", *SSH_OPTIONS, target]
    scp = ["scp", *SSH_OPTIONS]
    # Its folder, kept to the login alone, with room for what it keeps.
    prepare = (
        f"mkdir -p {folder}/data {web} && chmod 700 {folder} && rm -rf {folder}/src.new"
    )
    # The new code in place of the old, in one rename; and the settings, the first
    # time only, to fill in on the host.
    swap = (
        f"cd {folder} && rm -rf src.old && if [ -d src ]; then mv src src.old; fi "
        "&& mv src.new src && rm -rf src.old "
        "&& if [ ! -e config.php ]; then cp config.example.php config.php "
        "&& chmod 600 config.php; fi"
    )
    # The front door's health, asked of it with the host's own PHP, as a request
    # for /health over HTTPS would (over plain HTTP, it would only be sent there).
    health = (
        "REQUEST_METHOD=GET REQUEST_URI=/health HTTPS=on HTTP_HOST=localhost "
        f"{shlex.quote(host.php)} {web}/index.php"
    )
    index = (front_door / "public" / "index.php").read_text(encoding="utf-8")
    if index.count(FOLDER_LINE) != 1:
        raise DeployError("index.php does not say where the front door's folder is.")
    with tempfile.TemporaryDirectory() as staging:
        src = Path(staging) / "src"
        shutil.copytree(front_door / "src", src)
        (src / "VERSION").write_text(f"{version}\n", encoding="utf-8")
        public = Path(staging) / "public"
        public.mkdir()
        shutil.copy(front_door / "public" / ".htaccess", public / ".htaccess")
        (public / "index.php").write_bytes(
            index.replace(FOLDER_LINE, folder_line(host)).encode("utf-8")
        )
        run([*ssh, prepare])
        run([*scp, "-r", str(src), f"{target}:{host.folder}/src.new"])
        run([*scp, str(front_door / "config.example.php"), f"{target}:{host.folder}/"])
        run(
            [
                *scp,
                *(str(public / name) for name in PUBLIC_FILES),
                f"{target}:{host.web}/",
            ]
        )
    run([*ssh, swap])
    return run([*ssh, health]).strip()


def folder_line(host: FrontDoorHost) -> str:
    """The line index.php is given to say where the front door's own folder is on
    `host`: from the top, if its folder is given so; or else from the web folder, as
    both are from the login's home folder. Raises DeployError if that cannot be known
    here (a web folder from the top, and the front door's from the home folder)."""
    if host.folder.startswith("/"):
        return f"$frontDoor = '{host.folder}';"
    if host.web.startswith("/"):
        raise DeployError(
            "HEARTH_FRONT_DOOR_FOLDER must be a path from the top, as "
            "HEARTH_FRONT_DOOR_WEB is, so the website can find the front door's folder."
        )
    depth = len([part for part in host.web.split("/") if part not in ("", ".")])
    return f"$frontDoor = __DIR__ . '/{'../' * depth}{host.folder}';"


def current_version(project: Path = PROJECT_ROOT) -> str:
    """The version to deploy: the commit it is at, marked if anything is changed
    since, or "unknown" without git."""
    try:
        return run_command(
            ["git", "-C", str(project), "describe", "--always", "--dirty"]
        ).strip()
    except DeployError:
        return "unknown"


def run_command(command: list[str], error: type[Exception] = DeployError) -> str:
    """Run a command, and return what it printed; `error` (DeployError, unless
    given) if it fails, or cannot be found."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as failed:
        raise error(f"Could not run {command[0]}: {failed}.") from failed
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise error(
            f"{command[0]} failed ({done.returncode})"
            + (f": {said[-1]}" if said else ".")
        )
    return done.stdout
