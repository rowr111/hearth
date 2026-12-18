"""Deploying the front door's PHP to its web host over SSH, with keys only. Its code
goes outside the web folder, where no request can reach it, and is swapped in whole;
the host's config.php and data/ are never touched.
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
# index.php's line naming the front door's own folder, which deploy rewrites.
FOLDER_LINE = "$frontDoor = __DIR__ . '/../frontdoor';"
# Keys only, never a password prompt; and give up on a host that does not answer.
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
    """Deploy to `host` as `version`; returns what the health check there answers."""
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
    # Its health check, run with the host's own PHP as a request for /health over
    # HTTPS (one over plain HTTP would only be redirected).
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
    """index.php's line naming the front door's folder on `host`, absolute or from the
    web folder; DeployError if only the web folder is absolute."""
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
    """The commit to deploy (git describe, marked if dirty); "unknown" without git."""
    try:
        return run_command(
            ["git", "-C", str(project), "describe", "--always", "--dirty"]
        ).strip()
    except DeployError:
        return "unknown"


def run_command(command: list[str], error: type[Exception] = DeployError) -> str:
    """Run `command`: what it printed. Raises `error` if it fails or cannot be found."""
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
