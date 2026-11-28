import random
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.loop import Loop
from hearth.mail.board import Board
from hearth.mail.letters import KEEPER, Letters
from hearth.remembering.memory import Memory
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.identity import Identity
from hearth.resident.threads import ProposedThread, Threads
from hearth.site.pages import GAUGES, load_page_context
from hearth.site.panels import town_panels
from hearth.storage import save_state
from hearth.thinking.mind import Decision
from hearth.town.clock import ManualClock, clock_text, day_number, to_local
from hearth.town.finds import Find, Finds
from hearth.town.weather import Weather, weather_to_json
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
RESIDENT = Identity("Juniper", "raccoon", ())
NOW = datetime(2026, 11, 27, 15).astimezone()
RISKY = "<script>x</script>"


class Choose:
    """A mind that always chooses `label`."""

    def __init__(self, label):
        self.label = label

    def decide(self, world, needs):
        return Decision(consider="", moves=(self.label,), because="")


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    yield path, conn
    conn.close()


def panels(database, label="tidy the den"):
    """The panels after one step of a loop whose mind chooses `label`."""
    path, conn = database
    clock = ManualClock(NOW)
    Loop(conn, TOWN, clock, Choose(label)).step()
    return town_panels(load_page_context(path, TOWN, RESIDENT, clock))


def think(conn, minutes, consider):
    at = NOW + timedelta(minutes=minutes)
    moves = ("tinker at the workbench",)
    Thoughts(conn).record(
        Thought(at, "workshop", consider, moves, "I like it.", "claude")
    )


def open_thread(conn, text, kind):
    evidence = "the pocket watch ticked"
    proposed = ProposedThread(text, evidence, kind=kind)
    Threads(conn).revise([proposed], [f"At last {evidence} again."], NOW)


# --- Before anything --------------------------------------------------------------


def test_before_anything_the_panels_say_it_is_waking_up(database):
    path, _ = database
    shown = town_panels(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))
    waking = "<p>Juniper is just waking up.</p>"
    assert (shown["left"], shown["right"], shown["under"]) == (waking,) * 3
    assert f"Day {day_number(NOW)}" in shown["top"]


# --- The top ----------------------------------------------------------------------


def test_the_top_tells_the_town_s_day_and_time(database):
    when = f"Day {day_number(NOW)}, {clock_text(to_local(NOW))}, afternoon"
    assert panels(database)["top"] == f'<p class="when">{when}</p>'


def test_the_top_tells_the_weather_and_credits_where_it_is_from(database):
    _, conn = database
    rain = Weather(NOW - timedelta(minutes=20), "rain", 6.0, 10.0, 15.0)
    with conn:
        save_state(conn, "weather", weather_to_json(rain), NOW)
    top = panels(database)["top"]
    assert "Rain, 6 degrees" in top
    assert '<a href="https://open-meteo.com/">Open-Meteo</a>' in top


# --- The left ---------------------------------------------------------------------


def test_the_left_has_the_gauges(database):
    left = panels(database)["left"]
    assert left.startswith('<section class="gauges"')
    for label in [*GAUGES.values(), "Mood"]:
        assert f'<label class="gauge">{label} <meter' in left


def test_the_earlier_thoughts_are_under_right_now_in_a_box_that_scrolls(database):
    path, conn = database
    panels(database)
    for minute, words in [(1, "The first thought."), (2, "The newest thought.")]:
        think(conn, minute, words)
    shown = town_panels(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))
    right = shown["right"]
    assert "thought." not in shown["left"]
    assert right.count("The newest thought.") == 1  # right now, and only there
    newest = right.index("The newest thought.")
    earlier = right.index('<section class="earlier">\n<h2>Earlier thoughts</h2>')
    assert newest < earlier < right.index('<div class="scroll">')
    assert right.index('<div class="scroll">') < right.index("The first thought.")


# --- The right --------------------------------------------------------------------


def test_the_right_shows_what_it_is_up_to_and_what_is_waiting(database):
    _, conn = database
    open_thread(conn, "mend the pocket watch", "project")
    open_thread(conn, "why does the pocket watch tick so loud?", "question")
    Finds(conn, [Find("a rusty key", "stream", "object", "a rusty key")]).come_across(
        "stream", NOW, random.Random(1)
    )
    Letters(conn).leave(KEEPER, NOW, "Hello, Juniper!")
    Board(conn).pin(NOW, "wish", "a new spring for the clock")
    right = panels(database)["right"]
    assert right.startswith('<section class="right-now">\n<h2>Right now</h2>')
    assert "<h3>Working on</h3>\n<ul>\n<li>mend the pocket watch</li>" in right
    question = "why does the pocket watch tick so loud?"
    assert f"<h3>Wondering</h3>\n<ul>\n<li>{question}</li>" in right
    assert "In its paws: a rusty key, found on the path by the stream." in right
    assert "The mailbox flag is up: there is mail waiting." in right
    assert "<h3>On the noticeboard</h3>" in right
    assert "<li>a new spring for the clock</li>" in right
    assert '<a href="/days">Juniper&#x27;s days and diary</a>' in right


def test_the_right_shows_the_newest_thing_it_noticed(database):
    _, conn = database
    memory = Memory(conn)
    memory.add_feed(NOW - timedelta(hours=1), "noticed", "a robin sang")
    memory.add_feed(NOW - timedelta(minutes=30), "noticed", "a bee bumbled past")
    memory.add_feed(NOW - timedelta(minutes=10), "did", "watered the herbs")
    right = panels(database)["right"]
    assert "<h3>Just noticed</h3>" in right
    assert "a bee bumbled past" in right
    assert "a robin sang" not in right


def test_the_right_leaves_out_what_there_is_none_of(database):
    right = panels(database)["right"]
    for heading in ("Working on", "Wondering", "On the noticeboard", "Just noticed"):
        assert heading not in right
    assert "In its paws" not in right
    assert "mailbox" not in right


# --- Under the town ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "doing"),
    [
        ("tidy the den", "Juniper is tidying the den, at home."),
        ("go to the garden", "Juniper is walking to the garden."),
    ],
)
def test_under_the_town_it_says_what_it_is_doing_and_where(database, label, doing):
    assert panels(database, label)["under"] == f'<p class="doing">{doing}</p>'


# --- Escaping ---------------------------------------------------------------------


def test_everything_juniper_wrote_is_escaped_in_the_panels(database):
    path, conn = database
    panels(database)
    think(conn, 1, f"An older thought about {RISKY}.")
    think(conn, 2, f"A thought about {RISKY}.")
    open_thread(conn, f"find {RISKY} for the pocket watch", "project")
    Board(conn).pin(NOW, "question", f"who left {RISKY}?")
    Memory(conn).add_feed(NOW, "noticed", f"noticed {RISKY}")
    shown = town_panels(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))
    for html in shown.values():
        assert "<script>" not in html
    # Both thoughts, the project, the pin and what it noticed.
    assert shown["right"].count("&lt;script&gt;") == 5
