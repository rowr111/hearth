"""The hearth command line."""

import argparse
import logging
import os
import sqlite3
import sys
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from hearth import storage
from hearth.backups import Backups
from hearth.config import (
    DEFAULT_PACE,
    HOST,
    SEARCH_WAYS,
    Config,
    ConfigError,
    DataPaths,
    choose_search,
    load_config,
    load_front_door_host,
    parse_front_door,
    parse_pace,
    parse_search,
)
from hearth.frontdoor.deploy import DeployError, current_version, deploy
from hearth.frontdoor.devices import CODE_LASTS, DeviceError, Devices
from hearth.frontdoor.local import DEFAULT_PORT as DEFAULT_FRONT_DOOR_PORT
from hearth.frontdoor.local import LocalError, find_php, start_front_door
from hearth.frontdoor.owner_link import owner_link_here, owner_link_on_host
from hearth.frontdoor.secret import load_secret
from hearth.frontdoor.sending import Sender
from hearth.languages import ENGLISH
from hearth.logs import setup_logging
from hearth.loop import Loop
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.making.works import Works
from hearth.reading.books import Book, BooksError, Shelf, load_books
from hearth.reading.fetching import fetch_books
from hearth.remembering.diary import Diary
from hearth.remembering.knowledge import Knowledge
from hearth.remembering.lookups import Lookups
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.resident.beliefs import Beliefs
from hearth.resident.character import Character
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.identity import Identity, IdentityError, load_lines, load_resident
from hearth.resident.interests import Interests
from hearth.resident.knowhow import KnowHow
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.resident.threads import Threads
from hearth.resident.views import Views
from hearth.run_lock import RunLockError, hold_run_lock
from hearth.searching.opening import PageOpener
from hearth.searching.searxng import SearXNG
from hearth.site.art import ArtError, find_look
from hearth.site.context import load_page_context
from hearth.site.paths import APP_PAGES
from hearth.site.townmap import MapError
from hearth.site.townwords import load_town_words
from hearth.site.web import load_built_app, start_page_server
from hearth.storage import StorageError, load_state_value, save_state
from hearth.thinking.budget import Budget
from hearth.thinking.composing import Composer, ModelComposer, ScriptedComposer
from hearth.thinking.finder import Finder, ModelFinder, ScriptedFinder
from hearth.thinking.gift_ideas import IdeaMaker, ModelIdeaMaker
from hearth.thinking.happener import Happener, ModelHappener, ScriptedHappener
from hearth.thinking.looking import (
    Looker,
    ModelLooker,
    ScriptedLooker,
    SearchingLooker,
)
from hearth.thinking.mending import Mender, ModelMender, ScriptedMender
from hearth.thinking.mind import Mind, ModelMind, ScriptedMind
from hearth.thinking.models import ModelsError, ProviderSettings, load_models
from hearth.thinking.offering import ModelOfferer, Offerer, ScriptedOfferer
from hearth.thinking.painting import ModelPainter, Painter, ScriptedPainter
from hearth.thinking.providers.connect import connect
from hearth.thinking.reading import ModelReader, Reader, ScriptedReader
from hearth.thinking.reflection import ModelReflector, Reflector, ScriptedReflector
from hearth.thinking.revisiting import ModelRevisiter, Revisiter, ScriptedRevisiter
from hearth.thinking.screening import (
    ModelScreener,
    PictureScreener,
    Screener,
    ScriptedPictureScreener,
)
from hearth.thinking.tidying import ModelTidier, ScriptedTidier, Tidier
from hearth.thinking.translator import Glossary, ModelTranslator, Translator
from hearth.thinking.writer import ModelWriter, ScriptedWriter, Writer
from hearth.town.chores import Chores
from hearth.town.clock import (
    SystemClock,
    TownClock,
    paces_from_json,
    paces_to_json,
    town_moment,
)
from hearth.town.finds import FINDS_FILE, Find, Finds, FindsError, load_finds
from hearth.town.gifts import GIFTS_FILE, Gift, GiftsError, Offerings, load_gifts
from hearth.town.happenings import (
    HAPPENINGS_FILE,
    Happening,
    HappeningsError,
    load_happenings,
)
from hearth.town.weather import WeatherSource, open_meteo, weather_from_json
from hearth.town.world import Town, WorldError, load_town
from hearth.translations import Translations

DEFAULT_PORT = 8765
DEFAULT_PUBLIC_PORT = 8766

# Seconds to wait for one try at an API call. A call that runs out of time is not
# tried again (see outbound for what is), so the world waits at most about a minute
# for a choice, and then carries on by itself.
API_TIMEOUT = 60.0
# Writing takes the big model longer than choosing a move does. It is not tried again
# when it runs out of time: a missed diary entry, letter, pin or note waits for
# another time, and a night's look back that could not be done is tried again later
# (see loop).
WRITING_TIMEOUT = 180.0
# Painting takes the big model longer still: a whole painting, after thinking it
# over. It is not tried again when it runs out of time either: a painting that did not
# come waits for another go.
PAINTING_TIMEOUT = 300.0
# Making up a tune takes it a while too, if not as long as a painting: not tried
# again when it runs out of time, as well.
COMPOSING_TIMEOUT = 240.0

log = logging.getLogger("hearth")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (
        ArtError,
        BooksError,
        ConfigError,
        FindsError,
        GiftsError,
        HappeningsError,
        IdentityError,
        MapError,
        ModelsError,
        RunLockError,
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
        choices=("model", "scripted"),
        default="model",
        help=(
            "who decides: model asks the provider HEARTH_PROVIDER chooses in .env, "
            "within the daily allowance (default); scripted follows simple rules and "
            "costs nothing, for testing"
        ),
    )
    run.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"port for the local page on 127.0.0.1 (default {DEFAULT_PORT})",
    )
    run.add_argument(
        "--public-port",
        type=_port,
        default=DEFAULT_PUBLIC_PORT,
        help=(
            "port for the public view, what anyone watching sees, on 127.0.0.1 "
            f"(default {DEFAULT_PUBLIC_PORT})"
        ),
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
    run.add_argument(
        "--search",
        type=_search,
        default=None,
        metavar="{" + ",".join(SEARCH_WAYS) + "}",
        help=(
            "how it looks things up at the old terminal, for this run (default: "
            "HEARTH_SEARCH, or Claude's own web search if the provider is Claude, "
            "else SearXNG if HEARTH_SEARXNG_ADDRESS is set): claude uses Claude's "
            "own web search, searxng searches through SearXNG"
        ),
    )
    run.add_argument(
        "--front-door",
        type=_front_door,
        default=None,
        metavar="URL",
        help=(
            "the front door's address, to send it what visitors see, for this run "
            "(default: HEARTH_FRONT_DOOR_URL, or none), such as "
            f"http://{HOST}:{DEFAULT_FRONT_DOOR_PORT} for the one `hearth "
            "front-door serve` runs"
        ),
    )
    run.set_defaults(handler=_run)

    front_door = commands.add_parser(
        "front-door", help="the front door, the website anyone outside visits"
    )
    doors = front_door.add_subparsers(dest="action", required=True)
    deploy_door = doors.add_parser(
        "deploy",
        help=(
            "copy the front door's code to its web host over SSH, as .env's "
            "HEARTH_FRONT_DOOR_* settings say"
        ),
    )
    deploy_door.set_defaults(handler=_deploy_front_door)
    serve_door = doors.add_parser(
        "serve",
        help=(
            "run the front door on this machine, with PHP's own server, to send it "
            "what visitors see before it goes live"
        ),
    )
    serve_door.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_FRONT_DOOR_PORT,
        help=f"port for it on {HOST} (default {DEFAULT_FRONT_DOOR_PORT})",
    )
    serve_door.set_defaults(handler=_serve_front_door)
    owner_link = doors.add_parser(
        "owner-link",
        help=(
            "make your link to the front door anew, and print it: the one before "
            "stops, and logs out every device it logged in"
        ),
    )
    owner_link.add_argument(
        "--host",
        action="store_true",
        help=(
            "make it on the front door on its web host, over SSH, for the website's "
            "address (HEARTH_FRONT_DOOR_ADDRESS), as .env's HEARTH_FRONT_DOOR_* "
            "settings say (default: the one run here)"
        ),
    )
    owner_link.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_FRONT_DOOR_PORT,
        help=(
            f"the port the front door run here answers at, on {HOST} (default "
            f"{DEFAULT_FRONT_DOOR_PORT})"
        ),
    )
    owner_link.set_defaults(handler=_owner_link)
    pair_device = doors.add_parser(
        "pair-device",
        help=(
            "make a code to pair a device you use at the front door, so your forms "
            "from it are taken: type it into the Friends page's This device card "
            "there within ten minutes"
        ),
    )
    pair_device.add_argument(
        "name", help='a name for the device, to know it by ("phone", say)'
    )
    pair_device.set_defaults(handler=_pair_device)
    devices = doors.add_parser(
        "devices",
        help="list the devices paired, and those whose codes wait to be typed in",
    )
    devices.set_defaults(handler=_devices)
    forget_device = doors.add_parser(
        "forget-device",
        help="forget a paired device (a lost phone, say): its forms are refused",
    )
    forget_device.add_argument("name", help="the device's name")
    forget_device.set_defaults(handler=_forget_device)

    books = commands.add_parser("books", help="the books on the den's bookshelf")
    shelf = books.add_subparsers(dest="action", required=True)
    fetch_shelf = shelf.add_parser(
        "fetch",
        help=(
            "fetch the books listed in content/books.toml into the data folder, "
            "once, so reading never touches the web; those already fetched are "
            "let be"
        ),
    )
    fetch_shelf.set_defaults(handler=_fetch_books)
    return parser


def _fetch_books(args: argparse.Namespace) -> int:
    """Fetch the books on the shelf that are not fetched yet, saying how each went."""
    config = load_config()
    books = load_books()
    print(f"Fetching into {config.paths.books}, a few seconds apart.")
    failed = fetch_books(books, config.paths.books)
    if failed:
        print(f"{failed} could not be fetched: run this again later for those.")
        return 1
    print("The shelf is full.")
    return 0


def _deploy_front_door(args: argparse.Namespace) -> int:
    """Deploy the front door to its web host, and say what its health check
    answers there."""
    host = load_front_door_host()
    version = current_version()
    print(f"Deploying the front door ({version}) to {host.login}...")
    try:
        answer = deploy(host, version)
    except DeployError as error:
        print(f"hearth: {error}", file=sys.stderr)
        return 1
    print(f"Deployed. Its health check says: {answer}")
    return 0


def _owner_link(args: argparse.Namespace) -> int:
    """Make the owner's link to the front door anew (see frontdoor.owner_link), on
    the one run here or, with --host, on its web host, and print it."""
    config = load_config()
    try:
        if args.host:
            host = load_front_door_host()
            if host.address is None:
                print(
                    "hearth: making your link on the host needs "
                    "HEARTH_FRONT_DOOR_ADDRESS, the website's own address.",
                    file=sys.stderr,
                )
                return 1
            link = owner_link_on_host(host, host.address)
        else:
            php = _local_php()
            if php is None:
                return 1
            address = f"http://{HOST}:{args.port}"
            link = owner_link_here(php, config.paths.front_door, address)
    except (DeployError, LocalError) as error:
        print(f"hearth: {error}", file=sys.stderr)
        return 1
    print(
        "Your link to the front door. It is shown only now, so keep it, and keep it "
        "to yourself; making another stops this one, and logs out every device it "
        f"logged in.\n  {link}"
    )
    return 0


def _pair_device(args: argparse.Namespace) -> int:
    """Make a code to pair a device named as asked (see frontdoor.devices), and
    print it."""
    with _owner_devices() as devices:
        try:
            code = devices.new_code(args.name, datetime.now().astimezone())
        except DeviceError as error:
            print(f"hearth: {error}", file=sys.stderr)
            return 1
    minutes = int(CODE_LASTS.total_seconds() // 60)
    print(
        f'A code to pair "{args.name.strip()}", for the next {minutes} minutes. On '
        "the device, log in at the front door, open Friends, and type it into the "
        f"This device card:\n  {code}"
    )
    return 0


def _devices(args: argparse.Namespace) -> int:
    """List the devices paired, and those whose codes wait to be typed in."""
    now = datetime.now().astimezone()
    with _owner_devices() as devices:
        everyone = devices.everyone(now)
    if not everyone:
        print(
            "No device is paired. Pair one with:\n"
            "  uv run --env-file .env hearth front-door pair-device NAME"
        )
    for device in everyone:
        if device.paired_at is None:
            until = _shown_time(device.made_at + CODE_LASTS)
            print(f"{device.name}: its code waits to be typed in, until {until}")
        else:
            used = _shown_time(device.used_at) if device.used_at else "never"
            print(
                f"{device.name}: paired {_shown_time(device.paired_at)}, "
                f"last used {used}"
            )
    return 0


def _forget_device(args: argparse.Namespace) -> int:
    """Forget the device named as asked, so its forms are refused."""
    with _owner_devices() as devices:
        forgotten = devices.forget(args.name)
    if not forgotten:
        print(f'hearth: no device is named "{args.name.strip()}".', file=sys.stderr)
        return 1
    print(f'Forgot "{args.name.strip()}": hearth takes no more of your forms from it.')
    return 0


@contextmanager
def _owner_devices() -> Iterator[Devices]:
    """The owner's devices at the front door, in the database, closed after."""
    config = load_config()
    config.paths.create()
    with closing(
        storage.connect(config.paths.database, backups=config.paths.backups)
    ) as conn:
        yield Devices(conn)


def _shown_time(moment: datetime) -> str:
    """A moment as the commands show it: in this machine's time zone, to the
    minute."""
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def _local_php() -> str | None:
    """The PHP command for the front door run here, or None, having said that one
    is needed."""
    php = find_php()
    if php is None:
        print(
            "hearth: running the front door here needs PHP: put php on the PATH, or "
            "set HEARTH_PHP to its command.",
            file=sys.stderr,
        )
    return php


def _serve_front_door(args: argparse.Namespace) -> int:
    """Run the front door on this machine (see frontdoor.local) until Ctrl+C."""
    config = load_config()
    php = _local_php()
    if php is None:
        return 1
    secret = load_secret(config.paths.front_door_secret)
    try:
        server = start_front_door(php, config.paths.front_door, secret, args.port)
    except LocalError as error:
        print(f"hearth: {error}", file=sys.stderr)
        return 1
    address = f"http://{HOST}:{args.port}"
    print(
        f"The front door is at {address}/, and keeps what it is sent in "
        f"{config.paths.front_door}. Send it what visitors see with:\n"
        f"  uv run --env-file .env hearth run --front-door {address}\n"
        "Press Ctrl+C to stop.",
        # Said at once, as the front door then runs until stopped.
        flush=True,
    )
    try:
        return server.wait()
    except KeyboardInterrupt:
        server.terminate()
        server.wait()
        return 0


def _run(args: argparse.Namespace) -> int:
    """Run hearth, as the only one on its data folder (see run_lock)."""
    config = load_config()
    config.paths.create()
    with hold_run_lock(config.paths.run_lock):
        return _run_alone(args, config)


def _run_alone(args: argparse.Namespace, config: Config) -> int:
    setup_logging(config.paths.logs)
    resident = load_resident(config.paths.identity)
    # Its look: one the owner drew beside the identity file, or one hearth has.
    look = find_look(resident.look, resident.species, beside=config.paths.identity)
    town = load_town()
    finds_list = load_finds(FINDS_FILE, town)
    gifts_list = load_gifts(GIFTS_FILE)
    happenings = load_happenings(HAPPENINGS_FILE, town)
    books = load_books()
    models = load_models()
    # The provider and models the model mind thinks with, checked before anything
    # starts: listed, priced, reachable somewhere, and with its key set if it needs
    # one.
    chosen = (
        models.choose(
            config.provider,
            config.writing_model,
            config.routine_model,
            config.provider_address,
        )
        if args.mind == "model"
        else None
    )
    if chosen is not None and chosen.key and not os.environ.get(chosen.key):
        print(
            f"hearth: the {chosen.name} provider needs {chosen.key}. Put the key in "
            ".env and run: uv run --env-file .env hearth run",
            file=sys.stderr,
        )
        return 1
    conn = storage.connect(config.paths.database, backups=config.paths.backups)
    try:
        log.info(
            "Data folder %s, schema version %d.",
            config.paths.root,
            storage.schema_version(conn),
        )
        # The town keeps its own, faster time; the allowance keeps to real time. It
        # carries on from where it stopped: no town time passes while it is off.
        real = SystemClock()
        pace = args.pace if args.pace is not None else config.pace
        stopped = load_state_value(conn, "town time") or {}
        stopped_at = datetime.fromisoformat(stopped["at"]) if "at" in stopped else None
        clock = TownClock.carry_on(
            real,
            pace,
            paces_from_json(load_state_value(conn, "town clock")),
            stopped_at,
        )
        if "real" in stopped:
            off = real.now() - datetime.fromisoformat(stopped["real"])
            log.info(
                "The town carries on from %s, where it stopped %d real minutes ago.",
                town_moment(clock.now()),
                off.total_seconds() // 60,
            )
        save_state(conn, "town clock", paces_to_json(clock), real.now())
        records = _open_records(
            conn, config.paths, town, resident, clock, finds_list, books
        )
        # The owner's lines are read once, into a new database, and are its from then.
        if not records.character.seeded():
            lines = load_lines(config.paths.identity)
            records.character.seed(lines, clock.now())
            log.info("Starting out with the %d lines of the lines file.", len(lines))
        for name in records.interests.seed(resident.interests, clock.now()):
            log.info('Starting out interested in "%s".', name)
        waiting = records.translations.track()
        log.info("Texts waiting to be translated: %d.", waiting)
        thinkers = _scripted_thinkers(happenings, records.finds, gifts_list)
        if chosen is not None:
            budget = Budget(
                conn, real, config.daily_allowance_usd, models.prices(chosen)
            )
            thinkers = _model_thinkers(
                chosen,
                budget,
                resident,
                town,
                happenings,
                finds_list,
                gifts_list,
                records,
                args.search or config.search,
                config.searxng_address,
            )
            log.info(
                "Daily allowance $%.2f; $%.4f spent today over %d calls.",
                config.daily_allowance_usd,
                budget.spent_today(),
                budget.calls_today(),
            )
            log.info(
                "Provider: %s%s; models: %s for writing, %s for the rest.",
                chosen.name,
                f" at {chosen.address}" if chosen.address else "",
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
        log.info(
            "Look: %s, %s.",
            look.stem,
            "the owner's own" if look.parent == config.paths.identity else "hearth's",
        )
        # What sends the front door what visitors see, if it has one, made below, as
        # it needs the page context, which needs the loop; the loop asks it who is
        # watching there, so each friend is offered gifts of their own.
        sender: Sender | None = None
        loop = Loop(
            conn,
            town,
            clock,
            thinkers.mind,
            writer=thinkers.writer,
            diary=records.diary,
            letters=records.letters,
            keeper=resident.keeper,
            resident_name=resident.name,
            board=records.board,
            growth=records.growth,
            reflector=thinkers.reflector,
            character=records.character,
            nights=records.nights,
            finds=records.finds,
            finder=thinkers.finder,
            threads=records.threads,
            interests=records.interests,
            crafts=records.crafts,
            weather=weather,
            happener=thinkers.happener,
            chores=records.chores,
            practice=records.practice,
            know_how=records.know_how,
            settled=records.settled,
            views=records.views,
            looker=thinkers.looker,
            lookups=records.lookups,
            works=records.works,
            shelf=records.shelf,
            reader=thinkers.reader,
            tidier=thinkers.tidier,
            painter=thinkers.painter,
            picture_screener=thinkers.picture_screener,
            paintings_folder=config.paths.paintings,
            composer=thinkers.composer,
            mender=thinkers.mender,
            revisiter=thinkers.revisiter,
            screener=thinkers.screener,
            translator=thinkers.translator,
            translations=records.translations,
            offerings=records.offerings,
            offerer=thinkers.offerer,
            idea_maker=thinkers.idea_maker,
            watching=lambda: sender.watching() if sender is not None else frozenset(),
            backups=Backups(config.paths),
        )
        log.info(
            "%s the %s is %s, with %d character lines and %d of its own. Mind: %s. "
            "Pace: %gx (a town day every %s). Port: %d.",
            resident.name,
            resident.species,
            loop.world.place.where,
            len(records.character.owners_lines()),
            len(records.character.own_lines()),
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
            diary=records.diary,
            allowance=config.daily_allowance_usd,
            look=look,
            books=books,
            books_folder=config.paths.books,
            paintings_folder=config.paths.paintings,
            able=loop,
            friends=config.friends,
            weather=config.location is not None,
            weather_places=config.weather_places,
            searching=thinkers.looker is not None,
        )
        app = load_built_app()
        if app is None:
            log.info(
                "The app is not built, so hearth shows its own pages instead (see "
                "the README to build it)."
            )
        else:
            log.info("The app is built, and shows %s.", ", ".join(sorted(APP_PAGES)))
        # The front door, if it has one, is sent what visitors see, the app with it.
        front_door = args.front_door or config.front_door
        if front_door is not None:
            if app is None:
                log.warning(
                    "The app is not built, so the front door at %s is sent nothing.",
                    front_door,
                )
            else:
                secret = load_secret(config.paths.front_door_secret)
                sender = Sender(front_door, secret, context, app)
        try:
            server = start_page_server(context, args.port, app)
        except OSError as error:
            print(
                f"hearth: could not open the local page on port {args.port}: {error}",
                file=sys.stderr,
            )
            return 1
        # The public view, what anyone watching sees, on a second port, so it can
        # be seen here as it will be seen from outside.
        try:
            public = start_page_server(
                replace(context, visitor=True), args.public_port, app
            )
        except OSError as error:
            server.shutdown()
            server.server_close()
            print(
                "hearth: could not open the public view on port "
                f"{args.public_port}: {error}",
                file=sys.stderr,
            )
            return 1
        log.info("Watch %s at http://%s:%d/", resident.name, HOST, server.server_port)
        log.info("What visitors will see is at http://%s:%d/", HOST, public.server_port)
        if sender is not None:
            sender.start()
            log.info("The front door at %s is sent what visitors see.", front_door)
        log.info("Press Ctrl+C to stop.")
        try:
            loop.run()
        finally:
            if sender is not None:
                sender.stop()
            for page_server in (server, public):
                page_server.shutdown()
                page_server.server_close()
            if asking is not None:
                asking.shutdown(wait=False, cancel_futures=True)
    finally:
        conn.close()
    return 0


@dataclass(frozen=True, slots=True)
class Records:
    """The tables hearth keeps, opened once for a run, and the diary; with what the
    model mind knows from them (`knowledge`, see remembering.knowledge) and its own
    `memory` (the loop keeps one of its own, which knows its mood)."""

    growth: Growth
    beliefs: Beliefs
    practice: Practice
    character: Character
    nights: Nights
    finds: Finds
    offerings: Offerings
    threads: Threads
    interests: Interests
    letters: Letters
    people: People
    board: Board
    crafts: Crafts
    settled: Settled
    views: Views
    chores: Chores
    know_how: KnowHow
    lookups: Lookups
    works: Works
    shelf: Shelf
    diary: Diary
    translations: Translations
    knowledge: Knowledge
    memory: Memory


def _open_records(
    conn: sqlite3.Connection,
    paths: DataPaths,
    town: Town,
    resident: Identity,
    clock: TownClock,
    finds: Sequence[Find],
    books: Sequence[Book],
) -> Records:
    """The tables hearth keeps, opened once for the run (see Records): `finds` are
    the listed finds, and `books` those on the den's bookshelf."""
    names = (resident.name, resident.keeper)
    diary = Diary(paths.diary, real_time=clock.real_of)
    found = Finds(conn, finds)
    practice = Practice(conn)
    letters = Letters(conn)
    # No one may take its name, or the owner's, in any language, as their own.
    people = People(conn, taken=resident.names_taken())
    board = Board(conn)
    crafts = Crafts(conn, town, real_time=clock.real_of)
    settled = Settled(conn, names=names)
    views = Views(conn)
    return Records(
        growth=Growth(conn),
        beliefs=Beliefs(conn),
        practice=practice,
        character=Character(conn, resident),
        nights=Nights(conn),
        finds=found,
        offerings=Offerings(conn),
        threads=Threads(conn, names=names),
        interests=Interests(conn, names=names),
        letters=letters,
        people=people,
        board=board,
        crafts=crafts,
        settled=settled,
        views=views,
        chores=Chores(conn, town),
        know_how=KnowHow(conn, names=names),
        lookups=Lookups(conn),
        works=Works(conn),
        shelf=Shelf(conn, books, paths.books),
        diary=diary,
        translations=Translations(conn, diary=diary, crafts=crafts),
        knowledge=Knowledge(
            town,
            resident.keeper,
            names=names,
            finds=found,
            letters=letters,
            board=board,
            practice=practice,
            crafts=crafts,
            settled=settled,
            views=views,
            people=people,
        ),
        memory=Memory(conn, names=names),
    )


@dataclass(frozen=True, slots=True)
class Thinkers:
    """What the resident thinks with: by simple rules (see _scripted_thinkers), or
    with the models (see _model_thinkers). Without a `looker`, the old terminal is
    not offered; without an `idea_maker`, the day's gifts are made without the day's
    ideas; without a `translator`, the pages stay in the language things were
    written in; and without a `screener`, friends' notes wait unchecked."""

    mind: Mind
    writer: Writer
    reflector: Reflector
    looker: Looker | None
    reader: Reader
    tidier: Tidier
    painter: Painter
    picture_screener: PictureScreener
    composer: Composer
    mender: Mender
    revisiter: Revisiter
    happener: Happener
    finder: Finder
    offerer: Offerer
    idea_maker: IdeaMaker | None
    translator: Translator | None
    screener: Screener | None


def _scripted_thinkers(
    happenings: Sequence[Happening], finds: Finds, gifts: Sequence[Gift]
) -> Thinkers:
    """What the scripted mind thinks with: simple rules, for free."""
    return Thinkers(
        mind=ScriptedMind(),
        writer=ScriptedWriter(),
        reflector=ScriptedReflector(),
        looker=ScriptedLooker(),
        reader=ScriptedReader(),
        tidier=ScriptedTidier(),
        # With the scripted mind, the painter's plain paintings are its own, and
        # pass their check.
        painter=ScriptedPainter(),
        picture_screener=ScriptedPictureScreener(),
        composer=ScriptedComposer(),
        mender=ScriptedMender(),
        revisiter=ScriptedRevisiter(),
        # With the scripted mind, what happens and what it comes across come from
        # the lists.
        happener=ScriptedHappener(happenings),
        finder=ScriptedFinder(finds),
        # So do the gifts visitors may leave, with no ideas to make them with.
        offerer=ScriptedOfferer(gifts),
        idea_maker=None,
        # With the scripted mind, nothing is translated: the pages stay in the
        # language things were written in.
        translator=None,
        # With the scripted mind, nothing is checked: friends' notes wait for the
        # owner.
        screener=None,
    )


def _model_thinkers(
    chosen: ProviderSettings,
    budget: Budget,
    resident: Identity,
    town: Town,
    happenings: Sequence[Happening],
    finds: Sequence[Find],
    gifts: Sequence[Gift],
    records: Records,
    search: str | None,
    searxng_address: str | None,
) -> Thinkers:
    """What the model mind thinks with: the `chosen` provider's models, within
    `budget`, looking things up as `search` chooses (see config's choose_search).
    `finds` are the listed finds, for the translator's glossary, and `gifts` the
    listed gifts, for when the model cannot make up the day's."""
    character = records.character
    quick = connect(chosen, API_TIMEOUT)
    writing = connect(chosen, WRITING_TIMEOUT)
    # Searching and reading pages takes a while, so a look-up waits as long
    # as writing does. With no way to search, the old terminal is not
    # offered; with the scripted mind it is offered but stays quiet.
    way = choose_search(search, chosen.name, writing.can_look_up, searxng_address)
    looker: Looker | None
    if way == "claude":
        looker = ModelLooker(writing, resident, budget, character=character)
        log.info("Look-ups: with Claude's own web search.")
    elif way == "searxng" and searxng_address is not None:
        looker = SearchingLooker(
            writing,
            resident,
            budget,
            SearXNG(searxng_address),
            PageOpener(),
            character=character,
        )
        log.info("Look-ups: through SearXNG at %s.", searxng_address)
    else:
        # No way to search: the old terminal is not offered (see loop).
        looker = None
        log.info(
            "Look-ups: off (the %s provider cannot search, and "
            "HEARTH_SEARXNG_ADDRESS is not set).",
            chosen.name,
        )
    # A note is checked in a moment, as a move is chosen, and so is a
    # painting.
    screener = ModelScreener(quick, resident, budget)
    return Thinkers(
        mind=ModelMind(
            quick,
            resident,
            records.memory,
            budget,
            beliefs=records.beliefs,
            diary=records.diary,
            character=character,
            nights=records.nights,
            finds=records.finds,
            threads=records.threads,
            interests=records.interests,
            practice=records.practice,
            knowledge=records.knowledge,
            people=records.people,
        ),
        writer=ModelWriter(writing, resident, budget, character=character),
        reflector=ModelReflector(writing, resident, budget),
        looker=looker,
        # A few pages and a sentence or two on them: the small model reads.
        reader=ModelReader(writing, resident, budget, character=character),
        # Filing its writing in its folders: the small model too.
        tidier=ModelTidier(writing, resident, budget, character=character),
        # And choosing what to take in from the gallery's bench, and taking it
        # in, a picture included.
        revisiter=ModelRevisiter(writing, resident, budget, character=character),
        painter=ModelPainter(
            connect(chosen, PAINTING_TIMEOUT),
            resident,
            budget,
            character=character,
        ),
        picture_screener=screener,
        composer=ModelComposer(
            connect(chosen, COMPOSING_TIMEOUT),
            resident,
            budget,
            character=character,
        ),
        # A happening, or a find, is made up in a moment, as a move is chosen.
        happener=ModelHappener(
            quick, resident.species, budget, happenings, resident.town
        ),
        finder=ModelFinder(
            quick, resident.species, budget, records.finds, resident.town
        ),
        # And the day's gifts, once a real day for the owner and each friend who
        # visits.
        offerer=ModelOfferer(quick, resident.species, budget, gifts, resident.town),
        # The big model thinks up the ideas they are made with, once a real day.
        idea_maker=ModelIdeaMaker(writing, resident.species, budget, resident.town),
        # So is a choice at the shelf of half-mended things, as a go finishes.
        mender=ModelMender(quick, resident, budget, character=character),
        translator=ModelTranslator(writing, budget, _glossary(resident, town, finds)),
        screener=screener,
    )


def _glossary(resident: Identity, town: Town, finds: Sequence[Find]) -> Glossary:
    """The words the translator always uses: the town's places, activities and
    finds, English to Japanese (see townwords), the town's own name if it has one,
    and the resident's and the Keeper's names in Japanese (see the identity's
    [names.ja])."""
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
    if resident.town and names.town:
        terms[resident.town] = names.town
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


def _front_door(value: str) -> str | None:
    try:
        return parse_front_door(value, "--front-door")
    except ConfigError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _search(value: str) -> str | None:
    try:
        return parse_search(value, "--search")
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
