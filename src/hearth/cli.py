"""The hearth command line."""

import argparse
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime

from hearth import storage
from hearth.config import (
    DEFAULT_PACE,
    HOST,
    ConfigError,
    SearchWay,
    load_config,
    load_front_door_host,
    parse_front_door,
    parse_pace,
    parse_search,
)
from hearth.errors import HearthError
from hearth.frontdoor.deploy import current_version, deploy
from hearth.frontdoor.devices import CODE_LASTS, Devices
from hearth.frontdoor.local import DEFAULT_PORT as DEFAULT_FRONT_DOOR_PORT
from hearth.frontdoor.local import find_php, start_front_door
from hearth.frontdoor.owner_link import owner_link_here, owner_link_on_host
from hearth.frontdoor.secret import load_secret
from hearth.reading.books import load_books
from hearth.reading.fetching import fetch_books
from hearth.run import run
from hearth.run_lock import hold_run_lock

DEFAULT_PORT = 8765
DEFAULT_PUBLIC_PORT = 8766


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except HearthError as error:
        print(f"hearth: {error}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hearth", description="A warm place where a small creature lives."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    _run_arguments(commands.add_parser("run", help="run the world and the local page"))
    _front_door_commands(
        commands.add_parser(
            "front-door", help="the front door, the website anyone outside visits"
        )
    )
    _books_commands(
        commands.add_parser("books", help="the books on the den's bookshelf")
    )
    return parser


def _run_arguments(parser: argparse.ArgumentParser) -> None:
    """The options `hearth run` takes."""
    parser.add_argument(
        "--mind",
        choices=("model", "scripted"),
        default="model",
        help=(
            "who decides: model asks the provider HEARTH_PROVIDER chooses in .env, "
            "within the daily allowance (default); scripted follows simple rules and "
            "costs nothing, for testing"
        ),
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"port for the local page on 127.0.0.1 (default {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--public-port",
        type=_port,
        default=DEFAULT_PUBLIC_PORT,
        help=(
            "port for the public view, what anyone watching sees, on 127.0.0.1 "
            f"(default {DEFAULT_PUBLIC_PORT})"
        ),
    )
    parser.add_argument(
        "--pace",
        type=_argument_type(parse_pace, "--pace"),
        default=None,
        help=(
            "how many times as fast as real time the town runs, for this run "
            f"(default: HEARTH_PACE, or {DEFAULT_PACE:g}); for testing, 144 passes a "
            "town day every 10 minutes"
        ),
    )
    parser.add_argument(
        "--search",
        type=_argument_type(parse_search, "--search"),
        default=None,
        metavar="{" + ",".join(SearchWay) + "}",
        help=(
            "how it looks things up at the old terminal, for this run (default: "
            "HEARTH_SEARCH, or Claude's own web search if the provider is Claude, "
            "else SearXNG if HEARTH_SEARXNG_ADDRESS is set): claude uses Claude's "
            "own web search, searxng searches through SearXNG"
        ),
    )
    parser.add_argument(
        "--front-door",
        type=_argument_type(parse_front_door, "--front-door"),
        default=None,
        metavar="URL",
        help=(
            "the front door's address, to send it what visitors see, for this run "
            "(default: HEARTH_FRONT_DOOR_URL, or none), such as "
            f"http://{HOST}:{DEFAULT_FRONT_DOOR_PORT} for the one `hearth "
            "front-door serve` runs"
        ),
    )
    parser.set_defaults(handler=_run)


def _front_door_commands(parser: argparse.ArgumentParser) -> None:
    """The commands under `hearth front-door`."""
    doors = parser.add_subparsers(dest="action", required=True)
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


def _books_commands(parser: argparse.ArgumentParser) -> None:
    """The commands under `hearth books`."""
    shelf = parser.add_subparsers(dest="action", required=True)
    fetch_shelf = shelf.add_parser(
        "fetch",
        help=(
            "fetch the books listed in content/books.toml into the data folder, "
            "once, so reading never touches the web; those already fetched are "
            "let be"
        ),
    )
    fetch_shelf.set_defaults(handler=_fetch_books)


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
    """Deploy the front door to its web host and print its health check."""
    host = load_front_door_host()
    version = current_version()
    print(f"Deploying the front door ({version}) to {host.login}...")
    answer = deploy(host, version)
    print(f"Deployed. Its health check says: {answer}")
    return 0


def _owner_link(args: argparse.Namespace) -> int:
    """Make and print the owner's link to the front door, here or on its web host."""
    config = load_config()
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
    print(
        "Your link to the front door. It is shown only now, so keep it, and keep it "
        "to yourself; making another stops this one, and logs out every device it "
        f"logged in.\n  {link}"
    )
    return 0


def _pair_device(args: argparse.Namespace) -> int:
    """Make and print a code to pair the named device."""
    with _owner_devices() as devices:
        code = devices.new_code(args.name, datetime.now().astimezone())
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
    """The owner's devices at the front door, with the database closed after."""
    config = load_config()
    config.paths.create()
    with closing(
        storage.connect(config.paths.database, backups=config.paths.backups)
    ) as conn:
        yield Devices(conn)


def _shown_time(moment: datetime) -> str:
    """A moment in this machine's time zone, to the minute."""
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def _local_php() -> str | None:
    """The PHP command for the front door here, or None, having said one is needed."""
    php = find_php()
    if php is None:
        print(
            "hearth: running the front door here needs PHP: put php on the PATH, or "
            "set HEARTH_PHP to its command.",
            file=sys.stderr,
        )
    return php


def _serve_front_door(args: argparse.Namespace) -> int:
    """Run the front door on this machine until Ctrl+C."""
    config = load_config()
    php = _local_php()
    if php is None:
        return 1
    secret = load_secret(config.paths.front_door_secret)
    server = start_front_door(php, config.paths.front_door, secret, args.port)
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
    """Run hearth, as the only one on its data folder, with what this run was told
    over the settings."""
    config = load_config()
    config = replace(
        config,
        pace=args.pace if args.pace is not None else config.pace,
        search=replace(config.search, way=args.search or config.search.way),
        front_door=args.front_door or config.front_door,
    )
    config.paths.create()
    with hold_run_lock(config.paths.run_lock):
        run(config, mind=args.mind, port=args.port, public_port=args.public_port)
    return 0


def _argument_type[T](parse: Callable[[str, str], T], name: str) -> Callable[[str], T]:
    """An argument's type that reads its value with `parse`, which names it `name`
    in what it finds wrong."""

    def parsed(value: str) -> T:
        try:
            return parse(value, name)
        except ConfigError as error:
            raise argparse.ArgumentTypeError(str(error)) from None

    return parsed


def _port(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    if port == 80:
        # Browsers leave port 80 out of Host and Origin, failing the pages' checks.
        raise argparse.ArgumentTypeError("cannot be 80; try 8080")
    return port
