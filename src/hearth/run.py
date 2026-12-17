"""A run of hearth: its start, a step at a time, then the loop until Ctrl+C."""

import logging
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from hearth import storage
from hearth.backups import Backups
from hearth.config import HOST, Config, given
from hearth.content import Content
from hearth.errors import HearthError
from hearth.frontdoor.secret import load_secret
from hearth.frontdoor.sending import Sender
from hearth.logs import setup_logging
from hearth.loop import Loop
from hearth.records import Records
from hearth.remembering.memory import Memory
from hearth.resident.character import Character
from hearth.resident.identity import Identity, load_lines, load_resident
from hearth.resident.interests import Interests
from hearth.site.art import find_look
from hearth.site.context import PageContext, Viewer, load_page_context
from hearth.site.paths import APP_PAGES
from hearth.site.web import BuiltApp, PageServer, load_built_app, start_page_server
from hearth.storage import load_state_value, save_state
from hearth.thinking.budget import Budget
from hearth.thinking.models import Models, ProviderSettings, load_models
from hearth.thinking.thinkers import Thinkers
from hearth.town.clock import (
    Clock,
    SystemClock,
    TownClock,
    paces_from_json,
    paces_to_json,
    town_moment,
)
from hearth.town.weather import WeatherSource, open_meteo, weather_from_json

log = logging.getLogger("hearth")


class StartError(HearthError):
    """Why a run could not start: its provider's key is missing, or a port is taken."""


def run(config: Config, *, mind: str, port: int, public_port: int) -> None:
    """Run hearth as `config` says until Ctrl+C, thinking with `mind` ("scripted" or
    "model"), its pages on `port` and what visitors see on `public_port`. Whatever
    it opened is closed however it stops."""
    models = load_models()
    # The provider and its key are checked before anything starts.
    chosen = _provider(config, models) if mind == "model" else None
    setup_logging(config.paths.logs)
    resident = load_resident(config.paths.identity)
    # Its look: one the owner drew beside the identity file, or one hearth has.
    look = find_look(resident.look, resident.species, beside=config.paths.identity)
    content = Content.load()
    with ExitStack() as stack:
        conn = stack.enter_context(
            closing(
                storage.connect(config.paths.database, backups=config.paths.backups)
            )
        )
        log.info(
            "Data folder %s, schema version %d.",
            config.paths.root,
            storage.schema_version(conn),
        )
        clock = _town_clock(conn, config.pace)
        records = Records.open(conn, config.paths, content, resident, clock)
        # A run opens every table.
        assert (
            records.character is not None
            and records.interests is not None
            and records.translations is not None
        )
        _start_out(
            records.character, records.interests, resident, config.paths.identity, clock
        )
        log.info("Texts waiting to be translated: %d.", records.translations.track())
        thinkers = _thinkers(
            conn, config, models, chosen, resident, content, records, clock.real
        )
        weather = _weather(conn, config.location, stack)
        log.info(
            "Look: %s, %s.",
            look.stem,
            "the owner's own" if look.parent == config.paths.identity else "hearth's",
        )
        # Made after the page context, which needs the loop; the loop asks it who
        # is watching.
        sender: Sender | None = None
        loop = Loop(
            conn,
            content.town,
            clock,
            records=records,
            thinkers=thinkers,
            keeper=resident.keeper,
            names=resident.names_taken(),
            weather=weather,
            paintings_folder=config.paths.paintings,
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
            mind,
            config.pace,
            _real_span(timedelta(days=1) / config.pace),
            port,
        )
        loaded = load_page_context(
            config.paths.database,
            content.town,
            resident,
            clock,
            look=look,
            books=content.books,
            finds=content.finds,
        )
        context = replace(
            loaded,
            diary=records.diary,
            allowance=config.daily_allowance_usd,
            books_folder=config.paths.books,
            paintings_folder=config.paths.paintings,
            able=loop,
            friends=config.friends,
            weather=config.location is not None,
            weather_places=config.weather_places,
            searching=thinkers.looker is not None,
        )
        app = _built_app()
        sender = _sender(config, context, app)
        local = _page_server(stack, context, port, app, "the local page")
        # The public view on a second port, to see it here as visitors will.
        anyone = replace(context, viewer=Viewer(person=None))
        public = _page_server(stack, anyone, public_port, app, "the public view")
        log.info("Watch %s at http://%s:%d/", resident.name, HOST, local.server_port)
        log.info("What visitors will see is at http://%s:%d/", HOST, public.server_port)
        if sender is not None:
            sender.start()
            stack.callback(sender.stop)
            log.info(
                "The front door at %s is sent what visitors see.", config.front_door
            )
        log.info("Press Ctrl+C to stop.")
        loop.run()


def _provider(config: Config, models: Models) -> ProviderSettings:
    """The provider and models the settings choose, with the key they need."""
    choice = config.provider
    chosen = models.choose(choice.name, choice.writing, choice.routine, choice.address)
    if chosen.key and not given(os.environ.get(chosen.key)):
        raise StartError(
            f"the {chosen.name} provider needs {chosen.key}. Put the key in .env "
            "and run: uv run --env-file .env hearth run"
        )
    return chosen


def _town_clock(conn: sqlite3.Connection, pace: float) -> TownClock:
    """The town's clock at `pace`, carrying on from where it stopped: no town time
    passes while hearth is off."""
    real = SystemClock()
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
    return clock


def _start_out(
    character: Character,
    interests: Interests,
    resident: Identity,
    identity_folder: Path,
    clock: Clock,
) -> None:
    """The owner's lines, read into a new database, and the interests the identity
    starts it out with."""
    if not character.seeded():
        lines = load_lines(identity_folder)
        character.seed(lines, clock.now())
        log.info("Starting out with the %d lines of the lines file.", len(lines))
    for name in interests.seed(resident.interests, clock.now()):
        log.info('Starting out interested in "%s".', name)


def _thinkers(
    conn: sqlite3.Connection,
    config: Config,
    models: Models,
    chosen: ProviderSettings | None,
    resident: Identity,
    content: Content,
    records: Records,
    real: Clock,
) -> Thinkers:
    """Simple rules without a `chosen` provider; with one, its models, within the
    daily allowance."""
    if chosen is None:
        return Thinkers.scripted(content)
    budget = Budget(conn, real, config.daily_allowance_usd, models.prices(chosen))
    thinkers = Thinkers.from_models(
        chosen,
        budget,
        resident,
        content,
        records,
        # The model mind's; the loop keeps its own, which knows its mood.
        Memory(conn, names=resident.names_taken()),
        config.search,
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
    return thinkers


def _weather(
    conn: sqlite3.Connection,
    location: tuple[float, float] | None,
    stack: ExitStack,
) -> WeatherSource | None:
    """Open-Meteo's weather at `location`, if set, asked for on a thread of its own
    so the town never waits on the network."""
    if location is None:
        log.info("Weather: none (HEARTH_LATITUDE and HEARTH_LONGITUDE are not set).")
        return None
    asking = ThreadPoolExecutor(max_workers=1, thread_name_prefix="weather")
    stack.callback(asking.shutdown, wait=False, cancel_futures=True)
    log.info("Weather: from Open-Meteo, once an hour.")
    return WeatherSource(
        open_meteo(*location),
        known=weather_from_json(load_state_value(conn, "weather")),
        executor=asking,
    )


def _built_app() -> BuiltApp | None:
    """The app, if it is built; without it hearth shows its own pages."""
    app = load_built_app()
    if app is None:
        log.info(
            "The app is not built, so hearth shows its own pages instead (see "
            "docs/tutorials/try-it-locally.md to build it)."
        )
    else:
        log.info("The app is built, and shows %s.", ", ".join(sorted(APP_PAGES)))
    return app


def _sender(
    config: Config, context: PageContext, app: BuiltApp | None
) -> Sender | None:
    """What sends the front door what visitors see, if one is set and the app is
    built to send."""
    if config.front_door is None:
        return None
    if app is None:
        log.warning(
            "The app is not built, so the front door at %s is sent nothing.",
            config.front_door,
        )
        return None
    secret = load_secret(config.paths.front_door_secret)
    return Sender(config.front_door, secret, context, app)


def _page_server(
    stack: ExitStack,
    context: PageContext,
    port: int,
    app: BuiltApp | None,
    called: str,
) -> PageServer:
    """The pages served on `port`, stopped and closed as the run ends; `called` is
    what the error says could not open."""
    try:
        server = stack.enter_context(start_page_server(context, port, app))
    except OSError as error:
        raise StartError(f"could not open {called} on port {port}: {error}") from None
    stack.callback(server.shutdown)
    return server


def _real_span(span: timedelta) -> str:
    """A span of real time in plain words: "6 hours", "10 minutes"."""
    hours = span.total_seconds() / 3600
    if hours >= 1:
        return f"{hours:g} hours" if hours != 1 else "hour"
    minutes = span.total_seconds() / 60
    return f"{minutes:.3g} minutes" if minutes != 1 else "minute"
