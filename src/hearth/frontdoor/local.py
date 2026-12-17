"""The front door run on this machine with PHP's own server, to try it before it
goes live. Its secret is passed in its environment, never written in its settings;
PDO SQLite is turned on if it is off, as in PHP for Windows."""

import functools
import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

from hearth.config import HOST, given
from hearth.errors import HearthError
from hearth.frontdoor.deploy import FRONT_DOOR

DEFAULT_PORT = 8780
# Where the front door's settings point it to, and where its PHP finds the secret.
CONFIG_VARIABLE = "HEARTH_FRONT_DOOR_CONFIG"
SECRET_VARIABLE = "HEARTH_FRONT_DOOR_SECRET"

# Its settings file.
CONFIG = """<?php

// The local front door's settings, made again each time hearth starts it. Its
// secret comes from its environment, never from here.
return [
    'src' => '{src}',
    'data' => __DIR__,
    'secret' => (string) getenv('{secret}'),
];
"""


class LocalError(HearthError):
    """The front door cannot be run on this machine."""


def find_php(environ: Mapping[str, str] = os.environ) -> str | None:
    """The PHP command: HEARTH_PHP, or else php on the PATH, if either."""
    return given(environ.get("HEARTH_PHP")) or shutil.which("php")


def start_front_door(
    php: str,
    folder: Path,
    secret: str,
    port: int = DEFAULT_PORT,
    front_door: Path = FRONT_DOOR,
) -> subprocess.Popen[bytes]:
    """Start the front door on 127.0.0.1 at `port`, its settings and data in
    `folder`; terminate() stops it. Raises LocalError if `php` cannot run it."""
    options = sqlite_options(php)
    config = write_config(folder, front_door)
    public = front_door / "public"
    return subprocess.Popen(
        [
            php,
            *options,
            # Without the request log: a watching browser asks every second.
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
    """Write the local front door's settings in `folder`: their file."""
    folder.mkdir(parents=True, exist_ok=True)
    config = folder / "config.php"
    src = _php_text((front_door / "src").as_posix())
    config.write_text(CONFIG.format(src=src, secret=SECRET_VARIABLE), encoding="utf-8")
    return config


@functools.cache
def sqlite_options(php: str) -> tuple[str, ...]:
    """What `php` is told for PDO SQLite: nothing, or to load it from the ext folder
    beside it, where PHP for Windows keeps it; LocalError if it cannot have it."""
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
