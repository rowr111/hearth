"""The hearth command line."""

import argparse
import logging
import math
import sys
from collections.abc import Sequence

from hearth import storage
from hearth.config import ConfigError, load_config
from hearth.identity import IdentityError, load_resident
from hearth.logs import setup_logging
from hearth.storage import StorageError

DEFAULT_PORT = 8765

log = logging.getLogger("hearth")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, IdentityError, StorageError) as error:
        print(f"hearth: {error}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hearth", description="A warm place where a small creature lives."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run the world and the local page")
    run.add_argument(
        "--mind",
        choices=("scripted", "claude"),
        default="scripted",
        help="who decides: simple free rules (default), or Claude, which spends credit",
    )
    run.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"port for the local page on 127.0.0.1 (default {DEFAULT_PORT})",
    )
    run.add_argument(
        "--speed",
        type=_speed,
        default=1.0,
        help="development only: run activities and needs this many times faster",
    )
    run.set_defaults(handler=_run)
    return parser


def _run(args: argparse.Namespace) -> int:
    config = load_config()
    config.paths.create()
    setup_logging(config.paths.logs)
    resident = load_resident(config.paths.identity)
    conn = storage.connect(config.paths.database)
    try:
        log.info(
            "Data folder %s, schema version %d.",
            config.paths.root,
            storage.schema_version(conn),
        )
        log.info(
            "%s the %s is home, with %d character lines. Mind: %s. Speed: %gx. Port: %d.",
            resident.name,
            resident.species,
            len(resident.lines),
            args.mind,
            args.speed,
            args.port,
        )
        log.info("The world is not built yet, so there is nothing more to run.")
    finally:
        conn.close()
    return 0


def _port(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return port


def _speed(value: str) -> float:
    speed = float(value)
    if not (math.isfinite(speed) and speed > 0):
        raise argparse.ArgumentTypeError("must be a number more than 0")
    return speed
