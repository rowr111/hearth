"""The front door run on this machine, with PHP's own server, to try it before it
goes live: hearth sends it the public view (see sending) as it will send the real
one, and a browser here sees what visitors will.

It runs the project's own front door code, with settings made for it in the data
folder, where it also keeps what it is sent. The secret it checks what it is sent
against (see secret) is passed in its environment, never written in its settings.
Its request log is left out, as a browser watching asks every second. PHP's PDO
SQLite, which the front door keeps its database with, is turned on for it if it is
off, as it is in PHP for Windows until a php.ini turns it on.
"""

import functools
import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

from hearth.frontdoor.deploy import FRONT_DOOR
from hearth.site.web import HOST

DEFAULT_PORT = 8780
# Where the front door's settings point it to, and where its PHP finds the secret.
CONFIG_VARIABLE = "HEARTH_FRONT_DOOR_CONFIG"
SECRET_VARIABLE = "HEARTH_FRONT_DOOR_SECRET"

# Its settings: its code, the project's own; what it keeps, beside them; and its
# secret, from its environment.
CONFIG = """<?php

// The settings of the front door run on this machine, made again each time hearth
// starts it, or makes the owner's link for it. Its secret comes from its
// environment, never from here.
return [
    'src' => '{src}',
    'data' => __DIR__,
    'secret' => (string) getenv('{secret}'),
];
"""


class LocalError(Exception):
    """The front door cannot be run on this machine."""


def find_php(environ: Mapping[str, str] = os.environ) -> str | None:
    """The PHP command: HEARTH_PHP, or else php on the PATH; None if there is
    neither."""
    return environ.get("HEARTH_PHP") or shutil.which("php")


def start_front_door(
    php: str,
    folder: Path,
    secret: str,
    port: int = DEFAULT_PORT,
    front_door: Path = FRONT_DOOR,
) -> subprocess.Popen[bytes]:
    """Start the front door on 127.0.0.1 at `port` with the `php` command, its
    settings and what it keeps in `folder`, and checking what it is sent against
    `secret`. Call terminate() to stop it. Raises LocalError if the `php` command
    cannot run it (see sqlite_options)."""
    options = sqlite_options(php)
    config = write_config(folder, front_door)
    public = front_door / "public"
    return subprocess.Popen(
        [
            php,
            *options,
            # Without the request log.
            "-q",
            "-S",
            f"{HOST}:{port}",
            "-t",
            str(public),
            str(public / "index.php"),
        ],
        env={**os.environ, CONFIG_VARIABLE: str(config), SECRET_VARIABLE: secret},
    )


def write_config(folder: Path, front_door: Path = FRONT_DOOR) -> Path:
    """Make the settings of the front door run here (see CONFIG) in `folder`, where
    it also keeps what it is sent: their file."""
    folder.mkdir(parents=True, exist_ok=True)
    config = folder / "config.php"
    src = _php_text((front_door / "src").as_posix())
    config.write_text(CONFIG.format(src=src, secret=SECRET_VARIABLE), encoding="utf-8")
    return config


@functools.cache
def sqlite_options(php: str) -> tuple[str, ...]:
    """What the `php` command is to be told for the front door to have PDO SQLite:
    nothing if it has it on, or else to load it from the ext folder beside it,
    where PHP for Windows keeps it. Raises LocalError if it cannot have it, or the
    command cannot be run."""
    if _has_sqlite(php, ()):
        return ()
    found = Path(shutil.which(php) or php)
    options = (
        "-d",
        f"extension_dir={found.parent / 'ext'}",
        "-d",
        "extension=pdo_sqlite",
    )
    if _has_sqlite(php, options):
        return options
    raise LocalError(
        f"The front door needs PHP's PDO SQLite, which {php} does not have: turn "
        "on extension=pdo_sqlite in its php.ini."
    )


def _has_sqlite(php: str, options: tuple[str, ...]) -> bool:
    """Whether the `php` command, told `options`, has PDO SQLite on."""
    try:
        done = subprocess.run(
            [php, *options, "-m"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LocalError(f"Could not run PHP ({php}): {error}.") from error
    return "pdo_sqlite" in done.stdout.lower().split()


def _php_text(text: str) -> str:
    """`text` as it is written inside a PHP string in single quotes."""
    return text.replace("\\", "\\\\").replace("'", "\\'")
