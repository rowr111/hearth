import random
from datetime import UTC, datetime, timedelta

import pytest
from fakes import Choose
from gifting import BELL
from loop_town import make_loop

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.making.works import FRAMES, PAINTING, Occasion, Works
from hearth.resident.identity import Identity
from hearth.site.api.town_state import town_state
from hearth.site.context import load_page_context
from hearth.state import ON_THE_BENCH, OnTheBench, bench_to_json, world_to_json
from hearth.storage import save_state
from hearth.town.chores import Chores
from hearth.town.clock import ManualClock, Pace, TownClock
from hearth.town.finds import Find, Finds
from hearth.town.gifts import Offerings
from hearth.town.weather import KEEP_FOR, Weather, weather_to_json
from hearth.town.world import Underway, WorldState, load_town

TOWN = load_town()
RESIDENT = Identity("Juniper", "raccoon")
AFTERNOON = datetime(2026, 11, 27, 14).astimezone()
NIGHT = datetime(2026, 11, 27, 23).astimezone()


def stepped(database, label, clock):
    """The town's state after one step of a loop whose mind chooses `label`."""
    path, conn = database
    make_loop(conn, clock, Choose(label)).step()
    return town_state(load_page_context(path, TOWN, RESIDENT, clock))


def ms(moment):
    return round(moment.timestamp() * 1000)


def test_before_anything_it_is_just_waking_up_at_the_start(database):
    path, _ = database
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    assert town_state(context) == {
        "place": TOWN.start,
        "asleep": False,
        "walk": None,
        "inside": "home",  # it wakes in the den
        "activity": None,
        "mail": False,
        "chores": {"lamp": "going", "clock": "going"},
        "finds": 0,
        "gift": False,
        "frames": [None] * FRAMES,
        "pins": [],
        "thought": None,
        "hour": 14.0,
        "weather": None,
        "jukebox": None,
    }


def test_the_gallery_s_frames_show_the_picture_hanging_in_each(database):
    path, conn = database
    works = Works(conn)
    sun = "circle 1 1 1 fill #000"
    pond = works.painting(
        "a sketch", "Pond", "the pond", sun, Occasion(AFTERNOON, "workshop")
    )
    works.painting("a sketch", "Moon", "the moon", sun, Occasion(AFTERNOON, "workshop"))
    works.put_up(pond.id, PAINTING, 3)
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    assert town_state(context)["frames"] == [
        None,
        None,
        f"/paintings/{pond.id}.webp",
        None,
        None,
        None,
    ]


def test_at_a_place_it_is_there_at_its_activity(database):
    state = stepped(database, "tidy the den", ManualClock(AFTERNOON))
    assert state["place"] == "home"
    assert state["activity"] == "tidy the den"
    assert (state["walk"], state["asleep"]) == (None, False)


def test_walking_gives_where_from_and_to_and_when_in_real_time(database):
    clock = ManualClock(AFTERNOON)
    state = stepped(database, "go to the garden", clock)
    minutes = TOWN.places["home"].exits["garden"]
    assert state["place"] == "home"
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


def on_the_bench(conn, label, chosen_at):
    """It sits on the gallery's bench at `label`, begun at AFTERNOON, having chosen
    the work numbered 7 at `chosen_at`."""
    gallery = TOWN.places["gallery"]
    move = next(move for move in gallery.activities if move.label == label)
    end = AFTERNOON + timedelta(minutes=move.minutes)
    world = WorldState("gallery", Underway(move, AFTERNOON, end))
    with conn:
        save_state(conn, "world", world_to_json(world), AFTERNOON)
        save_state(
            conn, ON_THE_BENCH, bench_to_json(OnTheBench(7, chosen_at)), AFTERNOON
        )


def test_the_tune_it_put_on_from_the_jukebox_by_its_number_and_when(database):
    path, conn = database
    on_the_bench(conn, "put on a tune from the jukebox", AFTERNOON)
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    assert town_state(context)["jukebox"] == {"tune": 7, "from": ms(AFTERNOON)}


def test_no_tune_for_a_choice_from_an_earlier_sitting_or_the_paintings(database):
    path, conn = database
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    earlier = AFTERNOON - timedelta(hours=2)
    on_the_bench(conn, "put on a tune from the jukebox", earlier)
    assert town_state(context)["jukebox"] is None
    on_the_bench(conn, "look at the paintings", AFTERNOON)
    assert town_state(context)["jukebox"] is None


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


def test_it_says_whether_a_gift_waits_in_the_willow_s_hollow(database):
    path, conn = database
    [offered] = Offerings(conn).offer(
        KEEPER, AFTERNOON.date(), [(BELL, False)], AFTERNOON
    )
    finds = Finds(conn, ())
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(AFTERNOON))
    assert town_state(context)["gift"] is False
    finds.leave_gift(offered, None, AFTERNOON)
    assert town_state(context)["gift"] is True
    finds.take_waiting()  # in its paws now, not in the hollow
    assert town_state(context)["gift"] is False


def test_asleep_it_is_said_to_be_asleep(database):
    state = stepped(database, "sleep", ManualClock(NIGHT))
    assert state["asleep"] is True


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
