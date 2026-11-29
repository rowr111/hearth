"""The hearth command line."""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import anthropic

from hearth import storage
from hearth.config import (
    DEFAULT_PACE,
    PROJECT_ROOT,
    ConfigError,
    load_config,
    parse_pace,
)
from hearth.logs import setup_logging
from hearth.loop import Loop
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.remembering.diary import Diary
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.lookups import Lookups
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.resident.character import Character
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.identity import Identity, IdentityError, load_resident
from hearth.resident.interests import Interests
from hearth.resident.knowhow import KnowHow
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.resident.threads import Threads
from hearth.resident.views import Views
from hearth.site.art import ArtError
from hearth.site.language import ENGLISH
from hearth.site.pages import load_page_context
from hearth.site.townmap import MapError
from hearth.site.townwords import load_town_words
from hearth.site.web import HOST, start_page_server
from hearth.storage import StorageError, load_state_value, save_state
from hearth.thinking.budget import Budget
from hearth.thinking.looking import ClaudeLooker, Looker, ScriptedLooker
from hearth.thinking.mind import ClaudeMind, Mind, ScriptedMind
from hearth.thinking.models import ModelsError, load_models
from hearth.thinking.providers.claude import ClaudeProvider
from hearth.thinking.reflection import ClaudeReflector, Reflector, ScriptedReflector
from hearth.thinking.translator import ClaudeTranslator, Glossary, Translator
from hearth.thinking.writer import ClaudeWriter, ScriptedWriter, Writer
from hearth.town.chores import Chores
from hearth.town.clock import SystemClock, TownClock, paces_from_json, paces_to_json
from hearth.town.finds import FINDS_FILE, Find, Finds, FindsError, load_finds
from hearth.town.happenings import HappeningsError, load_happenings
from hearth.town.weather import WeatherSource, open_meteo, weather_from_json
from hearth.town.world import Town, WorldError, load_town
from hearth.translations import Translations

TOWN_FILE = PROJECT_ROOT / "content" / "places.toml"
HAPPENINGS_FILE = PROJECT_ROOT / "content" / "happenings.toml"

DEFAULT_PORT = 8765

# Seconds to wait for one try at an API call. Choosing a move is tried again once at
# most (the SDK would try twice more), so the world waits at most about two minutes
# for a choice, and then carries on by itself.
API_TIMEOUT = 60.0
API_RETRIES = 1
# Writing takes the big model longer than choosing a move does. It is tried only once:
# a missed diary entry, letter, pin or note waits for another time, and a night's look
# back that could not be done is tried again later (see loop).
WRITING_TIMEOUT = 180.0
WRITING_RETRIES = 0

log = logging.getLogger("hearth")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (
        ArtError,
        ConfigError,
        FindsError,
        HappeningsError,
        IdentityError,
        MapError,
        ModelsError,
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
        "--pace",
        type=_pace,
        default=None,
        help=(
            "how many times as fast as real time the town runs, for this run "
            f"(default: HEARTH_PACE, or {DEFAULT_PACE:g}); for testing, 144 passes a "
            "town day every 10 minutes"
        ),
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
    models = load_models()
    conn = storage.connect(config.paths.database)
    try:
        log.info(
            "Data folder %s, schema version %d.",
            config.paths.root,
            storage.schema_version(conn),
        )
        # The town keeps its own, faster time; the allowance keeps to real time.
        real = SystemClock()
        pace = args.pace if args.pace is not None else config.pace
        clock = TownClock.carry_on(
            real, pace, paces_from_json(load_state_value(conn, "town clock"))
        )
        with conn:
            save_state(conn, "town clock", paces_to_json(clock), real.now())
        if args.mind == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
            print(
                "hearth: --mind claude needs ANTHROPIC_API_KEY. Put the key in .env and "
                "run: uv run --env-file .env hearth run --mind claude",
                file=sys.stderr,
            )
            return 1
        growth = Growth(conn)
        practice = Practice(conn)
        character = Character(conn, resident)
        nights = Nights(conn)
        finds = Finds(conn, finds_list)
        threads = Threads(conn, names=(resident.name, resident.keeper))
        interests = Interests(conn, names=(resident.name, resident.keeper))
        for name in interests.seed(resident.interests, clock.now()):
            log.info('Starting out interested in "%s".', name)
        letters = Letters(conn)
        board = Board(conn)
        crafts = Crafts(conn, town, real_time=clock.real_of)
        settled = Settled(conn, names=(resident.name, resident.keeper))
        views = Views(conn)
        mind: Mind = ScriptedMind()
        writer: Writer = ScriptedWriter()
        reflector: Reflector = ScriptedReflector()
        looker: Looker = ScriptedLooker()
        # With the scripted mind, nothing is translated: the pages stay in the
        # language things were written in.
        translator: Translator | None = None
        if args.mind == "claude":
            chosen = models.choose("claude", config.writing_model, config.routine_model)
            budget = Budget(
                conn, real, config.daily_allowance_usd, models.prices(chosen)
            )
            client = anthropic.Anthropic(timeout=API_TIMEOUT, max_retries=API_RETRIES)
            mind = ClaudeMind(
                ClaudeProvider(client, chosen.writing, chosen.routine),
                resident,
                Memory(conn, names=(resident.name, resident.keeper)),
                budget,
                growth=growth,
                diary=Diary(config.paths.diary, real_time=clock.real_of),
                character=character,
                nights=nights,
                finds=finds,
                threads=threads,
                interests=interests,
                practice=practice,
                knowledge=Knowledge(
                    town,
                    resident.keeper,
                    names=(resident.name, resident.keeper),
                    finds=finds,
                    letters=letters,
                    board=board,
                    practice=practice,
                    crafts=crafts,
                    settled=settled,
                    views=views,
                ),
            )
            writing = ClaudeProvider(
                client.with_options(
                    timeout=WRITING_TIMEOUT, max_retries=WRITING_RETRIES
                ),
                chosen.writing,
                chosen.routine,
            )
            writer = ClaudeWriter(writing, resident, budget, character=character)
            reflector = ClaudeReflector(writing, resident, budget)
            # Searching and reading pages takes a while, so a look-up waits as long
            # as writing does.
            looker = ClaudeLooker(writing, resident, budget, character=character)
            translator = ClaudeTranslator(
                writing, budget, _glossary(resident, town, finds_list)
            )
            log.info(
                "Daily allowance $%.2f; $%.4f spent today over %d calls.",
                config.daily_allowance_usd,
                budget.spent_today(),
                budget.calls_today(),
            )
            log.info(
                "Models: %s for writing, %s for the rest.",
                chosen.writing,
                chosen.routine,
            )
        weather = None
        asking: ThreadPoolExecutor | None = None
        if config.location is not None:
            # The weather is asked for on a thread of its own, so the town never
            # waits on the network.
            asking = ThreadPoolExecutor(max_workers=1, thread_name_prefix="weather")
            weather = WeatherSource(
                open_meteo(*config.location),
                known=weather_from_json(load_state_value(conn, "weather")),
                executor=asking,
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
            writer=writer,
            diary=Diary(config.paths.diary, real_time=clock.real_of),
            letters=letters,
            keeper=resident.keeper,
            resident_name=resident.name,
            board=board,
            growth=growth,
            reflector=reflector,
            character=character,
            nights=nights,
            finds=finds,
            threads=threads,
            interests=interests,
            crafts=crafts,
            weather=weather,
            happenings=happenings,
            chores=Chores(conn, town),
            practice=practice,
            know_how=KnowHow(conn, names=(resident.name, resident.keeper)),
            settled=settled,
            views=views,
            looker=looker,
            lookups=Lookups(conn),
            translator=translator,
            translations=Translations(
                conn,
                diary=Diary(config.paths.diary, real_time=clock.real_of),
                identity=resident,
                crafts=crafts,
            ),
        )
        log.info(
            "%s the %s is %s, with %d character lines and %d of its own. Mind: %s. "
            "Pace: %gx (a town day every %s). Port: %d.",
            resident.name,
            resident.species,
            loop.world.place.where,
            len(resident.lines),
            len(character.own_lines()),
            args.mind,
            pace,
            _real_span(timedelta(days=1) / pace),
            args.port,
        )
        context = load_page_context(
            config.paths.database,
            town,
            resident,
            clock,
            diary=Diary(config.paths.diary, real_time=clock.real_of),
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
            if asking is not None:
                asking.shutdown(wait=False, cancel_futures=True)
    finally:
        conn.close()
    return 0


def _glossary(resident: Identity, town: Town, finds: Sequence[Find]) -> Glossary:
    """The words the translator always uses: the town's places, activities and
    finds, English to Japanese (see townwords), and the resident's and the
    Keeper's names in Japanese (see the identity's [names.ja])."""
    words = load_town_words(town, finds)
    english, japanese = words[ENGLISH], words["ja"]
    terms = {
        english.places[key].name: place.name for key, place in japanese.places.items()
    }
    for label, activity in japanese.activities.items():
        terms[label] = activity.label
        terms[english.activities[label].doing] = activity.doing
    terms |= dict(japanese.finds)
    names = resident.names_in("ja")
    return Glossary(resident=names.name, keeper=names.keeper, terms=terms)


def _real_span(span: timedelta) -> str:
    """A span of real time in plain words: "6 hours", "10 minutes"."""
    hours = span.total_seconds() / 3600
    if hours >= 1:
        return f"{hours:g} hours" if hours != 1 else "hour"
    minutes = span.total_seconds() / 60
    return f"{minutes:.3g} minutes" if minutes != 1 else "minute"


def _pace(value: str) -> float:
    try:
        return parse_pace(value, "--pace")
    except ConfigError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _port(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    if port == 80:
        # Browsers leave port 80 out of the Host and Origin they send, so the
        # pages' checks of both would refuse every request.
        raise argparse.ArgumentTypeError("cannot be 80; try 8080")
    return port
