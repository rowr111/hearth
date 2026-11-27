"""The hearth command line."""

import argparse
import logging
import math
import os
import sys
from collections.abc import Sequence

import anthropic

from hearth import storage
from hearth.board import Board
from hearth.budget import Budget
from hearth.character import Character
from hearth.chores import Chores
from hearth.clock import SystemClock
from hearth.config import PROJECT_ROOT, ConfigError, load_config
from hearth.crafts import Crafts
from hearth.diary import Diary
from hearth.finds import Finds, FindsError, load_finds
from hearth.growth import Growth
from hearth.happenings import HappeningsError, load_happenings
from hearth.identity import IdentityError, load_resident
from hearth.interests import Interests
from hearth.letters import Letters
from hearth.logs import setup_logging
from hearth.loop import Loop
from hearth.memory import Memory
from hearth.mind import ClaudeMind, Mind, ScriptedMind
from hearth.nights import Nights
from hearth.pages import load_page_context
from hearth.reflection import ClaudeReflector, Reflector, ScriptedReflector
from hearth.storage import StorageError, load_state_value
from hearth.threads import Threads
from hearth.weather import WeatherSource, open_meteo, weather_from_json
from hearth.web import HOST, start_page_server
from hearth.world import WorldError, load_town
from hearth.writer import ClaudeWriter, ScriptedWriter, Writer

TOWN_FILE = PROJECT_ROOT / "content" / "places.toml"
FINDS_FILE = PROJECT_ROOT / "content" / "finds.toml"
HAPPENINGS_FILE = PROJECT_ROOT / "content" / "happenings.toml"

DEFAULT_PORT = 8765

# Seconds to wait for one API call, so the world is never stuck waiting for long.
API_TIMEOUT = 60.0
# Writing takes the big model longer than choosing a move does.
WRITING_TIMEOUT = 180.0

log = logging.getLogger("hearth")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (
        ConfigError,
        FindsError,
        HappeningsError,
        IdentityError,
        StorageError,
        WorldError,
    ) as error:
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
        choices=("claude", "scripted"),
        default="claude",
        help=(
            "who decides: claude spends API credit, within the daily allowance "
            "(default); scripted follows simple rules and costs nothing, for testing"
        ),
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
    town = load_town(TOWN_FILE)
    finds_list = load_finds(FINDS_FILE, town)
    happenings = load_happenings(HAPPENINGS_FILE, town)
    conn = storage.connect(config.paths.database)
    try:
        log.info(
            "Data folder %s, schema version %d.",
            config.paths.root,
            storage.schema_version(conn),
        )
        clock = SystemClock()
        if args.mind == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
            print(
                "hearth: --mind claude needs ANTHROPIC_API_KEY. Put the key in .env and "
                "run: uv run --env-file .env hearth run --mind claude",
                file=sys.stderr,
            )
            return 1
        growth = Growth(conn)
        character = Character(conn, resident)
        nights = Nights(conn)
        finds = Finds(conn, finds_list)
        threads = Threads(conn, names=(resident.name, resident.keeper))
        interests = Interests(conn, names=(resident.name, resident.keeper))
        for name in interests.seed(resident.interests, clock.now()):
            log.info('Starting out interested in "%s".', name)
        mind: Mind = ScriptedMind()
        writer: Writer = ScriptedWriter()
        reflector: Reflector = ScriptedReflector()
        if args.mind == "claude":
            budget = Budget(conn, clock, config.daily_allowance_usd)
            client = anthropic.Anthropic(timeout=API_TIMEOUT)
            mind = ClaudeMind(
                client,
                resident,
                Memory(conn),
                budget,
                growth=growth,
                diary=Diary(config.paths.diary),
                character=character,
                nights=nights,
                finds=finds,
                threads=threads,
                interests=interests,
            )
            writing_client = client.with_options(timeout=WRITING_TIMEOUT)
            writer = ClaudeWriter(writing_client, resident, budget, character=character)
            reflector = ClaudeReflector(writing_client, resident, budget)
            log.info(
                "Daily allowance $%.2f; $%.4f spent today over %d calls.",
                config.daily_allowance_usd,
                budget.spent_today(),
                budget.calls_today(),
            )
        weather = None
        if config.location is not None:
            weather = WeatherSource(
                open_meteo(*config.location),
                known=weather_from_json(load_state_value(conn, "weather")),
            )
            log.info("Weather: from Open-Meteo, once an hour.")
        else:
            log.info(
                "Weather: none (HEARTH_LATITUDE and HEARTH_LONGITUDE are not set)."
            )
        loop = Loop(
            conn,
            town,
            clock,
            mind,
            speed=args.speed,
            writer=writer,
            diary=Diary(config.paths.diary),
            letters=Letters(conn),
            keeper=resident.keeper,
            resident_name=resident.name,
            board=Board(conn),
            growth=growth,
            reflector=reflector,
            character=character,
            nights=nights,
            finds=finds,
            threads=threads,
            interests=interests,
            crafts=Crafts(conn, town),
            weather=weather,
            happenings=happenings,
            chores=Chores(conn, town, args.speed),
        )
        log.info(
            "%s the %s is %s, with %d character lines and %d of its own. Mind: %s. "
            "Speed: %gx. Port: %d.",
            resident.name,
            resident.species,
            loop.world.place.where,
            len(resident.lines),
            len(character.own_lines()),
            args.mind,
            args.speed,
            args.port,
        )
        context = load_page_context(
            config.paths.database,
            town,
            resident,
            clock,
            args.speed,
            diary=Diary(config.paths.diary),
            allowance=config.daily_allowance_usd,
        )
        try:
            server = start_page_server(context, args.port)
        except OSError as error:
            print(
                f"hearth: could not open the local page on port {args.port}: {error}",
                file=sys.stderr,
            )
            return 1
        log.info("Watch %s at http://%s:%d/", resident.name, HOST, server.server_port)
        log.info("Press Ctrl+C to stop.")
        try:
            loop.run()
        finally:
            server.shutdown()
            server.server_close()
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
