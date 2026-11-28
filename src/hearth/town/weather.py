"""The real weather outside.

Once an hour hearth asks Open-Meteo (open-meteo.com) for the weather at the owner's
rough location (see config): the only thing it sends is that location. The data is
Open-Meteo's, under CC BY 4.0, so the pages credit them. The resident cannot control
the weather: it is told about it, gets wet in it, and a stormy night wakes it.

When Open-Meteo cannot be reached, the last weather known still counts for a few
hours, and then there is none: the resident never stops for want of a forecast.
Without any weather the sky counts as clear and dry. The weather is always the real
weather now, but the town keeps its own days (see clock), so its dawn comes at
DEFAULT_DAWN, town time, not with the real sunrise.
"""

import http.client
import json
import logging
import math
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from concurrent.futures import Executor, Future
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any

from hearth.town.clock import to_local

log = logging.getLogger(__name__)

API = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 5
# A plain name for this program, and nothing about who runs it.
USER_AGENT = "hearth (a personal project)"

# Ask once an hour; after a failure, try again in RETRY_AFTER. The last weather known
# counts for KEEP_FOR, then there is none.
REFRESH_EVERY = timedelta(hours=1)
RETRY_AFTER = timedelta(minutes=10)
KEEP_FOR = timedelta(hours=3)

# The town's dawn (town time): sleep ends then if not before. (The town's day itself
# begins at 4 am, for reflection and the diary; see clock.)
DEFAULT_DAWN = time(7, 30)

# The WMO weather codes Open-Meteo gives, as plain kinds of weather.
KINDS: Mapping[int, str] = {
    0: "clear",
    1: "clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "fog",
    **dict.fromkeys((51, 53, 55, 56, 57), "drizzle"),
    **dict.fromkeys((61, 63, 65, 66, 67, 80, 81, 82), "rain"),
    **dict.fromkeys((71, 73, 75, 77, 85, 86), "snow"),
    **dict.fromkeys((95, 96, 97, 99), "storm"),
}
WET = frozenset({"drizzle", "rain", "snow", "storm"})
CLEAR = frozenset({"clear", "partly cloudy"})

# How each kind of weather reads ("Outside it is raining"), and how it reads when the
# weather turns to it ("it began to rain").
SKY = {
    "clear": "clear",
    "partly cloudy": "partly cloudy",
    "overcast": "overcast",
    "fog": "foggy",
    "drizzle": "drizzling",
    "rain": "raining",
    "snow": "snowing",
    "storm": "stormy",
}
# The kinds in a word or two, for the pages ("Rain, 5 degrees").
BRIEF = {
    "clear": "Clear",
    "partly cloudy": "Partly cloudy",
    "overcast": "Overcast",
    "fog": "Fog",
    "drizzle": "Drizzle",
    "rain": "Rain",
    "snow": "Snow",
    "storm": "Storm",
}
TURNS = {
    "clear": "the sky cleared",
    "partly cloudy": "the clouds broke up",
    "overcast": "clouds covered the sky",
    "fog": "fog rolled in",
    "drizzle": "a drizzle began",
    "rain": "it began to rain",
    "snow": "it began to snow",
    "storm": "a storm blew in",
}

# How warm it feels: at least this many degrees Celsius, warmest first.
TEMPERATURES = ((26, "hot"), (20, "warm"), (13, "mild"), (7, "chilly"), (1, "cold"))
COLDEST = "freezing"

# Wind, in km/h: a breeze from BREEZE; windy from WINDY, or gusts from GUSTY, which is
# enough to wake the resident at night, as a storm is.
BREEZE = 20
WINDY = 40
GUSTY = 60

# Out in rain or snow, these needs rise this much faster per hour; in a storm, twice
# as fast.
WET_RISES: Mapping[str, float] = {"rest": 0.04, "quiet": 0.08}
STORM_FACTOR = 2.0

# How being woken in the night, and getting wet, read in the feed.
WOKEN = {
    "storm": "woke in the night to thunder",
    "wind": "woke in the night to the wind",
}
WETTED = {
    "drizzle": "got damp in the drizzle",
    "rain": "got wet in the rain",
    "snow": "got snow in its fur",
    "storm": "got soaked in the storm",
}


class WeatherError(Exception):
    """Open-Meteo could not be reached, or its answer could not be used."""


@dataclass(frozen=True, slots=True)
class Weather:
    """The weather at one moment: `temperature` in degrees Celsius, and `wind` and
    `gusts` (the most in the past hour) in km/h."""

    at: datetime
    kind: str
    temperature: float
    wind: float
    gusts: float

    @property
    def wet(self) -> bool:
        return self.kind in WET

    @property
    def clear(self) -> bool:
        return self.kind in CLEAR

    @property
    def wild(self) -> bool:
        """Stormy or very windy: enough to wake the resident in the night."""
        return self.kind == "storm" or self.wind >= WINDY or self.gusts >= GUSTY

    def describe(self, daylight: bool = True) -> str:
        """In plain words: "Outside it is raining and cold (5 degrees Celsius), with
        a strong wind." `daylight` is whether it is day in the town, so a clear sky
        reads as sunny."""
        sky = "sunny" if self.kind == "clear" and daylight else SKY[self.kind]
        warmth = next(
            (word for least, word in TEMPERATURES if self.temperature >= least),
            COLDEST,
        )
        wind = {"strong": ", with a strong wind", "breeze": ", with a breeze"}
        return (
            f"Outside it is {sky} and {warmth} "
            f"({round(self.temperature)} degrees Celsius){wind.get(self.windiness, '')}."
        )

    def brief(self, daylight: bool = True) -> str:
        """In a few words, for the pages: "Rain, 5 degrees, strong wind"."""
        parts = ["Sunny" if self.kind == "clear" and daylight else BRIEF[self.kind]]
        parts.append(f"{round(self.temperature)} degrees")
        wind = {"strong": "strong wind", "breeze": "breezy"}
        if self.windiness is not None:
            parts.append(wind[self.windiness])
        return ", ".join(parts)

    @property
    def windiness(self) -> str | None:
        """ "strong" when wild, "breeze" from BREEZE, otherwise None."""
        if self.wild:
            return "strong"
        if max(self.wind, self.gusts) >= BREEZE:
            return "breeze"
        return None


def outdoor_rises(weather: Weather | None) -> Mapping[str, float]:
    """How much faster needs rise, per hour, while out in this weather."""
    if weather is None or not weather.wet:
        return {}
    factor = STORM_FACTOR if weather.kind == "storm" else 1.0
    return {need: rise * factor for need, rise in WET_RISES.items()}


def next_dawn(after: datetime) -> datetime:
    """The town's next dawn after `after`: DEFAULT_DAWN, town time."""
    dawn = _local_time(after, DEFAULT_DAWN)
    if dawn <= after:
        dawn = _local_time(after + timedelta(days=1), DEFAULT_DAWN)
    return dawn


def _local_time(moment: datetime, at: time) -> datetime:
    """`at` o'clock, local time, on the local day of `moment`, in UTC. The time is
    put in the local zone on its own date, so it takes the UTC offset of then, not
    of `moment`, which differs across a change to or from daylight saving time."""
    local = to_local(moment)
    return datetime.combine(local.date(), at).astimezone(UTC)


def open_meteo(latitude: float, longitude: float) -> Callable[[], Any]:
    """A way to ask Open-Meteo for the weather now, with times as Unix timestamps.
    Raises WeatherError if it cannot."""
    query = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,weather_code,wind_speed_10m,wind_gusts_10m",
            "timeformat": "unixtime",
        }
    )
    request = urllib.request.Request(
        f"{API}?{query}", headers={"User-Agent": USER_AGENT}
    )

    def fetch() -> Any:
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise WeatherError(f"Open-Meteo answered {error.code}") from error
        # A reply cut short or garbled raises http.client's own errors, which are
        # not OSErrors.
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise WeatherError(f"could not reach Open-Meteo: {error}") from error

    return fetch


def parse_forecast(data: Any, at: datetime) -> Weather:
    """Read Open-Meteo's answer. Raises WeatherError if it is not what was asked for."""
    try:
        current = data["current"]
        code = current["weather_code"]
        temperature = current["temperature_2m"]
        wind = current["wind_speed_10m"]
        gusts = current.get("wind_gusts_10m")
    except (KeyError, TypeError, AttributeError) as error:
        raise WeatherError(f"Open-Meteo's answer is missing {error}") from None
    numbers = (temperature, wind, *([gusts] if gusts is not None else []))
    if (
        not _whole(code)
        or int(code) not in KINDS
        or not all(_number(n) for n in numbers)
    ):
        raise WeatherError("Open-Meteo's answer is not in the expected shape")
    return Weather(
        at=at,
        kind=KINDS[int(code)],
        temperature=float(temperature),
        wind=float(wind),
        gusts=float(gusts) if gusts is not None else float(wind),
    )


class WeatherSource:
    """The weather as last heard from Open-Meteo, asked again when due."""

    def __init__(
        self,
        fetch: Callable[[], Any],
        known: Weather | None = None,
        executor: Executor | None = None,
    ) -> None:
        """`fetch` asks for the weather (see open_meteo). `known` is the weather
        last heard, if any, such as from before a restart. `executor` asks in the
        background (a pool of one thread), so whoever wants the weather never waits
        on the network: what it asks is heard on a later look, and until then the
        weather it knew stands. Without one, it asks and hears at once."""
        self._fetch = fetch
        self.known = known
        self._next_try = known.at + REFRESH_EVERY if known is not None else None
        self._executor = executor
        # What it has asked and not yet heard, and when it asked.
        self._asking: tuple[Future[Any], datetime] | None = None

    def current(self, now: datetime) -> Weather | None:
        """The weather now, asking for it if it is due, or None if it is not known
        well enough."""
        if self._asking is not None and self._asking[0].done():
            self._hear()
        if self._asking is None and (self._next_try is None or now >= self._next_try):
            self._asking = (self._ask(), now)
            if self._asking[0].done():
                self._hear()
        return still_counts(self.known, now)

    def _ask(self) -> Future[Any]:
        if self._executor is not None:
            return self._executor.submit(self._fetch)
        asked: Future[Any] = Future()
        try:
            asked.set_result(self._fetch())
        except WeatherError as error:
            asked.set_exception(error)
        return asked

    def _hear(self) -> None:
        """Take in the answer to what it asked, and when to ask again."""
        if self._asking is None:
            return
        asked, at = self._asking
        self._asking = None
        try:
            self.known = parse_forecast(asked.result(), at)
            self._next_try = at + REFRESH_EVERY
        except WeatherError as error:
            log.warning("No new weather: %s.", error)
            self._next_try = at + RETRY_AFTER


def still_counts(weather: Weather | None, now: datetime) -> Weather | None:
    """The weather heard, if it still counts at `now` (real time): heard no more
    than KEEP_FOR ago."""
    if weather is None or now - weather.at > KEEP_FOR:
        return None
    return weather


def weather_to_json(weather: Weather) -> dict[str, Any]:
    return {
        "at": weather.at.isoformat(),
        "kind": weather.kind,
        "temperature": weather.temperature,
        "wind": weather.wind,
        "gusts": weather.gusts,
    }


def weather_from_json(data: dict[str, Any] | None) -> Weather | None:
    if not data or data.get("kind") not in SKY:
        return None
    return Weather(
        at=datetime.fromisoformat(data["at"]),
        kind=data["kind"],
        temperature=float(data["temperature"]),
        wind=float(data["wind"]),
        gusts=float(data["gusts"]),
    )


def _number(value: Any) -> bool:
    """A real number: not a bool, and not NaN or infinite, which JSON can carry."""
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _whole(value: Any) -> bool:
    """A whole number, even if written as 3.0."""
    return _number(value) and float(value).is_integer()
