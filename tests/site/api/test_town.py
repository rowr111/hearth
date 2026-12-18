"""The Town page's data: its panels and its cards, in each language."""

import json
import random
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from api_town import (
    JUNIPER_IN_JAPANESE,
    NOW,
    RESIDENT,
    TOWN,
    in_japanese,
    strings,
    translate,
)
from api_town import think as think_at
from fakes import Choose
from gifting import BELL, FROG, SHELL
from loop_town import make_loop

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.making.cabinet import Cabinet
from hearth.making.tunes import read_tune
from hearth.making.works import MUSIC, PAINTING, Occasion, Works
from hearth.reading.books import Shelf, load_books
from hearth.remembering.diary import Diary
from hearth.remembering.lookups import Lookups, Source, Topic
from hearth.remembering.memory import Memory
from hearth.resident.threads import ProposedThread, Threads
from hearth.site.api.shared.page import real_moment, town_moment
from hearth.site.api.shared.works import read_tune_once
from hearth.site.api.town import (
    GAUGE_HIGH,
    GAUGE_LOW,
    GAUGES,
    LOOKUPS_SHOWN,
    MENDED_SHOWN,
    OPEN_METEO,
    cards,
    panels,
    weather_shown,
)
from hearth.site.context import Viewer, load_page_context
from hearth.site.when import day_label
from hearth.site.words import load_words
from hearth.state import WEATHER, WORLD
from hearth.town.clock import ManualClock, day_number
from hearth.town.finds import Find, Finds
from hearth.town.gifts import Offerings
from hearth.town.mending import Mending
from hearth.town.moves import NEEDS
from hearth.town.weather import Weather
from hearth.town.world import Underway, WorldState
from hearth.translations import Translations

ENGLISH = load_words()["en"]
RISKY = "<script>x</script>"
CREDIT = {"link": {"href": OPEN_METEO, "text": "Open-Meteo"}}


def stepped(database, label="tidy the den", at=NOW, later=timedelta()):
    """The panels `later` after one step, at `at`, of a loop whose mind chooses
    `label`."""
    path, conn = database
    clock = ManualClock(at)
    make_loop(conn, clock, Choose(label)).step()
    clock.advance(later)
    return panels(load_page_context(path, TOWN, RESIDENT, clock))


def now_panels(database):
    """The panels at NOW, as the database stands."""
    path, _ = database
    return panels(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))


def shown_cards(database, diary=None):
    path, _ = database
    clock = ManualClock(NOW)
    return cards(replace(load_page_context(path, TOWN, RESIDENT, clock), diary=diary))


def japanese(database):
    """A page context in Japanese, the resident named in Japanese too."""
    path, _ = database
    return in_japanese(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))


def think(conn, minutes, consider):
    think_at(conn, NOW + timedelta(minutes=minutes), consider)


def open_thread(conn, text, kind):
    evidence = "the pocket watch ticked"
    proposed = ProposedThread(text, evidence, kind=kind)
    Threads(conn).revise([proposed], [f"At last {evidence} again."], NOW)


def span(start, end, now=None):
    """When something under way began and ends, as said under the town at `now`
    (by default, as it begins): a time of day alone when it is today."""
    clock = ManualClock(start)
    today = day_number(now or start)
    began, ends = (
        {
            "time": town_moment(
                ENGLISH, moment, clock, time_only=day_number(moment) == today
            )
        }
        for moment in (start, end)
    )
    return ENGLISH.parts("under.span", start=began, end=ends)


# --- Before anything ---------------------------------------------------------------


def test_before_anything_all_but_the_top_say_it_is_waking_up(database):
    shown = now_panels(database)
    assert shown["waking"] == "Juniper is just waking up."
    assert (shown["needs"], shown["right"], shown["under"]) == (None, None, None)
    [when, _] = shown["top"]["when"]
    assert when["time"]["shown"].startswith(day_label(ENGLISH, day_number(NOW)))


def test_before_anything_it_is_waking_up_in_japanese(database):
    context = japanese(database)
    waking = context.words.say("panels.waking", name=JUNIPER_IN_JAPANESE)
    assert panels(context)["waking"] == waking


# --- The top -----------------------------------------------------------------------


def test_the_top_tells_the_town_s_day_and_time(database):
    top = stepped(database)["top"]
    # In town time in full, with the part of the day; its real moment in the tooltip.
    when = town_moment(ENGLISH, NOW, ManualClock(NOW))
    assert when["datetime"] == NOW.isoformat()
    assert top == {
        "when": [{"time": when}, ", afternoon"],
        "weather": None,
        "birthday": None,
    }


def test_on_its_birthday_in_the_town_the_top_says_so(database):
    path, _ = database
    # Day 366, the first of year 2 (2000 was a leap year: days, not dates).
    birthday = datetime(2000, 12, 31, 15).astimezone()
    clock = ManualClock(birthday)
    top = panels(load_page_context(path, TOWN, RESIDENT, clock))["top"]
    assert top["birthday"] == (
        "Today is Juniper's birthday in the town: Juniper came to live here a year "
        "ago today."
    )
    clock.advance(timedelta(days=365))  # day 1 of year 3
    top = panels(load_page_context(path, TOWN, RESIDENT, clock))["top"]
    assert "came to live here 2 years ago today." in top["birthday"]
    clock.advance(timedelta(days=1))
    top = panels(load_page_context(path, TOWN, RESIDENT, clock))["top"]
    assert top["birthday"] is None
    # In Japanese, with its name in Japanese.
    context = in_japanese(
        load_page_context(path, TOWN, RESIDENT, ManualClock(birthday))
    )
    said = context.words.say("panels.birthday", count=1, name=JUNIPER_IN_JAPANESE)
    assert panels(context)["top"]["birthday"] == said


def test_the_top_tells_the_weather_and_credits_where_it_is_from(database):
    _, conn = database
    rain = Weather(NOW - timedelta(minutes=20), "rain", 6.0, 10.0, 15.0)
    with conn:
        WEATHER.save(conn, rain, NOW)
    weather = stepped(database)["top"]["weather"]
    assert weather["brief"] == "Rain, 6 degrees"
    assert weather["credit"] == ["(weather from ", CREDIT, ")"]


@pytest.mark.parametrize(
    ("weather", "daylight", "brief"),
    [
        (("rain", 5.4, 45.0, 70.0), True, "Rain, 5 degrees, strong wind"),
        (("clear", 21.0, 10.0, 15.0), True, "Sunny, 21 degrees"),
        (("clear", 3.0, 10.0, 15.0), False, "Clear, 3 degrees"),
        (("partly cloudy", 9.0, 12.0, 25.0), True, "Partly cloudy, 9 degrees, breezy"),
        (("storm", -0.4, 10.0, 15.0), True, "Storm, 0 degrees, strong wind"),
    ],
)
def test_the_weather_in_a_few_words(weather, daylight, brief):
    shown = weather_shown(ENGLISH, Weather(NOW, *weather), daylight)
    assert shown["brief"] == brief
    assert weather_shown(ENGLISH, None, daylight) is None


def test_the_weather_and_the_part_of_the_day_in_japanese(database):
    _, conn = database
    windy = Weather(NOW - timedelta(minutes=20), "clear", 13.0, 25.0, 30.0)
    with conn:
        WEATHER.save(conn, windy, NOW)
    context = japanese(database)
    words = context.words
    top = panels(context)["top"]
    sky = words.say("weather.separator").join(
        [
            words.say("weather.sky.sunny"),
            words.say("weather.degrees", degrees=13),
            words.say("weather.wind.breeze"),
        ]
    )
    assert top["weather"] == {
        "brief": sky,
        "credit": words.parts("weather.credit", source=CREDIT),
    }
    afternoon = words.say("time.parts.afternoon")
    assert any(afternoon in part for part in top["when"] if isinstance(part, str))


# --- The town's own words ------------------------------------------------------------


def test_the_town_s_own_parts_say_what_they_are(database):
    words = now_panels(database)["words"]
    assert words == {
        "canvas": "Juniper's town, drawn in pixels.",
        "inside": "Inside",
        "outside": "Outside",
        "showTown": "Show the town",
        "showInside": "Show inside",
        "hints": {"show": "Show what can be clicked"},
        "follow": "Back to Juniper",
        "names": {
            "cards": {
                "mail": "The mailbox",
                "board": "The noticeboard",
                "finds": "On the shelf",
                "diary": "Today's diary",
                "terminal": "The old terminal",
                "mending": "Half-mended things",
                "writing": "The writing cabinet",
                "jukebox": "The jukebox",
                "books": "The bookshelf",
                "frame": "A frame",
                "storage": "Art storage",
                "crate": "The record crate",
                "hollow": "The willow's hollow",
            },
            "places": {
                "home": "Home",
                "workshop": "The workshop",
                "gallery": "The gallery",
                "garden": "The garden",
                "stream": "The path by the stream",
            },
        },
    }


def test_every_card_is_named_for_the_hover_and_every_clickable_thing_has_one(
    database,
):
    words = now_panels(database)["words"]
    path, _ = database
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    assert words["names"]["cards"].keys() == cards(context).keys() - {"updated"}
    town_map = json.loads(context.assets.town_map)
    placed = [
        thing
        for view in (town_map, *town_map["rooms"].values())
        for thing in view["objects"]
    ]
    for thing in placed:
        if "card" in thing:
            assert thing["card"] in words["names"]["cards"]
        elif thing.get("place") in town_map["rooms"]:
            assert thing["place"] in words["names"]["places"]


def test_the_town_s_own_parts_in_japanese_are_worded_in_japanese(database):
    context = japanese(database)
    english, words = context.assets.wording["en"], context.words
    said = panels(context)["words"]
    for key, shown in [
        ("town.inside", said["inside"]),
        ("town.outside", said["outside"]),
        ("town.show_town", said["showTown"]),
        ("town.show_inside", said["showInside"]),
        ("town.hints_show", said["hints"]["show"]),
        ("cards.mail.title", said["names"]["cards"]["mail"]),
    ]:
        assert shown == words.say(key)
        assert shown != english.say(key)
    assert said["canvas"] == words.say("town.canvas", name=JUNIPER_IN_JAPANESE)
    assert said["follow"] == words.say("town.follow", name=JUNIPER_IN_JAPANESE)
    # A building by its place's name in Japanese, as its name is, with no capital.
    assert (
        said["names"]["places"]["workshop"]
        == context.town_words.places["workshop"].name
    )


def test_a_named_town_is_named_by_its_drawing_in_each_language(database):
    path, _ = database
    sukurappuuddo = "".join(
        map(chr, (0x30B9, 0x30AF, 0x30E9, 0x30C3, 0x30D7, 0x30A6, 0x30C3, 0x30C9))
    )
    resident = replace(
        RESIDENT, town="Scrapwood", names={"ja": {"town": sukurappuuddo}}
    )
    context = load_page_context(path, TOWN, resident, ManualClock(NOW))
    canvas = panels(context)["words"]["canvas"]
    assert canvas == "Scrapwood, Juniper's town, drawn in pixels."
    japanese = replace(context, language="ja")
    said = japanese.words.say("town.canvas_town", name="Juniper", town=sukurappuuddo)
    assert panels(japanese)["words"]["canvas"] == said


# --- The needs ---------------------------------------------------------------------


def test_each_need_has_a_gauge():
    assert set(GAUGES) == set(NEEDS)


def test_the_needs_are_gauges_from_nothing_to_full(database):
    needs = stepped(database)["needs"]
    assert needs["label"] == "How well each of Juniper's needs is met"
    labels = [gauge["label"] for gauge in needs["gauges"]]
    assert labels == [*(ENGLISH.say(f"gauges.{g}") for g in GAUGES), "Mood"]
    assert all(0 <= gauge["value"] <= 1 for gauge in needs["gauges"])
    assert (needs["low"], needs["high"]) == (GAUGE_LOW, GAUGE_HIGH)


# --- The right ---------------------------------------------------------------------


def test_the_thinking_box_shows_only_the_newest_thought_and_links_to_them_all(
    database,
):
    _, conn = database
    stepped(database)
    for minute, words in [(1, "The first thought."), (2, "The newest thought.")]:
        think(conn, minute, words)
    thinking = now_panels(database)["right"]["thinking"]
    assert thinking["heading"] == "Thinking"
    assert thinking["thought"]["considered"] == {"text": "The newest thought."}
    assert "The first thought." not in json.dumps(thinking)
    assert thinking["more"] == {
        "href": "/details#thinking",
        "text": "All of Juniper's thoughts",
    }


def test_the_feed_box_shows_the_newest_lines_but_what_it_is_doing_now(database):
    _, conn = database
    memory = Memory(conn)
    for minutes, kind, text in [
        (40, "noticed", "a robin sang"),
        (30, "did", "watered the herbs"),
        (20, "noticed", "a bee bumbled past"),
        (10, "felt", "felt calm"),
    ]:
        memory.add_feed(NOW - timedelta(minutes=minutes), kind, text)
    lately = stepped(database)["right"]["lately"]  # its turn: it starts tidying
    assert lately["heading"] == "Just now"
    # What it is doing now is said under the town, not here; the newest three.
    assert [line["what"]["text"] for line in lately["lines"]] == [
        "felt calm",
        "a bee bumbled past",
        "watered the herbs",
    ]
    assert lately["more"] == {
        "href": "/details#feed",
        "text": "Everything that has happened",
    }


def test_the_right_no_longer_shows_what_it_is_up_to(database):
    _, conn = database
    open_thread(conn, "mend the pocket watch", "project")
    Letters(conn).leave(KEEPER, NOW, "Hello, Juniper!")
    Board(conn).pin(NOW, "wish", "a new spring for the clock")
    right = json.dumps(stepped(database)["right"])
    for gone in ("Right now", "Earlier thoughts", "Working on", "On the noticeboard"):
        assert gone not in right
    assert "mend the pocket watch" not in right
    assert "mail waiting" not in right


# --- Under the town ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "doing"),
    [
        ("tidy the den", "Juniper is tidying the den, at home."),
        ("go to the garden", "Juniper is walking to the garden."),
    ],
)
def test_under_the_town_it_says_what_it_is_doing_and_where(database, label, doing):
    assert stepped(database, label)["under"]["doing"] == doing


@pytest.mark.parametrize(
    ("label", "doing"),
    [
        ("look around the garden", "Juniper is looking around the garden."),
        ("water the herbs", "Juniper is watering the herbs, in the garden."),
    ],
)
def test_where_it_is_goes_unsaid_when_what_it_is_doing_names_it(database, label, doing):
    _, conn = database
    stepped(database)
    garden = TOWN.activities_in(TOWN.places["garden"])
    activity = next(a for a in garden if a.label == label)
    underway = Underway(activity, NOW, NOW + timedelta(minutes=activity.minutes))
    state = WorldState(location="garden", underway=underway)
    with conn:
        WORLD.save(conn, state, NOW)
    assert now_panels(database)["under"]["doing"] == doing


def test_under_the_town_it_says_when_it_began_and_ends_and_how_far_along(database):
    under = stepped(database, "tidy the den", later=timedelta(minutes=5))["under"]
    assert under["along"] == {
        "span": span(NOW, NOW + timedelta(minutes=20)),
        "value": 0.25,
        "label": "How far along",
    }


def test_a_walk_has_its_bar_too(database):
    along = stepped(database, "go to the garden")["under"]["along"]
    assert along["span"] == span(NOW, NOW + timedelta(minutes=2))
    assert along["value"] == 0


def test_what_lasts_until_dawn_says_until_when_in_full_since_it_is_the_next_day(
    database,
):
    night = datetime(2026, 11, 27, 23).astimezone()
    dawn = datetime(2026, 11, 28, 7).astimezone()
    under = stepped(database, "sleep", at=night, later=timedelta(hours=2))["under"]
    assert under["doing"] == "Juniper is sleeping, at home."
    assert under["along"]["span"] == span(night, dawn)
    [start, _, end] = under["along"]["span"]
    assert not start["time"]["shown"].startswith("Year")
    assert end["time"]["shown"].startswith(day_label(ENGLISH, day_number(dawn)))
    assert under["along"]["value"] == 0.25


def test_what_began_on_an_earlier_day_says_when_in_full_and_today_s_end_as_a_time(
    database,
):
    night = datetime(2026, 11, 27, 23).astimezone()
    dawn = datetime(2026, 11, 28, 7).astimezone()
    later = timedelta(hours=6)
    under = stepped(database, "sleep", at=night, later=later)["under"]
    assert under["along"]["span"] == span(night, dawn, now=night + later)
    [start, _, end] = under["along"]["span"]
    assert start["time"]["shown"].startswith(day_label(ENGLISH, day_number(night)))
    assert not end["time"]["shown"].startswith("Year")


def test_with_nothing_under_way_there_is_no_bar(database):
    _, conn = database
    stepped(database)
    with conn:
        WORLD.save(conn, WorldState(location="home"), NOW)
    assert now_panels(database)["under"] == {
        "doing": "Juniper is at home.",
        "along": None,
    }


def test_what_juniper_wrote_comes_as_text_never_html_in_the_panels(database):
    _, conn = database
    stepped(database)
    think(conn, 1, f"An older thought about {RISKY}.")
    think(conn, 2, f"A thought about {RISKY}.")
    open_thread(conn, f"find {RISKY} for the pocket watch", "project")
    Board(conn).pin(NOW, "question", f"who left {RISKY}?")
    Memory(conn).add_feed(NOW, "noticed", f"noticed {RISKY}")
    shown = now_panels(database)
    assert "&lt;" not in json.dumps(shown)
    # The newest thought and what it noticed: the rest is not shown on the right.
    assert sum(RISKY in text for text in strings(shown["right"])) == 2


# --- The cards ---------------------------------------------------------------------


def test_the_mailbox_card_counts_the_letters_waiting_in_each_language(database):
    _, conn = database
    letters = Letters(conn)
    letters.leave(KEEPER, NOW - timedelta(hours=1), "One.")
    assert shown_cards(database)["mail"]["waiting"] == "1 letter waiting for Juniper."
    letters.leave(KEEPER, NOW, "Two.")
    assert shown_cards(database)["mail"]["waiting"] == "2 letters waiting for Juniper."
    context = japanese(database)
    said = context.words.say("cards.mail.waiting", count=2, name=JUNIPER_IN_JAPANESE)
    assert cards(context)["mail"]["waiting"] == said


def test_the_cards_in_japanese_are_worded_in_japanese(database):
    _, conn = database
    Board(conn).pin(NOW, "wish", "a new spring")
    Works(conn).start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "It began.",
        Occasion(NOW, "home"),
    )
    context = japanese(database)
    english, words = context.assets.wording["en"], context.words
    shown = cards(context)
    # The cabinet's line under a title is worded in Japanese, with its own commas.
    [lantern] = shown["writing"]["loose"]["items"]
    comma = chr(0x3001)
    assert lantern["status"][1] == comma + words.say("works.parts", count=1) + comma
    for card, keys in {
        "mail": ("title", "nothing", "leave_note"),
        "board": ("title", "answer"),
        "finds": ("title", "nothing"),
        "diary": ("title", "nothing"),
        "terminal": ("title", "nothing"),
        "mending": ("title", "nothing", "mended", "along.not_started"),
        "writing": ("title", "nothing", "loose", "folders"),
        "jukebox": ("title", "nothing"),
    }.items():
        texts = strings(shown[card])
        for key in keys:
            assert words.say(f"cards.{card}.{key}") in texts
            assert english.say(f"cards.{card}.{key}") not in texts
    assert shown["writing"]["back"] == words.say("works.back")
    archive = shown["writing"]["archive"]
    assert archive["title"] == words.say("cards.archive.title")
    assert shown["writing"]["archiveLink"] == (
        words.say("cards.writing.archive", count=0)
    )
    days = words.say("cards.diary.days", name=JUNIPER_IN_JAPANESE)
    assert shown["diary"]["link"] == {"href": "/days", "text": days}
    # The kind of pin is worded, but keeps its own name for the page's colors.
    [pin] = shown["board"]["items"]
    assert (pin["kind"], pin["kindShown"]) == (
        "wish",
        words.say("cards.board.kinds.wish"),
    )


def test_the_panels_in_japanese_are_worded_in_japanese(database):
    _, conn = database
    make_loop(conn, ManualClock(NOW), Choose("tidy the den")).step()
    context = japanese(database)
    english, words = context.assets.wording["en"], context.words
    shown = panels(context)
    right = strings(shown["right"])
    for key in ("lately", "whole_feed"):
        assert words.say(f"panels.{key}") in right
        assert english.say(f"panels.{key}") not in right
    assert words.say("panels.all_thoughts", name=JUNIPER_IN_JAPANESE) in right
    assert words.say("details.thinking") in right
    assert shown["needs"]["label"] == (
        words.say("panels.needs", name=JUNIPER_IN_JAPANESE)
    )
    # A Japanese sentence around its name, and the bar named in Japanese.
    assert shown["under"]["doing"].startswith(JUNIPER_IN_JAPANESE)
    assert shown["under"]["along"]["label"] == words.say("under.along")


def test_the_noticeboard_card_offers_a_way_to_answer_each_pin(database):
    _, conn = database
    board = Board(conn)
    asked = board.pin(NOW - timedelta(hours=2), "question", "Who hums at night?")
    wished = board.pin(NOW - timedelta(hours=1), "wish", "a new spring")
    hummed = board.pin(NOW - timedelta(hours=1), "question", "Who hums by day?")
    # Answered as soon as a note about it is sent, before Juniper reads it.
    letters = Letters(conn)
    yours = letters.leave(KEEPER, NOW, "Here is a spring.", wished.id)
    mossy = People(conn).add("Mossy", NOW)
    theirs = letters.leave(mossy.id, NOW, "The bees.", hummed.id)
    letters.screened(theirs, True, NOW)
    card = shown_cards(database)["board"]
    assert card["title"] == "The noticeboard"
    pins = {pin["said"]["text"]: pin for pin in card["items"]}
    # Each by its id, so the page knows which it showed.
    assert [pins[pin.text]["id"] for pin in (asked, wished, hummed)] == [
        asked.id,
        wished.id,
        hummed.id,
    ]
    assert pins["Who hums at night?"]["answer"] == {
        "href": f"/note?about={asked.id}",
        "text": "Answer this",
    }
    assert pins["Who hums at night?"]["answered"] is None
    assert pins["a new spring"]["answered"] == "answered"
    # Answered by someone else, it may still be answered by another person's note.
    assert pins["Who hums by day?"]["answered"] == "answered"
    assert pins["Who hums by day?"]["answer"]["href"] == f"/note?about={hummed.id}"
    # Answered by the owner, it leads to the conversation their answer began.
    assert pins["a new spring"]["answer"] == {
        "href": f"/note#conversation-{yours.conversation}",
        "text": "Your conversation about this",
    }


def test_the_mailbox_card_says_what_is_waiting_and_the_latest_letters(database):
    _, conn = database
    letters = Letters(conn)
    first = letters.leave(KEEPER, NOW - timedelta(days=1), "Hello, Juniper!")
    letters.mark_read([first], NOW - timedelta(hours=20))
    letters.reply([first], NOW - timedelta(hours=19), "Dear Keeper, the moss is soft.")
    letters.leave(KEEPER, NOW, "How is the moss?")
    card = shown_cards(database)["mail"]
    assert card["waiting"] == "1 letter waiting for Juniper."
    # Newest first.
    assert [letter["said"]["text"] for letter in card["letters"]] == [
        "How is the moss?",
        "Dear Keeper, the moss is soft.",
        "Hello, Juniper!",
    ]
    # A letter crosses from the reader's world: in real time, in full.
    newest, reply, _ = card["letters"]
    assert newest["status"] == ["from you, ", {"time": real_moment(ENGLISH, NOW)}]
    replied = real_moment(ENGLISH, NOW - timedelta(hours=19))
    assert reply["status"] == ["from Juniper, ", {"time": replied}]
    assert card["link"] == {"href": "/note", "text": "Leave a note"}


def test_the_mailbox_card_names_a_friend_and_juniper_s_reply_to_them(database):
    _, conn = database
    mossy = People(conn).add("Mossy", NOW - timedelta(days=2))
    letters = Letters(conn)
    note = letters.leave(mossy.id, NOW - timedelta(hours=3), "Hello from the hill.")
    letters.screened(note, True, NOW - timedelta(hours=3))
    letters.mark_read([note], NOW - timedelta(hours=2))
    letters.reply([note], NOW - timedelta(hours=1), "Hello, Mossy.")
    letters.leave(KEEPER, NOW, "And hello from me.")
    statuses = [
        letter["status"][0] for letter in shown_cards(database)["mail"]["letters"]
    ]
    assert statuses == ["from you, ", "from Juniper to Mossy, ", "from Mossy, "]


def test_a_letter_on_the_mailbox_card_opens_to_the_whole_of_it(database):
    _, conn = database
    long = " ".join(f"word{n}" for n in range(60)) + "\nA second line & more."
    Letters(conn).leave(KEEPER, NOW, long)
    [letter] = shown_cards(database)["mail"]["letters"]
    start = letter["start"]["text"]
    assert start.startswith("word0 ")
    assert "word59" not in start  # folded to its start
    assert "..." in start
    assert letter["said"] == {"text": long}


def test_the_mailbox_card_for_a_visitor_names_the_keeper_and_leads_to_the_letters(
    database,
):
    _, conn = database
    letters = Letters(conn)
    mine = letters.leave(KEEPER, NOW - timedelta(hours=1), "Hello!")
    letters.mark_read([mine], NOW)
    letters.reply([mine], NOW, "Hello back.")
    path, _ = database
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    card = cards(replace(context, viewer=Viewer(person=None)))["mail"]
    statuses = [letter["status"][0] for letter in card["letters"]]
    assert statuses == ["from Juniper to the Keeper, ", "from the Keeper, "]
    assert card["link"] == {"href": "/letters", "text": "Read the letters"}
    assert "/note" not in json.dumps(card)


def test_the_noticeboard_card_offers_visitors_no_way_to_answer(database):
    path, conn = database
    Board(conn).pin(NOW, "wish", "I wish for a lantern.")
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    [pin] = cards(replace(context, viewer=Viewer(person=None)))["board"]["items"]
    assert pin["answer"] is None
    [pin] = cards(context)["board"]["items"]
    assert pin["answer"]["href"].startswith("/note?about=")


def test_a_friend_answers_the_noticeboard_and_leaves_notes_on_letters(database):
    path, conn = database
    mossy = People(conn).add("Mossy", NOW)
    pin = Board(conn).pin(NOW, "wish", "I wish for a lantern.")
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    mossys = replace(context, viewer=Viewer.at_front_door(mossy.id))
    friends = cards(mossys)
    [item] = friends["board"]["items"]
    assert item["answer"] == {"href": f"/letters?about={pin.id}", "text": "Answer this"}
    assert friends["mail"]["link"] == {"href": "/letters", "text": "Leave a note"}
    # Once they have answered it, it leads to their conversation on Letters.
    theirs = Letters(conn).leave(mossy.id, NOW, "A paper one.", pin.id)
    [item] = cards(mossys)["board"]["items"]
    assert item["answer"]["href"] == f"/letters#conversation-{theirs.conversation}"


def test_the_right_leads_everyone_to_where_a_note_is_left(database):
    path, conn = database
    make_loop(conn, ManualClock(NOW), Choose("tidy the den")).step()
    mossy = People(conn).add("Mossy", NOW)
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    text = ENGLISH.say("panels.leave_note", name="Juniper")
    for who, href in [
        (context, "/note"),
        (replace(context, viewer=Viewer.at_front_door(mossy.id)), "/letters"),
        (replace(context, viewer=Viewer(person=None)), "/letters"),
    ]:
        assert panels(who)["right"]["note"] == {"href": href, "text": text}


def test_the_shelf_card_shows_what_it_kept_newest_first(database):
    _, conn = database
    finds = Finds(
        conn,
        [
            Find("a rusty key", "stream", "object", "a rusty key"),
            Find("a blue bead", "garden", "object", "a blue bead"),
        ],
    )
    for days, place in [(3, "stream"), (1, "garden")]:
        at = NOW - timedelta(days=days)
        finds.come_across(place, at, random.Random(1))
        finds.keep_held(at)
    items = shown_cards(database)["finds"]["items"]
    assert [item["text"] for item in items] == [
        "a blue bead, found in the garden",
        "a rusty key, found on the path by the stream",
    ]
    found = town_moment(ENGLISH, NOW - timedelta(days=3), ManualClock(NOW))
    assert items[1]["at"] == found


def mend(mending, thing, at):
    """Every go mending `thing` takes, each at `at`: the thing, mended."""
    while thing.mended_at is None:
        thing = mending.work(thing, "A go.", at).thing
    return thing


def test_the_shelf_card_shows_what_it_mended_by_when_it_was_mended(database):
    _, conn = database
    finds = Finds(
        conn,
        [
            Find("a rusty key", "stream", "object", "a rusty key"),
            Find("a blue bead", "garden", "object", "a blue bead"),
        ],
    )
    for days, place in [(3, "stream"), (1, "garden")]:
        at = NOW - timedelta(days=days)
        finds.come_across(place, at, random.Random(1))
        finds.keep_held(at)
    # On the shelf of half-mended things since before its first day.
    mending = Mending(conn)
    _, umbrella = mending.shelf()
    mend(mending, umbrella, NOW - timedelta(days=2))
    items = shown_cards(database)["finds"]["items"]
    assert [item["text"] for item in items] == [
        "a blue bead, found in the garden",
        "an umbrella, found in the workshop and mended",
        "a rusty key, found on the path by the stream",
    ]
    mended = town_moment(ENGLISH, NOW - timedelta(days=2), ManualClock(NOW))
    assert items[1]["at"] == mended


def test_the_desk_card_shows_today_s_diary(database, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(NOW - timedelta(hours=1), "The moss was soft today.")
    card = shown_cards(database, diary)["diary"]
    assert card["title"] == "Today's diary"
    [entry] = card["items"]
    assert entry["said"] == {"text": "The moss was soft today."}
    assert card["link"] == {"href": "/days", "text": "Juniper's days"}


def test_the_terminal_card_shows_what_it_looked_up_newest_first(database):
    _, conn = database
    lookups = Lookups(conn)
    moss = Topic("question", "7", "why does moss grow?")
    wiki = Source("Moss - Wikipedia", "https://en.wikipedia.org/wiki/Moss")
    # The same page's title at another address, as a mirror's.
    mirror = Source("Moss - Wikipedia", "https://en.m.wikipedia.org/wiki/Moss")
    untitled = Source("https://example.org/moss", "https://example.org/moss")
    lookups.record(
        NOW - timedelta(hours=3),
        moss,
        "found",
        "Moss keeps damp in the shade.",
        [wiki, mirror, untitled],
        searches=1,
        pages=1,
    )
    moths = Topic("interest", "1", "moths")
    lookups.record(NOW - timedelta(hours=2), moths, "declined")
    herons = Topic("interest", "2", "herons")
    lookups.record(NOW - timedelta(hours=1), herons, "hummed")
    card = shown_cards(database)["terminal"]
    assert card["title"] == "The old terminal"
    herons, moths, moss = card["items"]  # newest first
    # What it found, and the titles of the pages it read, each once.
    assert moss["topic"] == {"text": "why does moss grow?"}
    assert moss["at"] == town_moment(
        ENGLISH, NOW - timedelta(hours=3), ManualClock(NOW)
    )
    assert moss["found"] == {"text": "Moss keeps damp in the shade."}
    assert (moss["outcome"], moss["read"]) == (None, ["Moss - Wikipedia"])
    assert card["readHeading"] == ENGLISH.say("cards.terminal.read")
    # The tries that found nothing say how they went.
    assert (moths["outcome"], moths["found"]) == ("thought better of it", None)
    assert herons["outcome"].startswith("the terminal only hummed")
    # No links, and no addresses: not the pages' it read.
    assert "http" not in json.dumps(card)
    assert "example." not in json.dumps(card)


def test_the_terminal_card_shows_only_the_latest_few(database):
    _, conn = database
    lookups = Lookups(conn)
    for hours in range(LOOKUPS_SHOWN + 1):
        topic = Topic("interest", str(hours), f"topic number {hours}")
        lookups.record(NOW - timedelta(hours=hours), topic, "declined")
    items = shown_cards(database)["terminal"]["items"]
    assert len(items) == LOOKUPS_SHOWN
    assert f"topic number {LOOKUPS_SHOWN}" not in json.dumps(items)  # the oldest


def shelve(conn, name, wrong, goes=3):
    """Something broken, found by the stream and shelved to be mended."""
    finds = Finds(conn, ())
    finds.record(Find(name, "stream", "object", name, wrong=wrong), NOW, made_up=True)
    return Mending(conn).take_held(NOW, goes)


def test_the_mending_card_shows_the_shelf_how_far_along_and_what_is_next(database):
    _, conn = database
    mending = Mending(conn)
    box, umbrella = mending.shelf()
    mending.work(box, "Opened it up.", NOW - timedelta(hours=2))
    mending.work(umbrella, "Straightened one rib.", NOW - timedelta(hours=1))
    shelve(conn, "a cracked teapot", "its spout is chipped")
    card = shown_cards(database)["mending"]
    assert card["title"] == "Half-mended things"
    # Oldest first; how far along in words, never goes, the next one saying so.
    box, umbrella, teapot = card["items"]
    assert box == {
        "said": [
            "a little brass music box: ",
            {"said": {"text": "it plays three notes and stops"}},
        ],
        "along": "partway mended, next at the workbench",
        "note": {"text": "Opened it up."},
    }
    assert (umbrella["along"], umbrella["note"]) == (
        "nearly mended",
        {"text": "Straightened one rib."},
    )
    assert (teapot["along"], teapot["note"]) == ("not started yet", None)
    assert card["mended"] == []


def test_the_mending_card_shows_what_it_mended_lately_newest_first(database):
    _, conn = database
    mending = Mending(conn)
    box, umbrella = mending.shelf()
    mend(mending, umbrella, NOW - timedelta(days=2))
    mend(mending, box, NOW - timedelta(days=1))
    card = shown_cards(database)["mending"]
    # Nothing is left on the shelf.
    assert (card["items"], card["nothing"]) == ([], "Nothing on the shelf.")
    assert card["mendedHeading"] == "Mended lately"
    box, umbrella = card["mended"]
    assert box == {
        "name": "a little brass music box",
        "at": town_moment(ENGLISH, NOW - timedelta(days=1), ManualClock(NOW)),
    }
    assert umbrella["name"] == "an umbrella"


def test_the_mending_card_shows_only_the_few_mended_latest(database):
    _, conn = database
    mending = Mending(conn)
    for hours in range(MENDED_SHOWN + 1):
        thing = shelve(conn, f"a teapot number {hours}", "it is chipped", goes=2)
        mend(mending, thing, NOW - timedelta(hours=hours))
    mended = shown_cards(database)["mending"]["mended"]
    assert len(mended) == MENDED_SHOWN
    assert mended[0]["name"] == "a teapot number 0"
    assert f"a teapot number {MENDED_SHOWN}" not in json.dumps(mended)  # the oldest


def test_the_mending_card_in_japanese_says_what_juniper_wrote_as_translated(
    database,
):
    _, conn = database
    translate(conn, "an umbrella", ja="kasa")
    translate(conn, "two of its ribs are bent", ja="hone ga nihon magatte iru")
    context = japanese(database)
    words = context.words
    box, umbrella = cards(context)["mending"]["items"]
    wrong = {"said": {"text": "hone ga nihon magatte iru"}}
    assert umbrella["said"] == words.parts(
        "cards.mending.thing", name="kasa", wrong=wrong
    )
    assert umbrella["along"] == words.say("cards.mending.along.not_started")
    # Marked English while it has no translation.
    english = {"text": "it plays three notes and stops", "lang": "en"}
    assert box["said"][-1] == {"said": english}


def test_each_frame_shows_what_hangs_in_it_and_art_storage_the_rest(database):
    _, conn = database
    works = Works(conn)
    sun = "circle 1 1 1 fill #000"
    old = works.painting(
        "a sketch",
        "Old",
        "the moon",
        sun,
        Occasion(NOW - timedelta(days=2), "workshop"),
    )
    pond = works.painting(
        "a study",
        "Pond",
        "the pond",
        sun,
        Occasion(NOW - timedelta(days=1), "workshop"),
    )
    hung = works.painting("a sketch", "Noon", "the sun", sun, Occasion(NOW, "workshop"))
    works.put_up(hung.id, PAINTING, 2)
    shown = shown_cards(database)
    frames = shown["frame"]
    assert (frames["title"], frames["nothing"], frames["close"]) == (
        "A frame",
        "Nothing hangs here yet.",
        "Close",
    )
    assert [frame and frame["title"]["text"] for frame in frames["frames"]] == [
        None,
        "Noon",
        None,
        None,
        None,
        None,
    ]
    assert frames["frames"][1]["picture"] == f"/paintings/{hung.id}.webp"
    storage = shown["storage"]
    assert (storage["title"], storage["nothing"]) == (
        "Art storage",
        "No paintings in art storage yet.",
    )
    # What does not hang, newest first, this month's (November's, as it is now).
    [month] = storage["months"]
    assert (month["month"], month["link"], month["current"]) == (
        "November 2026",
        "November 2026 (2 paintings)",
        True,
    )
    assert storage["thisMonth"] == "November 2026"
    assert [item["picture"] for item in month["items"]] == [
        f"/paintings/{pond.id}.webp",
        f"/paintings/{old.id}.webp",
    ]


def test_art_storage_keeps_each_real_month_apart_the_newest_first(database):
    _, conn = database
    works = Works(conn)
    sun = "circle 1 1 1 fill #000"
    for title, at in (
        ("September", datetime(2026, 9, 30, 12).astimezone()),
        ("October", datetime(2026, 10, 2, 12).astimezone()),
        ("October 2", datetime(2026, 10, 20, 12).astimezone()),
    ):
        works.painting("a sketch", title, title.lower(), sun, Occasion(at, "workshop"))
    storage = shown_cards(database)["storage"]
    assert [
        (month["link"], month["current"], [i["title"]["text"] for i in month["items"]])
        for month in storage["months"]
    ] == [
        ("October 2026 (2 paintings)", False, ["October 2", "October"]),
        ("September 2026 (1 painting)", False, ["September"]),
    ]
    assert storage["nothingThisMonth"] == "None this month yet."
    assert storage["earlier"] == "Earlier months"


def test_art_storage_s_months_are_named_in_the_page_s_language(database):
    _, conn = database
    sun = "circle 1 1 1 fill #000"
    Works(conn).painting("a sketch", "Noon", "noon", sun, Occasion(NOW, "workshop"))
    path, _ = database
    context = in_japanese(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))
    [month] = cards(context)["storage"]["months"]
    assert month["month"] == "2026" + chr(0x5E74) + "11" + chr(0x6708)
    assert month["link"].endswith("1" + chr(0x679A) + chr(0xFF09))


def test_the_jukebox_plays_what_is_in_it_and_the_record_crate_the_rest(database):
    _, conn = database
    works = Works(conn)
    old = works.tune(
        "a march", "Old", "melody C4:1", Occasion(NOW - timedelta(days=2), "x")
    )
    rain = works.tune(
        "a lullaby", "Rain", "melody D4:2", Occasion(NOW - timedelta(days=1), "x")
    )
    hush = works.tune("a waltz", "Hush", "melody E4:4", Occasion(NOW, "x"))
    works.put_up(hush.id, MUSIC, 9)
    works.put_up(old.id, MUSIC, 2)
    # Rain reworked: its latest version is in the crate, its earlier under it.
    rained = works.tune(
        "a lullaby",
        "Rain",
        "melody F4:2",
        Occasion(NOW + timedelta(minutes=1), "x"),
        rain,
    )
    shown = shown_cards(database)
    jukebox = shown["jukebox"]
    assert (jukebox["title"], jukebox["play"], jukebox["stop"]) == (
        "The jukebox",
        "Play",
        "Stop",
    )
    # Newest first, whatever their places, each as Its days plays it.
    assert [item["title"]["text"] for item in jukebox["items"]] == ["Hush", "Old"]
    assert jukebox["items"][0]["number"] == hush.id
    crate = shown["crate"]
    assert (crate["title"], crate["play"], crate["stop"]) == (
        "The record crate",
        "Play",
        "Stop",
    )
    [month] = crate["months"]
    assert month["link"] == "November 2026 (1 tune)"
    [item] = month["items"]
    assert item["title"]["text"] == "Rain"
    assert item["number"] == rained.id
    assert [version["number"] for version in item["earlier"]] == [rain.id]
    assert rained.slot is None


def test_each_tune_is_read_once_however_often_the_cards_are_made(database, monkeypatch):
    _, conn = database
    works = Works(conn)
    rain = works.tune(
        "a lullaby", "Rain", "melody D4:2", Occasion(NOW - timedelta(days=1), "x")
    )
    works.tune("a lullaby", "Rain", "melody F4:2", Occasion(NOW, "x"), rain)
    read: list[str] = []

    def reading(text):
        read.append(text)
        return read_tune(text)

    read_tune_once.cache_clear()
    monkeypatch.setattr("hearth.site.api.shared.works.read_tune", reading)
    shown_cards(database)
    shown_cards(database)
    assert sorted(read) == ["melody D4:2", "melody F4:2"]


def test_a_tune_reworked_in_the_jukebox_comes_to_its_top(database):
    _, conn = database
    works = Works(conn)
    old = works.tune(
        "a march", "Old", "melody C4:1", Occasion(NOW - timedelta(days=2), "x")
    )
    hush = works.tune("a waltz", "Hush", "melody E4:4", Occasion(NOW, "x"))
    works.put_up(old.id, MUSIC, 1)
    works.put_up(hush.id, MUSIC, 2)
    newer = works.tune(
        "a march", "Old", "melody G4:1", Occasion(NOW + timedelta(minutes=1), "x"), old
    )
    jukebox = shown_cards(database)["jukebox"]
    assert [item["title"]["text"] for item in jukebox["items"]] == ["Old", "Hush"]
    assert jukebox["items"][0]["number"] == newer.id


def test_the_writing_cabinet_shows_its_writing_newest_first_a_serial_once(database):
    _, conn = database
    works = Works(conn)
    works.start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "It began.",
        Occasion(NOW - timedelta(days=3), "home"),
    )
    poem = works.piece(
        "a poem",
        "Moss",
        "Moss on the stones.",
        Occasion(NOW - timedelta(days=2), "home"),
    )
    works.next_part(
        1,
        "The Bridge",
        "Then a bridge.",
        "A lamp, a bridge.",
        Occasion(NOW - timedelta(days=1), "home"),
    )
    card = shown_cards(database)["writing"]
    assert card["title"] == "The writing cabinet"
    words = ("opening", "close", "before", "after", "back")
    assert [card[key] for key in words] == [
        "Opening...",
        "Close",
        "The part before",
        "The part after",
        "Back to the list",
    ]
    assert (card["loose"]["name"], card["folders"]) == ("Not filed yet", [])
    lantern, moss = card["loose"]["items"]
    # A serial shows once, by its own title, placed by its newest part.
    newest = town_moment(ENGLISH, NOW - timedelta(days=1), ManualClock(NOW))
    assert lantern["title"] == {"text": "The Lantern Keeper"}
    assert lantern["status"] == [
        {"said": {"text": "a little fiction"}},
        ", 2 parts, ",
        {"time": newest},
    ]
    assert lantern["at"] == newest
    assert lantern["number"] == works.parts(1)[0].id
    # A piece on its own; its text, as a serial's, is asked for by its number.
    assert moss["title"] == {"text": "Moss"}
    assert moss["status"][:2] == [{"said": {"text": "a poem"}}, ", "]
    assert moss["number"] == poem.id
    assert "parts" not in moss


def test_the_writing_cabinet_shows_its_folders_and_what_it_took_out(database):
    _, conn = database
    works, cabinet = Works(conn), Cabinet(conn)
    for days, title in enumerate(["Moss", "Heron", "Rain", "Frost", "Wren"], start=1):
        works.piece(
            "a poem", title, "Again.", Occasion(NOW - timedelta(days=days), "home")
        )

    def kept(title):
        return next(kept for kept in cabinet.in_cabinet() if kept.title == title)

    cabinet.file(kept("Moss"), "Poems", None, NOW)
    cabinet.file(kept("Heron"), "Haiku", "Poems", NOW)
    cabinet.file(kept("Wren"), "Birds", "Notes", NOW)
    cabinet.file(kept("Frost"), "Odds", None, NOW)
    cabinet.take_out(kept("Frost"))
    card = shown_cards(database)["writing"]
    assert card["foldersLabel"] == "Folders"
    assert [item["title"]["text"] for item in card["loose"]["items"]] == ["Rain"]

    def titles(folder):
        return [item["title"]["text"] for item in folder["items"]]

    # Odds, now empty, is not shown; Notes is, for what is inside it. Each by its
    # id, as names translated alike can repeat.
    ids = {folder.name: folder.id for folder in cabinet.folders()}
    notes, poems = card["folders"]
    assert [notes["id"], poems["id"]] == [ids["Notes"], ids["Poems"]]
    assert notes["folders"][0]["id"] == ids["Birds"]
    assert (notes["name"], titles(notes)) == ({"text": "Notes"}, [])
    [birds] = notes["folders"]
    assert (birds["name"], titles(birds), birds["folders"]) == (
        {"text": "Birds"},
        ["Wren"],
        [],
    )
    assert (poems["name"], titles(poems)) == ({"text": "Poems"}, ["Moss"])
    [haiku] = poems["folders"]
    assert (haiku["name"], titles(haiku)) == ({"text": "Haiku"}, ["Heron"])
    # What it took out, by month, behind a link saying how much there is.
    archive = card["archive"]
    assert archive["title"] == "The archive"
    [month] = archive["months"]
    assert titles(month) == ["Frost"]
    assert month["link"] == f"{month['month']} (1 piece)"
    assert card["archiveLink"] == "The archive (1 piece)"


def test_each_card_says_when_there_is_nothing_in_it(database):
    shown = shown_cards(database, None)
    assert shown["mail"]["waiting"] == "Nothing waiting."
    assert shown["mail"]["letters"] == []
    for card, nothing in [
        ("board", "Nothing pinned."),
        ("finds", "Nothing kept yet."),
        ("diary", "Nothing written today yet."),
        ("terminal", "Nothing looked up yet."),
        ("jukebox", "Nothing in the jukebox yet."),
    ]:
        assert (shown[card]["items"], shown[card]["nothing"]) == ([], nothing)
    writing = shown["writing"]
    assert (writing["loose"]["items"], writing["folders"], writing["nothing"]) == (
        [],
        [],
        "Nothing written of its own yet.",
    )
    for months, nothing in [
        (shown["storage"], "No paintings in art storage yet."),
        (shown["crate"], "No tunes in the record crate yet."),
        (writing["archive"], "Nothing in the archive yet."),
    ]:
        assert (months["months"], months["nothing"]) == ([], nothing)
    assert writing["archiveLink"] == "The archive (0 pieces)"


def shelved_cards(database, tmp_path, japanese=False):
    """The cards with real books: Walden being read and Buying Mittens finished,
    a line copied from each."""
    path, conn = database
    books = load_books()
    folder = tmp_path / "books"
    folder.mkdir()
    walden = next(book for book in books if book.title == "Walden")
    mittens = next(book for book in books if book.title == "Buying Mittens")
    stop = chr(0x3002)
    (folder / f"{walden.key}.txt").write_text(
        "\n\n".join(["I went to the woods. " + "word " * 1500] * 4), encoding="utf-8"
    )
    (folder / f"{mittens.key}.txt").write_text(
        chr(0x304D) * 20 + stop, encoding="utf-8"
    )
    shelf = Shelf(conn, books, folder)
    pages = shelf.next_pages(walden)
    shelf.read(pages, NOW - timedelta(hours=2), "Woods.", "I went to the woods.", True)
    pages = shelf.next_pages(mittens)
    line = chr(0x304D) * 5
    shelf.read(pages, NOW - timedelta(hours=1), "Snow.", line, True)
    loaded = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW), books=books)
    context = replace(loaded, books_folder=folder)
    if japanese:
        context = in_japanese(context)
    return cards(context)["books"], walden, mittens, line, context


def test_the_bookshelf_shows_what_it_reads_has_finished_and_copied_out(
    database, tmp_path
):
    card, walden, mittens, line, _ = shelved_cards(database, tmp_path)
    assert card["title"] == "The bookshelf"
    # Each book with its key, as titles can repeat.
    assert card["reading"] == {
        "key": walden.key,
        "title": "Walden",
        "by": "by Henry David Thoreau",
        "howFar": "50% of the way through",
    }
    assert card["finished"] == [
        {
            "key": mittens.key,
            "title": "Buying Mittens",
            "by": "by Niimi Nankichi",
            "times": None,
        }
    ]
    # By book, the last copied from first and open; each line in its own language.
    newest, older = card["notebook"]
    assert [(book["key"], book["title"], book["open"]) for book in (newest, older)] == [
        (mittens.key, "Buying Mittens", True),
        (walden.key, "Walden", False),
    ]
    assert newest["count"] == ENGLISH.say("cards.books.lines", count=1)
    assert newest["lines"] == [
        {
            "said": {"text": line, "lang": "ja"},
            "when": town_moment(ENGLISH, NOW - timedelta(hours=1), ManualClock(NOW)),
        }
    ]
    assert [copied["said"] for copied in older["lines"]] == [
        {"text": "I went to the woods."}
    ]
    assert card["notebookHeading"] == "Juniper's notebook"


def test_the_bookshelf_in_japanese_names_the_books_in_japanese(database, tmp_path):
    card, walden, mittens, _, context = shelved_cards(database, tmp_path, True)
    words = context.words
    assert card["title"] == words.say("cards.books.title")
    assert card["reading"]["title"] == context.book_words[walden.key].title
    assert card["finished"][0]["title"] == context.book_words[mittens.key].title
    # A Japanese book title, and an English line marked so on a Japanese page.
    older = card["notebook"][1]
    assert older["title"] == context.book_words[walden.key].title
    assert older["lines"][0]["said"] == {"text": "I went to the woods.", "lang": "en"}


def test_the_bookshelf_says_when_it_has_nothing_to_show(database):
    card = shown_cards(database)["books"]
    assert (card["reading"], card["finished"], card["notebook"]) == (None, [], [])
    assert (card["nothingReading"], card["nothingFinished"], card["nothingCopied"]) == (
        "Not reading anything just now.",
        "Nothing finished yet.",
        "Nothing copied out yet.",
    )


def test_what_juniper_or_you_wrote_comes_as_text_never_html_in_the_cards(
    database, tmp_path
):
    _, conn = database
    Board(conn).pin(NOW, "question", f"who left {RISKY}?")
    Letters(conn).leave(KEEPER, NOW, f"Here is {RISKY}.")
    diary = Diary(tmp_path / "diary")
    diary.write(NOW - timedelta(hours=1), f"I found {RISKY} by the lamp.")
    Lookups(conn).record(
        NOW,
        Topic("question", "1", f"what is {RISKY}?"),
        "found",
        f"It is {RISKY}.",
        [Source(f"All about {RISKY}", "https://example.org/")],
    )
    Works(conn).piece(
        "a poem", f"On {RISKY}", f"I wrote {RISKY}.", Occasion(NOW, "home")
    )
    thing = shelve(conn, f"a box of {RISKY}", f"its {RISKY} is loose")
    Mending(conn).work(thing, f"Tightened {RISKY}.", NOW)
    shown = shown_cards(database, diary)
    assert "&lt;" not in json.dumps(shown)
    for name in ("board", "mail", "diary"):
        assert any(RISKY in text for text in strings(shown[name]))
    assert sum(RISKY in text for text in strings(shown["terminal"])) == 3
    # Its name, what is wrong with it, and its note.
    assert sum(RISKY in text for text in strings(shown["mending"])) == 3
    # Its title; its text is asked for when it is opened.
    assert sum(RISKY in text for text in strings(shown["writing"])) == 1


# --- The town's own words in Japanese ------------------------------------------------


def test_under_the_town_in_japanese_tells_the_place_and_activity_in_japanese(database):
    _, conn = database
    make_loop(conn, ManualClock(NOW), Choose("tidy the den")).step()
    context = japanese(database)
    words, town_words = context.words, context.town_words
    tidy = next(a for a in TOWN.places["home"].activities if a.label == "tidy the den")
    said = words.say(
        "under.doing_at",
        name=JUNIPER_IN_JAPANESE,
        where=town_words.where("home"),
        doing=town_words.doing(tidy),
    )
    assert panels(context)["under"]["doing"] == said
    assert town_words.doing(tidy) != tidy.doing


def test_a_walk_under_the_town_in_japanese_reads_as_the_walk_there(database):
    _, conn = database
    make_loop(conn, ManualClock(NOW), Choose("go to the garden")).step()
    context = japanese(database)
    going = context.town_words.places["garden"].going
    said = context.words.say("under.doing", name=JUNIPER_IN_JAPANESE, doing=going)
    assert panels(context)["under"]["doing"] == said


def test_a_thought_s_moves_in_japanese(database):
    _, conn = database
    make_loop(conn, ManualClock(NOW), Choose("tidy the den")).step()
    think(conn, 1, "That loose spring again.")
    context = japanese(database)
    move = context.town_words.move("tinker at the workbench")
    chose = context.words.say("thoughts.chose", moves=move)
    assert panels(context)["right"]["thinking"]["thought"]["chose"] == chose
    assert move != "tinker at the workbench"


def test_the_shelf_card_in_japanese_names_what_it_kept_in_japanese(database):
    _, conn = database
    finds = Finds(conn, [Find("a rusty key", "stream", "object", "a rusty key")])
    finds.come_across("stream", NOW, random.Random(1))
    finds.keep_held(NOW)
    context = japanese(database)
    town_words = context.town_words
    kept = context.words.say(
        "found.at",
        name=town_words.find("a rusty key"),
        where=town_words.where("stream"),
    )
    [item] = cards(context)["finds"]["items"]
    assert item["text"] == kept


def test_a_made_up_find_on_the_shelf_is_named_as_the_translations_have_it(database):
    _, conn = database
    finds = Finds(conn, [])
    feather = Find("a blue feather", "stream", "object", "a blue feather in the reeds")
    finds.record(feather, NOW, made_up=True)
    finds.keep_held(NOW)
    hane = "".join(map(chr, (0x9752, 0x3044, 0x7FBD)))
    Translations(conn).keep(
        {"a blue feather": {"en": "a blue feather", "ja": hane}}, NOW
    )
    context = japanese(database)
    kept = context.words.say(
        "found.at", name=hane, where=context.town_words.where("stream")
    )
    [item] = cards(context)["finds"]["items"]
    assert item["text"] == kept
    [item] = shown_cards(database)["finds"]["items"]
    assert item["text"] == "a blue feather, found on the path by the stream"


def test_a_gift_on_the_shelf_says_who_gave_it_or_that_they_did_not_say(database):
    _, conn = database
    mossy = People(conn).add("Mossy", NOW)
    offered = Offerings(conn).offer(
        KEEPER, NOW.date(), [(BELL, False), (SHELL, True), (FROG, True)], NOW
    )
    finds, mending = Finds(conn, ()), Mending(conn)
    for days, offering, by in zip(
        (3, 2, 1), offered, (mossy.id, None, KEEPER), strict=True
    ):
        at = NOW - timedelta(days=days)
        finds.leave_gift(offering, by, at)
        finds.take_waiting()
        if offering.wrong is None:
            finds.keep_held(at)
        else:
            mend(mending, mending.take_held(at, 2), at)
    items = shown_cards(database)["finds"]["items"]
    assert [item["text"] for item in items] == [
        "a wind-up frog, a gift from the Keeper, mended",
        "a spiral shell, a gift from someone who didn't say",
        "a brass bell, a gift from Mossy",
    ]


# --- What was written, translated ----------------------------------------------------


def test_a_letter_written_in_japanese_reads_in_english_on_english_pages(database):
    _, conn = database
    Letters(conn).leave(KEEPER, NOW, "Genki desu ka?")
    Translations(conn).keep(
        {"Genki desu ka?": {"en": "How are you?", "ja": "Genki desu ka?"}}, NOW
    )
    [letter] = shown_cards(database)["mail"]["letters"]
    assert letter["said"] == {"text": "How are you?"}


def test_a_letter_not_yet_translated_is_marked_english_on_japanese_pages(database):
    _, conn = database
    Letters(conn).leave(KEEPER, NOW, "Hello, Juniper!")
    [letter] = cards(japanese(database))["mail"]["letters"]
    assert letter["start"] == {"text": "Hello, Juniper!", "lang": "en"}
    assert letter["said"] == {"text": "Hello, Juniper!", "lang": "en"}


def test_the_feed_box_in_japanese_shows_its_lines_translated(database):
    _, conn = database
    Memory(conn).add_feed(NOW - timedelta(minutes=5), "noticed", "a robin sang")
    make_loop(conn, ManualClock(NOW), Choose("tidy the den")).step()
    Translations(conn).keep({"a robin sang": {"ja": "komadori ga utatta"}}, NOW)
    lines = panels(japanese(database))["right"]["lately"]["lines"]
    assert {"text": "komadori ga utatta"} in [line["what"] for line in lines]
