"""Settings from the environment (.env, which uv loads), and where everything lives
in the data folder.
"""

import math
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from hearth.errors import HearthError
from hearth.languages import ENGLISH, LANGUAGES

DEFAULT_DATA_DIR = "data"
DEFAULT_DAILY_ALLOWANCE_USD = 3.00

# How many times as fast as real time the town runs: at 8, a day every 3 hours.
DEFAULT_PACE = 8.0

# Location decimals kept (about 10 km), so the weather service learns only the area.
LOCATION_DECIMALS = 1

# A friend's default notes and gifts a day, and the most (as the front door's).
DEFAULT_FRIEND_NOTES_A_DAY = 3
DEFAULT_FRIEND_GIFTS_A_DAY = 2
MOST_A_DAY = 100

# src/hearth/config.py -> the project folder, two levels above the package.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# The town's own files.
CONTENT_DIR = PROJECT_ROOT / "content"

# The front door's folder on its host, beside the web folder, and the host's PHP.
DEFAULT_FRONT_DOOR_FOLDER = "frontdoor"
DEFAULT_FRONT_DOOR_PHP = "php"
# A plain login and plain paths, so a setting can only name a place on the host.
_LOGIN = re.compile(r"[A-Za-z0-9._-]+@[A-Za-z0-9.-]+")
_HOST_PATH = re.compile(r"/?[A-Za-z0-9_][A-Za-z0-9._/-]*")
# This very machine, the one place a front door may be reached over plain http.
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
# Where hearth's own servers and a local front door listen: this machine alone.
HOST = "127.0.0.1"


class ConfigError(HearthError):
    """A setting is missing or has a value hearth cannot use."""


class SearchWay(StrEnum):
    """A way to look things up: Claude's own web search, or the owner's SearXNG."""

    CLAUDE = "claude"
    SEARXNG = "searxng"


@dataclass(frozen=True, slots=True)
class DataPaths:
    """Every place in the data folder, so no other module builds these paths."""

    root: Path

    @property
    def database(self) -> Path:
        return self.root / "hearth.sqlite3"

    @property
    def run_lock(self) -> Path:
        """Held while hearth runs, so no second one runs on this folder."""
        return self.root / "hearth.lock"

    @property
    def identity(self) -> Path:
        return self.root / "identity"

    @property
    def diary(self) -> Path:
        return self.root / "diary"

    @property
    def works(self) -> Path:
        return self.root / "works"

    @property
    def paintings(self) -> Path:
        return self.works / "paintings"

    @property
    def tunes(self) -> Path:
        return self.works / "tunes"

    @property
    def writing(self) -> Path:
        return self.works / "writing"

    @property
    def instruments(self) -> Path:
        return self.works / "instruments"

    @property
    def uploads(self) -> Path:
        return self.root / "uploads"

    @property
    def books(self) -> Path:
        return self.root / "books"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def front_door(self) -> Path:
        """The front door run on this machine: its settings, and what it keeps."""
        return self.root / "frontdoor"

    @property
    def front_door_secret(self) -> Path:
        return self.root / "front-door-secret"

    def folders(self) -> tuple[Path, ...]:
        return (
            self.identity,
            self.diary,
            self.paintings,
            self.tunes,
            self.writing,
            self.instruments,
            self.uploads,
            self.backups,
            self.logs,
        )

    def create(self) -> None:
        """Create the folder tree. Year subfolders are made later, when needed."""
        for folder in self.folders():
            folder.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True, slots=True)
class FriendLimits:
    """A friend's notes and gifts a real day, counted by hearth and the front door."""

    notes: int = DEFAULT_FRIEND_NOTES_A_DAY
    gifts: int = DEFAULT_FRIEND_GIFTS_A_DAY


@dataclass(frozen=True, slots=True)
class ProviderChoice:
    """The provider .env chooses (None until one is), with the address and models
    that replace its own where given."""

    name: str | None = None
    address: str | None = None
    writing: str | None = None
    routine: str | None = None


@dataclass(frozen=True, slots=True)
class SearchChoice:
    """How .env says to look things up: `way`, or None to choose by what can work,
    and where SearXNG listens, if it does."""

    way: SearchWay | None = None
    searxng_address: str | None = None

    def way_for(self, provider: str, provider_searches: bool) -> SearchWay | None:
        """The way chosen, else the provider's own search, else SearXNG if it has an
        address. Raises ConfigError if a chosen way cannot work."""
        if self.way is SearchWay.CLAUDE and not provider_searches:
            raise ConfigError(
                "HEARTH_SEARCH=claude needs HEARTH_PROVIDER=claude: the "
                f"{provider} provider has no web search of its own. Set HEARTH_SEARCH "
                "to searxng (with HEARTH_SEARXNG_ADDRESS), or leave it empty."
            )
        if self.way is SearchWay.SEARXNG and self.searxng_address is None:
            raise ConfigError(
                "Looking things up through SearXNG needs HEARTH_SEARXNG_ADDRESS, where "
                "it listens (such as http://localhost:8888)."
            )
        if self.way is not None:
            return self.way
        if provider_searches:
            return SearchWay.CLAUDE
        return SearchWay.SEARXNG if self.searxng_address is not None else None


@dataclass(frozen=True, slots=True)
class Config:
    """hearth's settings: `location` is rough, for the weather (None for none), and
    `front_door` is where the public view is sent."""

    paths: DataPaths
    daily_allowance_usd: float
    location: tuple[float, float] | None = None
    weather_places: Mapping[str, str] = field(default_factory=dict)
    pace: float = DEFAULT_PACE
    provider: ProviderChoice = field(default_factory=ProviderChoice)
    search: SearchChoice = field(default_factory=SearchChoice)
    front_door: str | None = None
    friends: FriendLimits = field(default_factory=FriendLimits)


@dataclass(frozen=True, slots=True)
class _Settings:
    """The settings in `environ`, each read by its name."""

    environ: Mapping[str, str]

    def given(self, name: str) -> str | None:
        """The setting `name` as given (see given)."""
        return given(self.environ.get(name))

    def read[T](self, name: str, parse: Callable[[str | None, str], T]) -> T:
        """The setting `name`, read with `parse`, which names it in what it finds
        wrong."""
        return parse(self.environ.get(name), name)


def load_config(environ: Mapping[str, str] = os.environ) -> Config:
    """Read hearth's settings. Empty or missing settings use their defaults."""
    settings = _Settings(environ)
    return Config(
        paths=DataPaths(settings.read("HEARTH_DATA_DIR", _resolve_data_dir)),
        daily_allowance_usd=settings.read(
            "HEARTH_DAILY_ALLOWANCE_USD", _parse_allowance
        ),
        location=_location(
            settings.read("HEARTH_LATITUDE", partial(_degrees, limit=90)),
            settings.read("HEARTH_LONGITUDE", partial(_degrees, limit=180)),
        ),
        weather_places=_weather_places(settings),
        pace=settings.read("HEARTH_PACE", parse_pace),
        provider=ProviderChoice(
            name=settings.given("HEARTH_PROVIDER"),
            address=settings.given("HEARTH_PROVIDER_ADDRESS"),
            writing=settings.given("HEARTH_WRITING_MODEL"),
            routine=settings.given("HEARTH_ROUTINE_MODEL"),
        ),
        search=SearchChoice(
            way=settings.read("HEARTH_SEARCH", parse_search),
            searxng_address=settings.read("HEARTH_SEARXNG_ADDRESS", _address),
        ),
        front_door=settings.read("HEARTH_FRONT_DOOR_URL", parse_front_door),
        friends=FriendLimits(
            notes=settings.read("HEARTH_FRIEND_NOTES_A_DAY", _parse_a_day)
            or DEFAULT_FRIEND_NOTES_A_DAY,
            gifts=settings.read("HEARTH_FRIEND_GIFTS_A_DAY", _parse_a_day)
            or DEFAULT_FRIEND_GIFTS_A_DAY,
        ),
    )


@dataclass(frozen=True, slots=True)
class FrontDoorHost:
    """Where the front door is deployed: the SSH login, its folders from the login's
    home, the host's PHP, and the site's address the owner's link starts with."""

    login: str
    web: str
    folder: str
    php: str
    address: str | None = None


def load_front_door_host(environ: Mapping[str, str] = os.environ) -> FrontDoorHost:
    """Read where the front door is deployed; the login and web folder are needed."""
    settings = _Settings(environ)
    return FrontDoorHost(
        login=settings.read("HEARTH_FRONT_DOOR_LOGIN", _login),
        web=settings.read("HEARTH_FRONT_DOOR_WEB", _host_path),
        folder=settings.read(
            "HEARTH_FRONT_DOOR_FOLDER",
            partial(_host_path, default=DEFAULT_FRONT_DOOR_FOLDER),
        ),
        php=settings.read(
            "HEARTH_FRONT_DOOR_PHP", partial(_host_path, default=DEFAULT_FRONT_DOOR_PHP)
        ),
        address=settings.read("HEARTH_FRONT_DOOR_ADDRESS", parse_front_door),
    )


def _login(value: str | None, name: str) -> str:
    """An SSH login, as user@host."""
    login = given(value)
    if login is None or not _LOGIN.fullmatch(login):
        raise ConfigError(
            f"{name} must be the SSH login on the front door's web host, as "
            f"user@host, not {login!r}."
        )
    return login


def _host_path(value: str | None, name: str, default: str | None = None) -> str:
    """A plain path on the web host, or `default` if empty, with no spaces, quotes
    or ".." steps, and not starting "-", so it cannot be taken for an option."""
    path = given(value) or default
    if path is None or not _HOST_PATH.fullmatch(path) or ".." in path.split("/"):
        raise ConfigError(
            f"{name} must be a plain path on the web host, such as public_html, "
            f"frontdoor or /usr/bin/php, not {value!r}."
        )
    return path


def parse_search(
    value: str | None, name: str = "the way to search"
) -> SearchWay | None:
    """A way to look things up, or None if empty."""
    way = given(value)
    if way is None:
        return None
    try:
        return SearchWay(way.lower())
    except ValueError:
        raise ConfigError(
            f"{name} must be {' or '.join(SearchWay)} (or empty), not {value!r}."
        ) from None


def _address(value: str | None, name: str) -> str | None:
    """An http or https address, such as http://localhost:8888, or None if empty."""
    address = given(value)
    if address is None:
        return None
    if not _is_web_address(address):
        raise ConfigError(
            f"{name} must be an http or https address, such as "
            f"http://localhost:8888, not {value!r}."
        )
    return address


def parse_front_door(
    value: str | None, name: str = "the front door's address"
) -> str | None:
    """The front door's address, at the top of its site with no login, without a
    trailing "/"; https, so nothing on the way can read it, unless on LOOPBACK."""
    address = given(value)
    if address is None:
        return None
    parts = urlsplit(address) if _is_web_address(address) else None
    if (
        parts is None
        or parts.username is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise ConfigError(
            f"{name} must be the front door's http or https address, at the top of "
            f"its site, such as http://127.0.0.1:8780, not {value!r}."
        )
    if parts.scheme == "http" and parts.hostname not in LOOPBACK:
        raise ConfigError(
            f"{name} must be https, unless the front door runs on this machine "
            f"(http://127.0.0.1 or http://localhost), not {value!r}."
        )
    return address.rstrip("/")


def _is_web_address(address: str) -> bool:
    """Whether an address is http or https, with a host and any port a number."""
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and (port is None or port > 0)
    )


def given(value: str | None) -> str | None:
    """A setting as given, trimmed, or None if it is empty or missing."""
    return value.strip() if value and value.strip() else None


def _weather_places(settings: _Settings) -> dict[str, str]:
    """The weather's place name by language, from HEARTH_WEATHER_PLACE(_JA, ...)."""
    named = {ENGLISH: settings.given("HEARTH_WEATHER_PLACE")}
    for code in LANGUAGES.keys() - {ENGLISH}:
        named[code] = settings.given(f"HEARTH_WEATHER_PLACE_{code.upper()}")
    return {code: name for code, name in named.items() if name}


def _resolve_data_dir(value: str | None, name: str) -> Path:
    """The data folder, DEFAULT_DATA_DIR if empty; a relative one is in the project."""
    text = given(value) or DEFAULT_DATA_DIR
    path = Path(text).expanduser()
    if path.is_absolute():
        return path
    if not (PROJECT_ROOT / "pyproject.toml").is_file():
        raise ConfigError(
            f"{name} is a relative path ({text!r}), but hearth is not running from "
            f"its project folder. Set {name} to an absolute path."
        )
    return PROJECT_ROOT / path


def _parse_allowance(value: str | None, name: str) -> float:
    if (text := given(value)) is None:
        return DEFAULT_DAILY_ALLOWANCE_USD
    allowance = _number(text, name, "a number of US dollars")
    if allowance < 0:
        raise ConfigError(f"{name} must be zero or more, not {value!r}.")
    return allowance


def _parse_a_day(value: str | None, name: str) -> int | None:
    """A friend's most a day: 1 to MOST_A_DAY, or None if empty."""
    if (text := given(value)) is None:
        return None
    try:
        most = int(text)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, not {value!r}.") from None
    if not 1 <= most <= MOST_A_DAY:
        raise ConfigError(f"{name} must be from 1 to {MOST_A_DAY}, not {value!r}.")
    return most


def parse_pace(value: str | None, name: str = "the pace") -> float:
    """A pace: a number above 0 (1 is real time), or DEFAULT_PACE if empty."""
    if (text := given(value)) is None:
        return DEFAULT_PACE
    pace = _number(text, name, "a number, such as 4")
    if pace <= 0:
        raise ConfigError(f"{name} must be more than 0, not {value!r}.")
    return pace


def _location(
    latitude: float | None, longitude: float | None
) -> tuple[float, float] | None:
    """Where the weather is from: both, or neither for no weather."""
    if latitude is None and longitude is None:
        return None
    if latitude is None or longitude is None:
        raise ConfigError(
            "Set both HEARTH_LATITUDE and HEARTH_LONGITUDE for the weather, or neither."
        )
    return (latitude, longitude)


def _degrees(value: str | None, name: str, limit: float) -> float | None:
    """Decimal degrees from -`limit` to `limit`, rounded to LOCATION_DECIMALS places,
    or None if empty."""
    if (text := given(value)) is None:
        return None
    degrees = _number(text, name, "a number of degrees, such as 51.5")
    if not -limit <= degrees <= limit:
        raise ConfigError(
            f"{name} must be from -{limit:g} to {limit:g}, not {value!r}."
        )
    return round(degrees, LOCATION_DECIMALS)


def _number(text: str, name: str, what: str) -> float:
    """A setting read as a finite number; ConfigError says it must be `what`."""
    error = ConfigError(f"{name} must be {what}, not {text!r}.")
    try:
        number = float(text)
    except ValueError:
        raise error from None
    if not math.isfinite(number):
        raise error
    return number
