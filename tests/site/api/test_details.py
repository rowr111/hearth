"""The Details page's data (see api.details): what the resident is told, for the
owner alone; its latest thoughts and what it is holding; and its feed."""

import json
import random
from dataclasses import replace
from datetime import timedelta

from api_town import DAY, NOW, TOWN, in_japanese, think, translate
from gifting import CAKE

from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.making.tunes import MOST_A_DAY as MOST_PLAYED_A_DAY
from hearth.making.works import MUSIC, Works
from hearth.reading.books import load_books
from hearth.remembering.memory import Memory
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.growth import Growth, Snapshot
from hearth.site.api.details import THOUGHTS_SHOWN, details
from hearth.site.api.shared.page import town_moment
from hearth.site.api.who_it_is import who_it_is
from hearth.site.context import Viewer
from hearth.site.when import real_when, town_when
from hearth.state import load_state, world_to_json
from hearth.storage import save_state
from hearth.town.chores import Chores
from hearth.town.finds import Find, Finds
from hearth.town.gifts import Offerings
from hearth.town.moves import Activity
from hearth.town.weather import KEEP_FOR, Weather, weather_to_json
from hearth.town.world import WorldState
from hearth.translations import Translations


def observation(context):
    """What the resident is told it observes, in English, as one text."""
    [line] = details(context)["told"]["observation"]
    return line["text"]


def test_details_before_anything_happens(town):
    _, owner, _ = town
    shown = details(owner)
    assert shown["updated"] == "Updated " + real_when(owner.words, NOW, True) + "."
    assert shown["told"] == {
        "heading": "What Juniper is told",
        "at": None,
        "observation": [{"text": "Juniper is just waking up."}],
        "feelings": "",
    }
    assert shown["thinking"] == {
        "heading": "Thinking",
        "thoughts": [],
        "nothing": "Nothing yet.",
        "holding": None,
    }
    assert shown["feed"] == {
        "heading": "Feed",
        "lines": [],
        "nothing": "Nothing yet.",
    }


def test_its_latest_thoughts_come_newest_first_each_with_when_and_where(town):
    conn, owner, _ = town
    for minute in range(1, THOUGHTS_SHOWN + 2):
        think(conn, NOW + timedelta(minutes=minute), f"Thought number {minute}.")
    thoughts = details(owner)["thinking"]["thoughts"]
    shown = [thought["considered"]["text"] for thought in thoughts]
    assert shown == [f"Thought number {n}." for n in range(THOUGHTS_SHOWN + 1, 1, -1)]
    newest, words = thoughts[0], owner.words
    at = NOW + timedelta(minutes=THOUGHTS_SHOWN + 1)
    assert newest == {
        "at": {
            "shown": town_when(words, at),
            "datetime": at.isoformat(),
            "title": words.say("time.real", when=real_when(words, at)),
        },
        "madeBy": None,
        "where": "in the workshop",
        "considered": {"text": f"Thought number {THOUGHTS_SHOWN + 1}."},
        "chose": "Chose to tinker at the workbench.",
        "because": {"text": "I like taking things apart."},
    }


def test_thoughts_not_a_model_s_say_which_mind_made_them(world):
    conn, context = world
    moves = ("go to the garden", "water the herbs")
    think(conn, NOW + timedelta(minutes=1), "Foggy.", made_by="autopilot", moves=moves)
    newest, *before = details(context)["thinking"]["thoughts"]
    assert newest["madeBy"] == "autopilot"
    assert newest["chose"] == "Chose to go to the garden, then water the herbs."
    # The fixture's turn was the scripted mind's.
    assert [thought["madeBy"] for thought in before] == ["scripted"]


def test_its_feed_comes_newest_first_as_text_never_html(town):
    conn, owner, _ = town
    memory = Memory(conn)
    memory.add_feed(NOW, "did", "Tinkered.")
    memory.add_feed(NOW + timedelta(minutes=1), "felt", "<b>Glad</b> & warm.")
    lines = details(owner)["feed"]["lines"]
    assert [line["what"] for line in lines] == [
        {"text": "<b>Glad</b> & warm."},
        {"text": "Tinkered."},
    ]
    assert [(line["kind"], line["kindShown"]) for line in lines] == [
        ("felt", "felt"),
        ("did", "did"),
    ]
    assert lines[0]["id"] > lines[1]["id"]
    assert lines[1]["at"]["shown"] == town_when(owner.words, NOW)


def test_what_it_is_holding_is_shown(world):
    conn, context = world
    Finds(conn, [Find("a rusty key", "stream", "object", "a rusty key")]).come_across(
        "stream", NOW, random.Random(1)
    )
    assert details(context)["thinking"]["holding"] == (
        "In its paws: a rusty key, found on the path by the stream."
    )


def test_a_gift_it_is_holding_says_who_gave_it(world):
    conn, context = world
    [offered] = Offerings(conn).offer(KEEPER, NOW.date(), [(CAKE, False)], NOW)
    finds = Finds(conn, ())
    finds.leave_gift(offered, KEEPER, NOW)
    finds.take_waiting()
    assert details(context)["thinking"]["holding"] == (
        "In its paws: a honey cake, a gift from the Keeper."
    )


def test_what_it_is_told_is_the_owner_s_alone(world):
    _, owner = world
    told = details(owner)["told"]
    assert told["heading"] == "What Juniper is told"
    assert told["feelings"]
    shown = details(replace(owner, viewer=Viewer(person=None)))
    assert shown["told"] is None
    assert observation(owner) not in json.dumps(shown)


def test_what_it_notices_where_it_is_is_in_what_it_is_told(world):
    conn, context = world
    Letters(conn).leave(KEEPER, NOW - timedelta(hours=1), "Hello, Juniper!")
    state, _ = load_state(conn, TOWN)
    assert state.location == "home"
    assert "The mailbox flag is up: there is mail waiting." in observation(context)


def test_in_the_workshop_it_is_told_what_is_on_the_shelf_of_half_mended_things(world):
    conn, context = world
    with conn:
        save_state(conn, "world", world_to_json(WorldState(location="workshop")), NOW)
    assert (
        "On the shelf of half-mended things: a little brass music box (it plays "
        "three notes and stops; not started yet)" in observation(context)
    )


def test_between_choices_it_is_offered_what_the_loop_would(world):
    conn, context = world
    Letters(conn).leave(KEEPER, NOW - timedelta(hours=1), "Hello, Juniper!")
    crafts = Crafts(conn, TOWN)
    day = [*DAY, "I found a smooth piece of driftwood."]
    craft = crafts.ask(
        ProposedCraft("whittling", "home", "why", "a smooth piece of"), day, NOW
    )
    crafts.answer(craft.id, True, NOW)
    with conn:  # at home, between one choice and the next
        save_state(conn, "world", world_to_json(WorldState(location="home")), NOW)
    told = observation(context)
    assert "- check the mailbox" in told  # only while mail is waiting
    assert "- practice whittling" in told  # a craft of its own


def test_it_is_offered_a_book_only_once_books_are_on_the_shelf(world, tmp_path):
    conn, context = world
    with conn:  # at home, between one choice and the next
        save_state(conn, "world", world_to_json(WorldState(location="home")), NOW)
    folder = tmp_path / "books"
    folder.mkdir()
    shelved = replace(context, books=load_books(), books_folder=folder)
    assert "- read a book" not in observation(shelved)
    (folder / f"{shelved.books[0].key}.txt").write_text("A page.", encoding="utf-8")
    assert "- read a book" in observation(shelved)


def test_the_easel_and_the_keyboard_are_offered_while_there_is_room(world):
    conn, context = world
    with conn:  # in the workshop, between one choice and the next
        save_state(conn, "world", world_to_json(WorldState(location="workshop")), NOW)
    told = observation(context)
    assert "- paint something" in told
    assert "- make up a tune" in told
    works = Works(conn)
    for minute in range(MOST_PLAYED_A_DAY):
        works.went(MUSIC, NOW - timedelta(minutes=minute + 1))
    told = observation(context)
    assert "- paint something" in told
    assert "- make up a tune" not in told


def test_the_weather_is_only_in_what_it_is_told(world):
    conn, context = world
    rain = Weather(NOW - timedelta(minutes=20), "rain", 6.0, 10.0, 15.0)
    with conn:
        save_state(conn, "weather", weather_to_json(rain), NOW)
    # Not as a line of its own: the Town page has that, with its credit (see
    # test_panels).
    assert rain.describe() in observation(context)
    assert "Open-Meteo" not in json.dumps(details(context))
    assert "Open-Meteo" not in json.dumps(who_it_is(context))


def test_weather_heard_too_long_ago_is_not_told(world):
    conn, context = world
    old = Weather(NOW - KEEP_FOR - timedelta(minutes=1), "rain", 6.0, 10.0, 15.0)
    with conn:
        save_state(conn, "weather", weather_to_json(old), NOW)
    assert "Outside it is" not in observation(context)


def test_it_is_told_what_the_chores_say(world):
    conn, context = world
    chores = Chores(conn, TOWN)
    chores.tend("lamp", NOW - timedelta(hours=40))
    chores.tend("clock", NOW - timedelta(hours=73))
    told = observation(context)
    assert "The lamp's oil is getting low." in told
    assert "The clock on the shelf has stopped." in told
    assert "but you are not sure of the time." in told


def test_it_is_told_what_feels_stale_today(world):
    conn, context = world
    growth = Growth(conn)
    tinker = Activity(
        "tinker at the workbench", "tinkering at the workbench", 45, frozenset(), {}
    )
    start = NOW - timedelta(days=1, hours=4)
    for go in range(5):
        began = start + timedelta(minutes=45 * go)
        before = Snapshot(tinker.label, began, 0.5, {})
        growth.record(began + timedelta(minutes=45), tinker, before, 0.5, {}, 0.5)
    assert (
        "After so much tinkering at the workbench yesterday, it feels stale today."
        in observation(context)
    )


def test_in_japanese_what_it_was_told_comes_line_by_line_with_when(town):
    conn, owner, _ = town
    told_at = NOW - timedelta(minutes=5)
    Translations(conn).keep_told(told_at, "It is morning.\n\nYou are home.", "content")
    translate(conn, "It is morning.", ja="asa desu.")
    translate(conn, "content", ja="manzoku")
    japanese = in_japanese(owner)
    told = details(japanese)["told"]
    # Translated, or as it was written, marked as English.
    assert told["observation"] == [
        {"text": "asa desu."},
        {"text": ""},
        {"text": "You are home.", "lang": "en"},
    ]
    assert told["feelings"] == "manzoku"
    when = {"time": town_moment(japanese.words, told_at, owner.clock)}
    assert told["at"] == japanese.words.parts("details.told_at", when=when)
    assert when in told["at"]


def test_what_was_written_is_marked_english_while_it_has_no_translation(town):
    conn, owner, _ = town
    think(conn, NOW, "That loose spring again.")
    translate(conn, "That loose spring again.", ja="mata bane")
    [thought] = details(in_japanese(owner))["thinking"]["thoughts"]
    assert thought["considered"] == {"text": "mata bane"}
    assert thought["because"] == {"text": "I like taking things apart.", "lang": "en"}
    # In English, nothing is marked.
    [thought] = details(owner)["thinking"]["thoughts"]
    assert thought["because"] == {"text": "I like taking things apart."}


def test_a_craft_s_own_move_in_a_thought_is_translated_too(world):
    conn, context = world
    think(conn, NOW + timedelta(minutes=1), "Wood.", moves=("practice whittling",))
    translate(conn, "practice whittling", ja="kezuri o renshuu suru")
    japanese = in_japanese(context)
    newest = details(japanese)["thinking"]["thoughts"][0]
    chose = japanese.words.say("thoughts.chose", moves="kezuri o renshuu suru")
    assert newest["chose"] == chose
