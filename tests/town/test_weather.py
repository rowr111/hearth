"""The weather, with a fake Open-Meteo: these tests never reach the real service."""

import http.client
import io
import json
import urllib.error
from concurrent.futures import Future
from datetime import UTC, datetime, timedelta

import pytest

from hearth.town import weather as weather_module
from hearth.town.weather import (
    KEEP_FOR,
    REFRESH_EVERY,
    RETRY_AFTER,
    STORM_FACTOR,
    USER_AGENT,
    WET_RISES,
    Weather,
    WeatherError,
    WeatherSource,
    next_dawn,
    open_meteo,
    outdoor_rises,
    parse_forecast,
    still_counts,
    weather_from_json,
    weather_to_json,
)

NOW = datetime(2026, 11, 28, 14, tzinfo=UTC)


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


def answer(code=61, temperature=5.2, wind=12.0, gusts=30.0):
    current = {
        "time": 1795874400,
        "interval": 900,
        "temperature_2m": temperature,
        "weather_code": code,
        "wind_speed_10m": wind,
    }
    if gusts is not None:
        current["wind_gusts_10m"] = gusts
    return {
        "latitude": 51.5,
        "longitude": -0.1,
        "utc_offset_seconds": 0,
        "current": current,
    }


def sky(kind="rain", temperature=5.0, wind=10.0, gusts=15.0):
    return Weather(NOW, kind, temperature, wind, gusts)


# --- Reading Open-Meteo's answer -----------------------------------------------------


def test_an_answer_becomes_plain_weather():
    assert parse_forecast(answer(), NOW) == Weather(NOW, "rain", 5.2, 12.0, 30.0)


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        (0, "clear"),
        (1, "clear"),
        (2, "partly cloudy"),
        (3, "overcast"),
        (48, "fog"),
        (55, "drizzle"),
        (82, "rain"),
        (86, "snow"),
        (95, "storm"),
        (99, "storm"),
        (3.0, "overcast"),
    ],
)
def test_weather_codes_become_kinds(code, kind):
    assert parse_forecast(answer(code=code), NOW).kind == kind


def test_without_gusts_the_wind_stands_in():
    assert parse_forecast(answer(wind=18.0, gusts=None), NOW).gusts == 18.0


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"current": None},
        {"current": {"weather_code": 61}},
        answer(code=42),
        answer(code="rain"),
        answer(code=True),
        answer(temperature="cold"),
        answer(wind=None),
        answer(temperature=float("nan")),  # JSON can carry NaN and Infinity
        answer(gusts=float("inf")),
        {"error": True, "reason": "Cannot initialize WeatherVariable"},
    ],
)
def test_an_answer_not_in_the_shape_asked_for_is_refused(data):
    with pytest.raises(WeatherError):
        parse_forecast(data, NOW)


# --- In plain words ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("weather", "words"),
    [
        (
            sky("rain", 5.4, 45.0, 70.0),
            "Outside it is raining and cold (5 degrees Celsius), with a strong wind.",
        ),
        (sky("clear", 21.0), "Outside it is sunny and warm (21 degrees Celsius)."),
        (
            sky("overcast", 9.0, 12.0, 25.0),
            "Outside it is overcast and chilly (9 degrees Celsius), with a breeze.",
        ),
        (sky("snow", -3.0), "Outside it is snowing and freezing (-3 degrees Celsius)."),
        (
            sky("storm", 17.0),
            "Outside it is stormy and mild (17 degrees Celsius), with a strong wind.",
        ),
        (sky("fog", 30.0), "Outside it is foggy and hot (30 degrees Celsius)."),
    ],
)
def test_the_weather_in_plain_words(weather, words):
    assert weather.describe() == words


def test_a_clear_sky_is_sunny_only_by_day_in_the_town():
    assert sky("clear", 14.0).describe(daylight=False) == (
        "Outside it is clear and mild (14 degrees Celsius)."
    )
    assert sky("clear", 3.0).brief(daylight=False) == "Clear, 3 degrees"


def test_wet_clear_and_wild_weather():
    assert sky("drizzle").wet and not sky("fog").wet
    assert sky("partly cloudy").clear and not sky("overcast").clear
    assert sky("storm").wild
    assert sky("clear", wind=45.0).wild
    assert sky("clear", gusts=65.0).wild
    assert not sky("rain", wind=30.0, gusts=50.0).wild


def test_only_wet_weather_wears_on_it_outdoors():
    assert outdoor_rises(None) == {}
    assert outdoor_rises(sky("overcast")) == {}
    assert outdoor_rises(sky("rain")) == WET_RISES
    assert outdoor_rises(sky("storm")) == {
        need: rise * STORM_FACTOR for need, rise in WET_RISES.items()
    }


# --- Dawn --------------------------------------------------------------------------


def test_the_town_s_dawn_is_at_half_past_seven_its_time():
    assert next_dawn(local(2026, 11, 28, 23)) == local(2026, 11, 29, 7, 30)
    assert next_dawn(local(2026, 11, 29, 2)) == local(2026, 11, 29, 7, 30)
    assert next_dawn(local(2026, 11, 29, 7, 30)) == local(2026, 11, 30, 7, 30)


# --- Asking for it -----------------------------------------------------------------


class Fetch:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        reply = self.answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_it_asks_once_an_hour():
    fetch = Fetch(answer(code=0), answer(code=3))
    source = WeatherSource(fetch)
    assert source.current(NOW).kind == "clear"
    assert source.current(NOW + timedelta(minutes=59)).kind == "clear"
    assert fetch.calls == 1
    assert source.current(NOW + REFRESH_EVERY).kind == "overcast"
    assert fetch.calls == 2


def test_after_a_failure_it_keeps_what_it_knew_for_a_while_and_tries_again_later():
    fetch = Fetch(answer(code=0), WeatherError("down"), WeatherError("down"))
    source = WeatherSource(fetch)
    source.current(NOW)
    later = NOW + REFRESH_EVERY
    assert source.current(later).kind == "clear"
    assert source.current(later + RETRY_AFTER / 2).kind == "clear"
    assert fetch.calls == 2  # it does not ask again on every tick
    assert source.current(NOW + KEEP_FOR + timedelta(minutes=1)) is None
    assert fetch.calls == 3


class Later:
    """A stand-in for a thread pool: what is asked is only done when it is told to."""

    def __init__(self):
        self.waiting = []

    def submit(self, work):
        asked = Future()
        self.waiting.append((asked, work))
        return asked

    def run(self):
        for asked, work in self.waiting:
            try:
                asked.set_result(work())
            except WeatherError as error:
                asked.set_exception(error)
        self.waiting = []


def test_asked_in_the_background_nothing_waits_and_it_is_heard_on_a_later_look():
    pool, fetch = Later(), Fetch(answer(code=0))
    source = WeatherSource(fetch, executor=pool)
    assert source.current(NOW) is None  # asked, not heard yet
    assert source.current(NOW + timedelta(seconds=1)) is None
    assert len(pool.waiting) == 1  # asked once, not on every look
    pool.run()
    assert source.current(NOW + timedelta(seconds=2)).kind == "clear"
    assert fetch.calls == 1


def test_a_failure_in_the_background_means_asking_again_later():
    pool, fetch = Later(), Fetch(WeatherError("down"), answer(code=3))
    source = WeatherSource(fetch, executor=pool)
    source.current(NOW)
    pool.run()
    assert source.current(NOW + timedelta(seconds=1)) is None
    source.current(NOW + RETRY_AFTER / 2)
    assert pool.waiting == []  # not asked again yet
    source.current(NOW + RETRY_AFTER)
    pool.run()
    assert source.current(NOW + RETRY_AFTER).kind == "overcast"


def test_with_nothing_heard_there_is_no_weather():
    assert WeatherSource(Fetch(WeatherError("down"))).current(NOW) is None


def test_weather_heard_counts_only_for_a_while():
    heard = sky("rain")
    assert still_counts(heard, NOW + KEEP_FOR) is heard
    assert still_counts(heard, NOW + KEEP_FOR + timedelta(seconds=1)) is None
    assert still_counts(None, NOW) is None


def test_weather_heard_before_a_restart_counts_until_the_next_is_due():
    known = parse_forecast(answer(code=2), NOW)
    fetch = Fetch(answer(code=3))
    source = WeatherSource(fetch, known)
    assert source.current(NOW + timedelta(minutes=30)).kind == "partly cloudy"
    assert fetch.calls == 0
    assert source.current(NOW + REFRESH_EVERY).kind == "overcast"


def test_weather_is_saved_and_read_back():
    weather = sky()
    assert weather_from_json(weather_to_json(weather)) == weather
    assert weather_from_json(None) is None
    assert weather_from_json({"kind": "hail"}) is None


# --- Open-Meteo itself, with the network faked --------------------------------------


@pytest.fixture
def requests(monkeypatch):
    sent = []
    replies = []

    def urlopen(request, timeout):
        sent.append((request, timeout))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(reply)

    monkeypatch.setattr(weather_module.urllib.request, "urlopen", urlopen)
    return sent, replies


def test_open_meteo_is_asked_for_only_what_is_needed(requests):
    sent, replies = requests
    replies.append(json.dumps(answer()).encode())
    assert open_meteo(51.5, -0.1)()["current"]["weather_code"] == 61
    [(request, timeout)] = sent
    url = request.full_url
    assert url.startswith("https://api.open-meteo.com/v1/forecast?")
    assert "latitude=51.5&longitude=-0.1&" in url
    assert "current=temperature_2m%2Cweather_code%2Cwind_speed_10m" in url
    assert "daily" not in url and "is_day" not in url
    assert "timeformat=unixtime" in url
    assert request.get_header("User-agent") == USER_AGENT
    assert timeout == weather_module.TIMEOUT_SECONDS


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.HTTPError("https://x", 400, "Bad Request", None, None),
        urllib.error.URLError("no network"),
        TimeoutError("timed out"),
        b"not json",
        http.client.IncompleteRead(b'{"current": '),  # the reply cut short
        http.client.BadStatusLine(""),
    ],
)
def test_open_meteo_failing_is_a_weather_error(requests, failure):
    _, replies = requests
    replies.append(failure)
    with pytest.raises(WeatherError):
        open_meteo(51.5, -0.1)()


@pytest.mark.parametrize(
    ("weather", "words"),
    [
        (sky("rain", 5.4, 45.0, 70.0), "Rain, 5 degrees, strong wind"),
        (sky("clear", 21.0), "Sunny, 21 degrees"),
        (sky("partly cloudy", 9.0, 12.0, 25.0), "Partly cloudy, 9 degrees, breezy"),
        (sky("storm", -0.4), "Storm, 0 degrees, strong wind"),
    ],
)
def test_the_weather_in_a_few_words(weather, words):
    assert weather.brief() == words
