import random
from datetime import UTC, datetime, timedelta

import pytest
from fakes import Choose

from hearth.config import PROJECT_ROOT
from hearth.loop import Loop
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.resident.identity import Identity
from hearth.site.api.town_state import town_state
from hearth.site.pages import load_page_context, page_version
from hearth.state import world_to_json
from hearth.storage import save_state
from hearth.town.chores import Chores
from hearth.town.clock import ManualClock, Pace, TownClock
from hearth.town.finds import Find, Finds
from hearth.town.weather import KEEP_FOR, Weather, weather_to_json
from hearth.town.world import WorldState, load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
RESIDENT = Identity("Juniper", "raccoon", ())
AFTERNOON = datetime(2026, 11, 27, 14).astimezone()
NIGHT = datetime(2026, 11, 27, 23).astimezone()


def stepped(database, label, clock):
    """The town's state after one step of a loop whose mind chooses `label`."""
    path, conn = database
    Loop(conn, TOWN, clock, Choose(label)).step()
    return town_state(load_page_context(path, TOWN, RESIDENT, clock))


def ms(moment):
    return round(moment.timestamp() * 1000)


def test_before_anything_it_is_just_waking_up_at_the_start(database):
    path, _ = database
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    assert town_state(context) == {
        "place": TOWN.start,
        "doing": "Juniper is just waking up.",
        "asleep": False,
        "walk": None,
        "inside": "home",  # it wakes in the den
        "activity": None,
        "mail": False,
        "chores": {"lamp": "going", "clock": "going"},
        "finds": 0,
        "pins": [],
        "thought": None,
        "version": context.version,
        "hour": 14.0,
        "weather": None,
    }


def test_the_page_s_version_follows_its_files(database):
    path, _ = database
    clock = ManualClock(AFTERNOON)
    first = load_page_context(path, TOWN, RESIDENT, clock)
    again = load_page_context(path, TOWN, RESIDENT, clock)
    assert len(first.version) == 12
    assert again.version == first.version  # a restart with nothing new
    assert town_state(first)["version"] == first.version
    changed = page_version(first.stylesheet + b"\n/* a change */", first.script)
    assert changed != page_version(first.stylesheet, first.script)
    # Where one part ends and the next begins counts too.
    assert page_version(b"ab", b"c") != page_version(b"a", b"bc")


def test_at_a_place_it_says_what_it_is_doing_there(database):
    state = stepped(database, "tidy the den", ManualClock(AFTERNOON))
    assert state["place"] == "home"
    assert state["doing"] == "Juniper is tidying the den."
    assert (state["walk"], state["asleep"]) == (None, False)


def test_walking_gives_where_from_and_to_and_when_in_real_time(database):
    clock = ManualClock(AFTERNOON)
    state = stepped(database, "go to the garden", clock)
    minutes = TOWN.places["home"].exits["garden"]
    assert state["place"] == "home"
    assert state["doing"] == "Juniper is walking to the garden."
    assert state["walk"] == {
        "from": "home",
        "to": "garden",
        "start": ms(AFTERNOON),
        "end": ms(AFTERNOON + timedelta(minutes=minutes)),
    }


def test_a_walk_s_real_times_follow_the_town_clock(database):
    real_start = datetime(2026, 11, 27, 5, tzinfo=UTC)
    town_start = AFTERNOON.astimezone(UTC)
    clock = TownClock(ManualClock(real_start), [Pace(real_start, town_start, 4.0)])
    state = stepped(database, "go to the garden", clock)
    minutes = TOWN.places["home"].exits["garden"]
    assert state["walk"]["start"] == ms(real_start)
    assert state["walk"]["end"] == ms(real_start + timedelta(minutes=minutes / 4))


def test_in_the_den_it_is_inside_at_what_it_is_doing(database):
    state = stepped(database, "tidy the den", ManualClock(AFTERNOON))
    assert (state["inside"], state["activity"]) == ("home", "tidy the den")


def test_walking_out_of_the_den_it_is_outside(database):
    state = stepped(database, "go to the garden", ManualClock(AFTERNOON))
    assert (state["inside"], state["activity"]) == (None, None)
    assert state["walk"]["from"] == "home"


def test_in_the_garden_it_is_outside(database):
    path, conn = database
    with conn:
        save_state(
            conn, "world", world_to_json(WorldState(location="garden")), AFTERNOON
        )
    state = town_state(load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON)))
    assert (state["inside"], state["activity"]) == (None, None)


def test_how_the_chores_stand_and_how_many_finds_are_kept(database):
    path, conn = database
    chores = Chores(conn, TOWN)
    chores.tend("lamp", AFTERNOON - timedelta(hours=40))  # low: 8 of 48 hours left
    chores.tend("clock", AFTERNOON - timedelta(hours=80))  # out: it lasts 72
    finds = Finds(conn, [Find("a rusty key", "stream", "object", "a rusty key")])
    finds.come_across("stream", AFTERNOON - timedelta(hours=1), random.Random(1))
    finds.keep_held(AFTERNOON)
    state = town_state(load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON)))
    assert state["chores"] == {"lamp": "low", "clock": "out"}
    assert state["finds"] == 1


def test_asleep_it_is_said_to_be_asleep(database):
    state = stepped(database, "sleep", ManualClock(NIGHT))
    assert state["asleep"] is True
    assert state["doing"] == "Juniper is sleeping."


def test_it_says_when_it_last_chose_what_to_do_next_in_real_time(database):
    real = ManualClock(datetime(2026, 11, 27, 5, tzinfo=UTC))
    clock = TownClock.carry_on(real, 4)
    state = stepped(database, "tidy the den", clock)
    assert state["thought"] == ms(real.now())


def test_it_says_when_mail_is_waiting(database):
    path, conn = database
    Letters(conn).leave(KEEPER, AFTERNOON, "Hello, Juniper!")
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    assert town_state(context)["mail"] is True


def test_it_gives_the_ids_of_what_is_pinned_on_the_noticeboard(database):
    path, conn = database
    board = Board(conn)
    first = board.pin(AFTERNOON - timedelta(hours=3), "wish", "A new kettle.")
    second = board.pin(AFTERNOON - timedelta(hours=2), "question", "Why is it cold?")
    third = board.pin(AFTERNOON - timedelta(hours=1), "wish", "Snow, please.")
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    assert town_state(context)["pins"] == [first.id, second.id, third.id]
    board.take_down(AFTERNOON)  # the oldest comes down
    assert town_state(context)["pins"] == [second.id, third.id]


def test_the_hour_is_the_town_s_with_its_fraction(database):
    path, _ = database
    clock = ManualClock(AFTERNOON + timedelta(minutes=45))
    state = town_state(load_page_context(path, TOWN, RESIDENT, clock))
    assert state["hour"] == pytest.approx(14.75)


def test_the_weather_it_last_heard_is_given_while_it_still_counts(database):
    path, conn = database
    rain = Weather(AFTERNOON - timedelta(hours=1), "rain", 6.0, 25.0, 30.0)
    with conn:
        save_state(conn, "weather", weather_to_json(rain), AFTERNOON)
    clock = ManualClock(AFTERNOON)
    state = town_state(load_page_context(path, TOWN, RESIDENT, clock))
    assert state["weather"] == {"kind": "rain", "wind": "breeze"}
    later = ManualClock(rain.at + KEEP_FOR + timedelta(minutes=1))
    assert town_state(load_page_context(path, TOWN, RESIDENT, later))["weather"] is None
