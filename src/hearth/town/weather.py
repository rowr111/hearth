"""The real weather outside, asked of Open-Meteo once an hour for the owner's rough
location, the only thing sent (its data is CC BY 4.0, so the pages credit it).

When Open-Meteo cannot be reached, the last weather known counts for a few hours,
then there is none, and the sky counts as clear and dry.
"""

import logging
import urllib.parse
from collections.abc import Callable, Mapping
from concurrent.futures import Executor, Future
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Self

from hearth.outbound import get_json
from hearth.toml_files import is_number

log = logging.getLogger(__name__)

API = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 5

# Ask once an hour; after a failure, try again in RETRY_AFTER. The last weather known
# counts for KEEP_FOR, then there is none.
REFRESH_EVERY = timedelta(hours=1)
RETRY_AFTER = timedelta(minutes=10)
KEEP_FOR = timedelta(hours=3)


@dataclass(frozen=True, slots=True)
class Sky:
    """A kind of weather: Open-Meteo's WMO `codes` for it; how it `reads` ("Outside it
    is raining") and how its coming `turns` in the feed ("it began to rain"); if it
    wets the resident outdoors, how that reads (`wets`) and how many times WET_RISES
    it `soaks`; if it wakes it in the night itself, how that reads (`wakes`); and
    whether it is `clear`, and `sunny` by day."""

    codes: tuple[int, ...]
    reads: str
    turns: str
    wets: str | None = None
    soaks: float = 1.0
    wakes: str | None = None
    clear: bool = False
    sunny: bool = False


SKIES: Mapping[str, Sky] = {
    "clear": Sky(
        codes=(0, 1), reads="clear", turns="the sky cleared", clear=True, sunny=True
    ),
    "partly cloudy": Sky(
        codes=(2,), reads="partly cloudy", turns="the clouds broke up", clear=True
    ),
    "overcast": Sky(codes=(3,), reads="overcast", turns="clouds covered the sky"),
    "fog": Sky(codes=(45, 48), reads="foggy", turns="fog rolled in"),
    "drizzle": Sky(
        codes=(51, 53, 55, 56, 57),
        reads="drizzling",
        turns="a drizzle began",
        wets="got damp in the drizzle",
    ),
    "rain": Sky(
        codes=(61, 63, 65, 66, 67, 80, 81, 82),
        reads="raining",
        turns="it began to rain",
        wets="got wet in the rain",
    ),
    "snow": Sky(
        codes=(71, 73, 75, 77, 85, 86),
        reads="snowing",
        turns="it began to snow",
        wets="got snow in its fur",
    ),
    "storm": Sky(
        codes=(95, 96, 97, 99),
        reads="stormy",
        turns="a storm blew in",
        wets="got soaked in the storm",
        soaks=2.0,
        wakes="woke in the night to thunder",
    ),
}
# Each WMO code Open-Meteo gives, as its kind of weather.
KINDS: Mapping[int, str] = {
    code: kind for kind, sky in SKIES.items() for code in sky.codes
}

# How warm it feels: at least this many degrees Celsius, warmest first.
TEMPERATURES = ((26, "hot"), (20, "warm"), (13, "mild"), (7, "chilly"), (1, "cold"))
COLDEST = "freezing"

# Wind, in km/h: a breeze from BREEZE; windy from WINDY, or gusts from GUSTY, which is
# enough to wake the resident at night, as a storm is.
BREEZE = 20
WINDY = 40
GUSTY = 60

# Out in wet weather, these needs rise this much faster per hour (more in a storm).
WET_RISES: Mapping[str, float] = {"rest": 0.04, "quiet": 0.08}

# How being woken in the night by a strong wind reads in the feed.
WOKEN_BY_WIND = "woke in the night to the wind"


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
    def sky(self) -> Sky:
        return SKIES[self.kind]

    @property
    def wet(self) -> bool:
        return self.sky.wets is not None

    @property
    def clear(self) -> bool:
        return self.sky.clear

    @property
    def wild(self) -> bool:
        """Stormy or very windy: enough to wake the resident in the night."""
        return self.sky.wakes is not None or self.wind >= WINDY or self.gusts >= GUSTY

    def sunny(self, daylight: bool) -> bool:
        """Whether its sky reads as sunny: a clear one by day."""
        return daylight and self.sky.sunny

    def to_json(self) -> dict[str, Any]:
        return {
            "at": self.at.isoformat(),
            "kind": self.kind,
            "temperature": self.temperature,
            "wind": self.wind,
            "gusts": self.gusts,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self | None:
        """The weather as saved, or None for a kind no longer known."""
        if data.get("kind") not in SKIES:
            return None
        return cls(
            at=datetime.fromisoformat(data["at"]),
            kind=data["kind"],
            temperature=float(data["temperature"]),
            wind=float(data["wind"]),
            gusts=float(data["gusts"]),
        )

    def describe(self, daylight: bool = True) -> str:
        """In plain words: "Outside it is raining and cold (5 degrees Celsius), with
        a strong wind."; `daylight` is whether it is day in the town."""
        sky = "sunny" if self.sunny(daylight) else self.sky.reads
        warmth = next(
            (word for least, word in TEMPERATURES if self.temperature >= least),
            COLDEST,
        )
        wind = {"strong": ", with a strong wind", "breeze": ", with a breeze"}
        return (
            f"Outside it is {sky} and {warmth} "
            f"({round(self.temperature)} degrees Celsius){wind.get(self.windiness, '')}."
        )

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
    return {need: rise * weather.sky.soaks for need, rise in WET_RISES.items()}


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
    return partial(
        get_json, f"{API}?{query}", WeatherError, "Open-Meteo", TIMEOUT_SECONDS
    )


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
        or not all(is_number(n) for n in numbers)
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
        """`fetch` asks for the weather (see open_meteo); `known` is the last heard,
        such as before a restart. With an `executor` it asks in the background, so no
        one waits on the network; without one, it asks and hears at once."""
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


def _whole(value: Any) -> bool:
    """A whole number, even if written as 3.0."""
    return is_number(value) and float(value).is_integer()
