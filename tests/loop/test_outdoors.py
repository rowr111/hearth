import random
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from loop_town import AFTERNOON, TOWN, Prefer, feed, live, local, make_loop

from hearth import storage
from hearth.loop.outdoors import WOKEN_REST
from hearth.storage import load_state_value, parse_db_time
from hearth.thinking.happener import ScriptedHappener
from hearth.thinking.mind import ScriptedMind
from hearth.town.chores import Chores
from hearth.town.clock import ManualClock, Pace, TownClock
from hearth.town.happenings import MIN_GAP, Happening
from hearth.town.weather import KEEP_FOR, WET_RISES, Weather

# --- The weather ------------------------------------------------------------------


class Skies:
    """The weather set by hand: what it starts with was heard at `at`; what is set
    is heard on the next look."""

    def __init__(self, kind=None, wind=10.0, at=AFTERNOON):
        self.at = at
        self.set(kind, wind)
        self.known = self._next

    def set(self, kind, wind=10.0):
        self._next = None if kind is None else Weather(self.at, kind, 8.0, wind, wind)

    def current(self, now):
        self.known = self._next
        return self.known


def weather_loop(conn, clock, mind, skies, **more):
    return make_loop(conn, clock, mind, weather=skies, keeper="the Keeper", **more)


def offered_in_the_garden(tmp_path, kind, hour):
    connection = storage.connect(tmp_path / f"{kind}-{hour}.sqlite3")
    clock = ManualClock(local(2026, 11, 27, hour))
    skies = Skies(kind, at=clock.now())  # heard just now, so it counts
    loop = weather_loop(connection, clock, Prefer("tidy the den"), skies)
    loop.world.state.location = "garden"
    labels = [move.label for move in loop.world.offered_moves()]
    connection.close()
    return labels


def test_stargazing_needs_a_clear_sky_and_watering_needs_dry_weather(tmp_path):
    assert "watch the stars" not in offered_in_the_garden(tmp_path, "overcast", 22)
    assert "watch the stars" in offered_in_the_garden(tmp_path, "partly cloudy", 22)
    assert "water the herbs" in offered_in_the_garden(tmp_path, "overcast", 14)
    assert "water the herbs" not in offered_in_the_garden(tmp_path, "drizzle", 14)


def test_with_no_weather_the_sky_counts_as_clear_and_dry(conn):
    loop = weather_loop(conn, ManualClock(AFTERNOON), Prefer("tidy the den"), Skies())
    assert {"clear sky", "dry"} <= loop.world.conditions


def test_rain_wears_on_it_outdoors_but_not_indoors(tmp_path):
    def rest_after_an_hour(kind, place):
        connection = storage.connect(tmp_path / f"{kind}-{place}.sqlite3")
        clock = ManualClock(AFTERNOON)
        mind = Prefer("look around the garden", "tidy the den")
        loop = weather_loop(connection, clock, mind, Skies(kind))
        loop.world.state.location = place
        live(loop, clock, hours=1)
        level = loop.needs.levels["rest"]
        connection.close()
        return level

    dry = rest_after_an_hour("overcast", "garden")
    wet = rest_after_an_hour("rain", "garden")
    assert wet == pytest.approx(dry + WET_RISES["rest"], abs=0.01)
    assert rest_after_an_hour("rain", "home") == pytest.approx(
        rest_after_an_hour("overcast", "home")
    )


def test_arriving_outdoors_in_the_rain_gets_it_wet_and_it_remembers(conn):
    clock = ManualClock(AFTERNOON)
    loop = weather_loop(conn, clock, Prefer("go to the garden"), Skies("rain"))
    live(loop, clock, hours=0.1)
    assert "got wet in the rain in the garden" in feed(conn, "noticed")
    [text] = conn.execute(
        "SELECT text FROM memories WHERE text LIKE 'got wet%'"
    ).fetchone()
    assert text == "got wet in the rain in the garden"


def test_the_feed_says_when_the_weather_turns_and_what_was_heard_is_saved(conn):
    clock = ManualClock(AFTERNOON)
    skies = Skies()
    loop = weather_loop(conn, clock, Prefer("tidy the den"), skies)
    skies.set("overcast")
    loop.step()
    assert load_state_value(conn, "weather")["kind"] == "overcast"
    skies.set("rain")
    live(loop, clock, hours=0.1)
    assert feed(conn, "noticed").count("it began to rain") == 1
    assert load_state_value(conn, "weather")["kind"] == "rain"


def test_a_turn_in_the_weather_goes_in_the_feed_at_the_town_s_time(conn):
    real = ManualClock(datetime(2026, 11, 28, 5, tzinfo=UTC))
    clock = TownClock(real, [Pace(real.now(), AFTERNOON, 4.0)])
    skies = Skies("overcast", at=real.now())  # the weather keeps real time
    loop = weather_loop(conn, clock, Prefer("tidy the den"), skies)
    skies.set("rain")
    loop.step()
    [at] = conn.execute(
        "SELECT at FROM feed WHERE text = 'it began to rain'"
    ).fetchone()
    assert parse_db_time(at) == clock.now() == AFTERNOON


def test_weather_heard_long_before_a_restart_is_not_taken_for_a_turn(conn):
    clock = ManualClock(AFTERNOON + KEEP_FOR + timedelta(hours=1))
    skies = Skies("overcast", at=AFTERNOON)  # heard before the restart, long ago
    loop = weather_loop(conn, clock, Prefer("tidy the den"), skies)
    skies.set("rain")
    loop.step()
    assert "it began to rain" not in feed(conn, "noticed")


def test_a_wild_night_wakes_it_once(conn, tmp_path):
    def rest_after_a_night(kind, path):
        # Late to bed and tired, so a short night cannot make up for being woken.
        connection = storage.connect(path)
        clock = ManualClock(local(2026, 11, 28, 1))
        mind = Prefer("sleep", "tidy the den")  # and stay in after dawn
        loop = weather_loop(connection, clock, mind, Skies(kind, wind=20.0))
        # Not so tired that being woken would be lost at the top of the scale.
        loop.needs.levels["rest"] = 0.84
        live(loop, clock, hours=7, tick=timedelta(minutes=5))
        woken = [t for t in feed(connection, "noticed") if t.startswith("woke")]
        rest = loop.needs.levels["rest"]
        connection.close()
        return woken, rest

    calm_woken, calm_rest = rest_after_a_night("clear", tmp_path / "calm.sqlite3")
    stormy_woken, stormy_rest = rest_after_a_night("storm", tmp_path / "storm.sqlite3")
    assert calm_woken == []
    assert stormy_woken == ["woke in the night to thunder"]
    assert stormy_rest == pytest.approx(calm_rest + WOKEN_REST)


# --- Happenings and chores --------------------------------------------------------


def test_something_small_happens_at_a_random_moment_and_not_again_soon(conn):
    clock = ManualClock(AFTERNOON)
    robin = Happening("a robin sang", {"company": 0.3}, memory=0.4)
    wren = Happening("a wren hopped by", {"company": 0.2})
    happener = ScriptedHappener([robin, wren])
    loop = make_loop(
        conn,
        clock,
        Prefer("tidy the den"),
        happener=happener,
        rng=random.Random(4),
    )
    loop.step()  # the first moment is set, a while off
    first = loop.outdoors.next_happening
    assert first is not None and first - clock.now() >= MIN_GAP
    assert "a robin sang" not in feed(conn, "noticed")
    clock.advance(first - clock.now())
    company = loop.needs.levels["company"]
    loop.step()
    [happened] = [t for t in feed(conn, "noticed") if t in (robin.text, wren.text)]
    assert loop.needs.levels["company"] > company
    assert loop.outdoors.next_happening - clock.now() >= MIN_GAP
    # The next is the other: the first is too recent to come again.
    clock.advance(loop.outdoors.next_happening - clock.now())
    loop.step()
    noticed = feed(conn, "noticed")
    assert {robin.text, wren.text} <= set(noticed)
    assert noticed.count(happened) == 1


def test_the_next_moment_and_the_recent_happenings_outlast_a_restart(conn):
    clock = ManualClock(AFTERNOON)
    robin = Happening("a robin sang", {"company": 0.3})
    loop = make_loop(
        conn, clock, Prefer("tidy the den"), happener=ScriptedHappener([robin])
    )
    loop.step()
    clock.advance(loop.outdoors.next_happening - clock.now())
    loop.step()
    loop.save()
    again = make_loop(
        conn, clock, Prefer("tidy the den"), happener=ScriptedHappener([robin])
    )
    assert again.outdoors.next_happening == loop.outdoors.next_happening
    assert [text for _, text in again.outdoors.recent_happenings] == ["a robin sang"]
    # Its only happening is too recent, so nothing happens at the next moment.
    clock.advance(again.outdoors.next_happening - clock.now())
    again.step()
    assert feed(conn, "noticed").count("a robin sang") == 1


def test_what_only_happens_in_its_sleep_does_not_happen_awake(conn):
    clock = ManualClock(AFTERNOON)
    owl = Happening("an owl hooted", {"rest": 0.1}, asleep=True)
    loop = make_loop(
        conn, clock, Prefer("tidy the den"), happener=ScriptedHappener([owl])
    )
    live(loop, clock, hours=30)
    assert "an owl hooted" not in feed(conn, "noticed")


def test_with_no_happener_nothing_happens_and_no_moment_is_set(conn):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(conn, clock, Prefer("tidy the den"))
    live(loop, clock, hours=2)
    assert loop.outdoors.next_happening is None


def test_filling_the_lamp_keeps_it_going(conn):
    clock = ManualClock(AFTERNOON)
    chores = Chores(conn, TOWN)
    chores.tend("lamp", AFTERNOON - timedelta(hours=40))  # low already
    loop = make_loop(
        conn, clock, Prefer("fill the lamp", "tidy the den"), chores=chores
    )
    assert chores.states(clock.now())["lamp"] == "low"
    live(loop, clock, hours=0.2)
    assert "finished filling the lamp" in feed(conn, "did")
    assert chores.states(clock.now())["lamp"] == "going"


def test_when_the_lamp_goes_out_it_hears_once_and_cannot_curl_up_by_it(conn):
    clock = ManualClock(AFTERNOON)
    chores = Chores(conn, TOWN)
    chores.tend("lamp", AFTERNOON - timedelta(hours=49))
    loop = make_loop(conn, clock, Prefer("tidy the den"), chores=chores)
    live(loop, clock, hours=1)
    assert feed(conn, "noticed").count("the lamp sputtered and went out") == 1
    assert conn.execute(
        "SELECT 1 FROM memories WHERE text = 'the lamp sputtered and went out'"
    ).fetchone()
    assert "lamp lit" not in loop.world.conditions
    assert "The lamp has gone out, and the den is dark." in loop.world.observe().notices


def test_ticks_with_nothing_to_write_go_on_while_another_holds_the_write_lock(
    conn, tmp_path
):
    clock = ManualClock(AFTERNOON)
    mind = ScriptedMind(random.Random(1))
    chores = Chores(conn, TOWN)
    loop = weather_loop(conn, clock, mind, Skies("clear"), chores=chores)
    live(loop, clock, hours=1)
    with closing(storage.connect(tmp_path / "hearth.sqlite3")) as other:
        other.execute("BEGIN IMMEDIATE")
        for _ in range(5):
            clock.advance(timedelta(seconds=1))
            loop.step()
        other.execute("ROLLBACK")
