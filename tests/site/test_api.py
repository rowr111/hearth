"""The app's data (see api): the frame, and Details, Who it is, Its days and
Memories, for the owner and for the public view, in each language, from a database
seeded through the real stores."""

import json
import random
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.loop import Loop
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.remembering.diary import Diary
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.character import UNSUPPORTED_FOR, Character, ProposedLine
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.growth import Growth, ProposedBelief, Snapshot
from hearth.resident.identity import CharacterLine, Identity
from hearth.resident.interests import HOBBY_WITHIN, Interests, ProposedInterest
from hearth.resident.knowhow import KnowHow, ProposedTip
from hearth.resident.practice import Practice
from hearth.resident.settled import ProposedStatement, Settled
from hearth.resident.threads import ProposedThread, Threads
from hearth.resident.views import ProposedView, Views
from hearth.site import api
from hearth.site.api import THOUGHTS_SHOWN
from hearth.site.pages import load_page_context
from hearth.site.when import day_in_sentence, day_label, real_when, town_when
from hearth.state import load_state, world_to_json
from hearth.storage import save_state
from hearth.thinking.budget import Budget, Prices, Rates, Usage
from hearth.thinking.mind import ScriptedMind
from hearth.town.chores import Chores
from hearth.town.clock import (
    ManualClock,
    TownClock,
    day_number,
    day_of,
    reflection_day,
)
from hearth.town.finds import Find, Finds
from hearth.town.moves import Activity
from hearth.town.weather import KEEP_FOR, Weather, weather_to_json
from hearth.town.world import WorldState, load_town
from hearth.translations import Translations

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
NOW = datetime(2026, 11, 27, 15).astimezone()
# A model with prices of its own, for the spending the pages show.
SMALL = "small-model"
PRICES = Prices({SMALL: Rates(input=0.10, output=0.50)})
RESIDENT = Identity(
    "Juniper",
    "raccoon",
    (
        CharacterLine("Juniper mends broken things.", locked=True),
        CharacterLine("Juniper fears boredom."),
    ),
)
DAY = ["I hummed the whole time I fixed the lamp.", "a pale moth circling the lamp"]
# "Japanese", written in Japanese, as the picker shows it.
JAPANESE = "".join(map(chr, (0x65E5, 0x672C, 0x8A9E)))
# Juniper in katakana, as the identity file can name it in Japanese.
JUNIPER_IN_JAPANESE = "".join(map(chr, (0x30B8, 0x30E5, 0x30CB, 0x30D1, 0x30FC)))
OWNERS_MENU = ["/", "/self", "/days", "/memories", "/details", "/note", "/friends"]


@pytest.fixture
def town(tmp_path):
    """A database before anything has happened, and the owner's page context and a
    visitor's for it."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    owner = load_page_context(path, TOWN, RESIDENT, ManualClock(NOW))
    yield conn, owner, replace(owner, visitor=True)
    conn.close()


@pytest.fixture
def world(tmp_path):
    """A database after one turn, by the scripted mind, and the owner's page context
    for it, with the day's allowance."""
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    clock = ManualClock(NOW)
    Loop(conn, TOWN, clock, ScriptedMind(random.Random(1))).step()
    context = load_page_context(path, TOWN, RESIDENT, clock, allowance=3.0)
    yield conn, context
    conn.close()


def think(conn, at, consider, made_by="claude", moves=("tinker at the workbench",)):
    Thoughts(conn).record(
        Thought(at, "workshop", consider, moves, "I like taking things apart.", made_by)
    )


def translate(conn, source, **languages):
    Translations(conn).keep({source: languages}, NOW)


def in_japanese(context):
    """The context in Japanese, with the resident named in Japanese too."""
    resident = replace(context.resident, names={"ja": {"name": JUNIPER_IN_JAPANESE}})
    return replace(context, language="ja", resident=resident)


def held_note(conn):
    """A friend's note, held for the owner."""
    mossy = People(conn).add("Mossy", NOW)
    letters = Letters(conn)
    note = letters.leave(mossy.id, NOW, "Call me on 555-0100!")
    letters.screened(note, False, NOW, "shares a phone number")


def strings(data):
    """Every piece of text in some data, however deep."""
    if isinstance(data, str):
        return [data]
    if isinstance(data, dict):
        data = list(data.values())
    if isinstance(data, list):
        return [text for value in data for text in strings(value)]
    return []


def observation(context):
    """What the resident is told it observes, in English, as one text."""
    [line] = api.details(context)["told"]["observation"]
    return line["text"]


def texts(section):
    """What was written, of each of a section's items."""
    return [item["said"]["text"] for item in section["items"]]


# --- The frame ---------------------------------------------------------------------


def test_the_frame_names_the_resident_and_gives_the_owner_s_menu(town):
    _, owner, _ = town
    frame = api.frame(owner)
    assert frame["lang"] == "en"
    assert frame["title"] == "hearth: Juniper"
    assert frame["name"] == "Juniper"
    assert frame["subtitle"] == "the raccoon, at home in hearth"
    assert [link["path"] for link in frame["menu"]] == OWNERS_MENU
    assert frame["menu"][1] == {"path": "/self", "label": "Who Juniper is"}


def test_the_owner_s_menu_counts_the_notes_held_for_them(town):
    conn, owner, _ = town
    held_note(conn)
    assert {"path": "/friends", "label": "Friends (1 held)"} in api.frame(owner)["menu"]


def test_the_public_frame_has_the_letters_and_none_of_the_owner_s_pages(town):
    conn, _, visitor = town
    held_note(conn)
    menu = api.frame(visitor)["menu"]
    assert [link["path"] for link in menu] == [*OWNERS_MENU[:5], "/letters"]


def test_the_language_picker_s_choices_come_as_text_not_html(town):
    _, owner, _ = town
    assert api.frame(owner)["languages"] == {
        "label": "Language",
        "choices": [
            {"code": "en", "label": "ENG", "name": "English"},
            {"code": "ja", "label": JAPANESE, "name": JAPANESE},
        ],
    }


def test_the_frame_in_japanese_is_worded_in_japanese(town):
    _, owner, _ = town
    japanese = in_japanese(owner)
    frame = api.frame(japanese)
    words = japanese.words
    assert frame["lang"] == "ja"
    assert frame["name"] == JUNIPER_IN_JAPANESE
    assert frame["languages"]["label"] == words.say("picker.label")
    assert frame["menu"][0]["label"] == words.say("menu.town")


@pytest.mark.parametrize(
    ("make", "keys"),
    [
        (api.details, ("details.told", "details.thinking", "details.feed")),
        (
            api.who_it_is,
            (
                "self.on_mind",
                "self.sheet",
                "self.written_for",
                "self.added_by",
                "self.changed",
                "self.decided",
                "self.said",
                "self.thinks",
                "self.into",
                "self.practices",
                "self.spending",
                "self.nothing_open",
                "self.still_you_wrote",
                "self.no_changes",
                "self.nothing_decided",
                "self.nothing_settled",
                "self.no_views",
                "self.nothing_in_particular",
                "self.no_practice",
            ),
        ),
        (
            api.days,
            (
                "days.last_night",
                "days.not_looked_back",
                "days.days_before",
                "days.diary",
                "days.thoughts",
                "days.found",
                "days.closed",
                "days.board",
                "days.nothing_kept",
                "days.nothing_closed",
                "days.nothing_pinned",
            ),
        ),
        (
            api.memories,
            ("memories.kept", "memories.strongest", "memories.nothing_kept"),
        ),
    ],
)
def test_each_page_in_japanese_is_worded_in_japanese(world, make, keys):
    _, context = world
    english, words = context.wording["en"], context.wording["ja"]
    shown = strings(make(in_japanese(context)))
    for key in keys:
        assert words.say(key, name=JUNIPER_IN_JAPANESE) in shown, key
        assert english.say(key, name="Juniper") not in shown, key


def test_the_data_is_sent_as_plain_ascii(world):
    conn, context = world
    think(conn, NOW, "That loose spring again.")
    japanese = in_japanese(context)
    for data in (
        api.frame(japanese),
        api.details(japanese),
        api.who_it_is(japanese),
        api.days(japanese, thoughts=True),
        api.memories(japanese),
    ):
        assert json.dumps(data).isascii()


def test_what_it_wrote_comes_as_text_never_html(world):
    conn, context = world
    risky = "<script>x</script>"
    day = [f"I saw {risky} by the lamp today."]
    Character(conn, RESIDENT).revise(
        [ProposedLine(f"I like {risky}.", "by the lamp today")], [], day, NOW
    )
    Threads(conn).revise(
        [ProposedThread(f"find {risky}", "by the lamp today")], day, NOW
    )
    Nights(conn).record(NOW.date() - timedelta(days=1), NOW, risky, (risky,))
    # The app shows it as text, as it is: never escaped here, never read as HTML.
    assert f"I like {risky}." in strings(api.who_it_is(context))
    assert risky in strings(api.days(context))
    for make in (api.details, api.who_it_is, api.days, api.memories):
        assert "&lt;" not in json.dumps(make(context))


# --- Details -----------------------------------------------------------------------


def test_details_before_anything_happens(town):
    _, owner, _ = town
    details = api.details(owner)
    assert details["updated"] == "Updated " + real_when(owner.words, NOW, True) + "."
    assert details["told"] == {
        "heading": "What Juniper is told",
        "at": None,
        "observation": [{"text": "Juniper is just waking up."}],
        "feelings": "",
    }
    assert details["thinking"] == {
        "heading": "Thinking",
        "thoughts": [],
        "nothing": "Nothing yet.",
        "holding": None,
    }
    assert details["feed"] == {
        "heading": "Feed",
        "lines": [],
        "nothing": "Nothing yet.",
    }


def test_its_latest_thoughts_come_newest_first_each_with_when_and_where(town):
    conn, owner, _ = town
    for minute in range(1, THOUGHTS_SHOWN + 2):
        think(conn, NOW + timedelta(minutes=minute), f"Thought number {minute}.")
    thoughts = api.details(owner)["thinking"]["thoughts"]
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
    newest, *before = api.details(context)["thinking"]["thoughts"]
    assert newest["madeBy"] == "autopilot"
    assert newest["chose"] == "Chose to go to the garden, then water the herbs."
    # The fixture's turn was the scripted mind's.
    assert [thought["madeBy"] for thought in before] == ["scripted"]


def test_its_feed_comes_newest_first_as_text_never_html(town):
    conn, owner, _ = town
    memory = Memory(conn)
    memory.add_feed(NOW, "did", "Tinkered.")
    memory.add_feed(NOW + timedelta(minutes=1), "felt", "<b>Glad</b> & warm.")
    lines = api.details(owner)["feed"]["lines"]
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
    assert api.details(context)["thinking"]["holding"] == (
        "In its paws: a rusty key, found on the path by the stream."
    )


def test_what_it_is_told_is_the_owner_s_alone(world):
    _, owner = world
    told = api.details(owner)["told"]
    assert told["heading"] == "What Juniper is told"
    assert told["feelings"]
    shown = api.details(replace(owner, visitor=True))
    assert shown["told"] is None
    assert observation(owner) not in json.dumps(shown)


def test_what_it_notices_where_it_is_is_in_what_it_is_told(world):
    conn, context = world
    Letters(conn).leave(KEEPER, NOW - timedelta(hours=1), "Hello, Juniper!")
    state, _ = load_state(conn, TOWN)
    assert state.location == "home"
    assert "The mailbox flag is up: there is mail waiting." in observation(context)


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


def test_the_weather_is_only_in_what_it_is_told(world):
    conn, context = world
    rain = Weather(NOW - timedelta(minutes=20), "rain", 6.0, 10.0, 15.0)
    with conn:
        save_state(conn, "weather", weather_to_json(rain), NOW)
    # Not as a line of its own: the Town page has that, with its credit (see
    # test_panels).
    assert rain.describe() in observation(context)
    assert "Open-Meteo" not in json.dumps(api.details(context))
    assert "Open-Meteo" not in json.dumps(api.who_it_is(context))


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
    told = api.details(japanese)["told"]
    # Translated, or as it was written, marked as English.
    assert told["observation"] == [
        {"text": "asa desu."},
        {"text": ""},
        {"text": "You are home.", "lang": "en"},
    ]
    assert told["feelings"] == "manzoku"
    when = {"time": api.town_moment(japanese.words, told_at, owner.clock)}
    assert told["at"] == japanese.words.parts("details.told_at", when=when)
    assert when in told["at"]


def test_what_was_written_is_marked_english_while_it_has_no_translation(town):
    conn, owner, _ = town
    think(conn, NOW, "That loose spring again.")
    translate(conn, "That loose spring again.", ja="mata bane")
    [thought] = api.details(in_japanese(owner))["thinking"]["thoughts"]
    assert thought["considered"] == {"text": "mata bane"}
    assert thought["because"] == {"text": "I like taking things apart.", "lang": "en"}
    # In English, nothing is marked.
    [thought] = api.details(owner)["thinking"]["thoughts"]
    assert thought["because"] == {"text": "I like taking things apart."}


def test_a_craft_s_own_move_in_a_thought_is_translated_too(world):
    conn, context = world
    think(conn, NOW + timedelta(minutes=1), "Wood.", moves=("practice whittling",))
    translate(conn, "practice whittling", ja="kezuri o renshuu suru")
    japanese = in_japanese(context)
    newest = api.details(japanese)["thinking"]["thoughts"][0]
    chose = japanese.words.say("thoughts.chose", moves="kezuri o renshuu suru")
    assert newest["chose"] == chose


# --- Who it is ---------------------------------------------------------------------


def test_the_character_sheet_shows_yours_beside_its_own(world):
    conn, context = world
    Character(conn, RESIDENT).revise(
        [ProposedLine("I hum when I am busy.", "hummed the whole time")], [], DAY, NOW
    )
    sheet = api.who_it_is(context)["sheet"]
    assert sheet["count"] == "2 written, 1 added by Juniper"
    assert sheet["written"]["items"] == [
        {"said": {"text": "Juniper mends broken things."}, "locked": "locked"},
        {"said": {"text": "Juniper fears boredom."}, "locked": None},
    ]
    since = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    assert sheet["own"]["items"] == [
        {
            "said": {"text": "I hum when I am busy."},
            "evidence": f'"hummed the whole time": borne out on 1 night, since {since}',
        }
    ]


def test_how_it_changed_lists_lines_and_beliefs_newest_first(world):
    conn, context = world
    character = Character(conn, RESIDENT)
    character.revise(
        [
            ProposedLine("I hum when I am busy.", "hummed the whole time"),
            ProposedLine("Moths fascinate me.", "a pale moth circling"),
        ],
        [],
        DAY,
        NOW - timedelta(days=40),
    )
    hum, moths = character.own_lines()
    character.revise([], [hum.id], DAY, NOW - timedelta(days=38))  # let go of
    assert character.drop_unsupported(NOW) == [moths]  # nothing bore it out
    growth = Growth(conn)
    nap = next(a for a in TOWN.places["home"].activities if a.label == "take a nap")
    for _ in range(3):
        growth.record(NOW, nap, Snapshot(nap.label, NOW, 0.4, {}), 0.6, {}, 0.4)
    growth.replace_beliefs(
        [ProposedBelief("Naps restore me.", nap.label, "lifts")], NOW
    )

    shown = api.who_it_is(context)
    changes = shown["changes"]["items"]
    kinds = [(change["kind"], change["said"]["text"]) for change in changes]
    assert kinds.index(("came to believe", "Naps restore me.")) < kinds.index(
        ("let go", "I hum when I am busy.")
    )
    [faded] = [change for change in changes if change["kind"] == "faded"]
    assert faded["said"] == {"text": "Moths fascinate me."}
    assert faded["detail"] == (f"nothing bore it out for {UNSUPPORTED_FOR.days} nights")
    assert shown["decided"]["items"] == [
        {"said": {"text": "Naps restore me."}, "status": "borne out 3 times"}
    ]
    assert shown["sheet"]["own"]["items"] == []
    assert shown["sheet"]["own"]["nothing"] == (
        "Nothing yet: Juniper is still who you wrote."
    )


def test_on_its_mind_shows_open_threads_and_tomorrow_s_notes(world):
    conn, context = world
    Threads(conn).revise(
        [
            ProposedThread(
                "tell the Keeper about the lamp",
                "fixed the lamp",
                kind="promise",
                person="keeper",
            )
        ],
        ["I fixed the lamp today."],
        NOW - timedelta(days=1),
    )
    Nights(conn).record(
        NOW.date() - timedelta(days=1), NOW, "A good day.", ("Oil the hinge.",)
    )
    shown = api.who_it_is(context)
    since = day_in_sentence(context.words, day_of(date(2026, 11, 26)))
    assert shown["mind"]["items"] == [
        {
            "text": "tell the Keeper about the lamp (a promise to the Keeper)",
            "since": f"since {since}",
        }
    ]
    assert shown["mind"]["notes"] == {
        "heading": "Notes for tomorrow",
        "items": [{"text": "Oil the hinge."}],
    }
    assert {"number": 1, "label": "thing on its mind"} in shown["tiles"]
    assert {"number": 2, "label": "lines you wrote"} in shown["tiles"]


def test_a_promise_to_a_friend_names_them_by_their_username(world):
    conn, context = world
    mossy = People(conn).add("Mossy", NOW - timedelta(days=2))
    Threads(conn).revise(
        [
            ProposedThread(
                "draw Mossy the stream", "said I would", kind="promise", person=mossy.id
            )
        ],
        ["I said I would."],
        NOW - timedelta(days=1),
    )
    [thread] = api.who_it_is(context)["mind"]["items"]
    assert thread["text"] == "draw Mossy the stream (a promise to Mossy)"


def test_interests_show_their_stage_and_the_nights_that_fed_them(world):
    conn, context = world
    interests = Interests(conn)
    day = reflection_day(NOW)
    for offset in (3, 1):
        night = day - timedelta(days=offset)
        interests.revise(
            [
                ProposedInterest(
                    "moths", "a pale moth circling", None if offset == 3 else 1
                )
            ],
            [],
            DAY,
            night,
            datetime.combine(night, datetime.min.time()).astimezone(),
        )
    interests.seed(["the moon"], NOW - timedelta(days=40))
    gone = interests.fade(day, NOW)
    assert [i.name for i in gone.dropped] == ["the moon"]
    interests.revise([ProposedInterest("lamps", "fixed the lamp")], [], DAY, day, NOW)
    into = api.who_it_is(context)["into"]
    stages = {item["said"]["text"]: item["stage"] for item in into["items"]}
    assert stages == {"moths": "curious", "lamps": "a spark"}
    moths = next(item for item in into["items"] if item["said"]["text"] == "moths")
    assert moths["label"] == "fed on 2 of the last 14 nights"
    assert len(moths["nights"]) == HOBBY_WITHIN.days
    assert moths["nights"][-1]["day"] == day_label(context.words, day_of(day))
    fed = [night["fed"] for item in into["items"] for night in item["nights"]]
    assert fed.count(True) == 3
    until = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    assert into["former"] == f"Used to be into: the moon (until {until})"
    interests.hold_to(1, day)
    into = api.who_it_is(context)["into"]
    stages = {item["said"]["text"]: item["stage"] for item in into["items"]}
    assert stages["lamps"] == "fading, too tired to keep it up"


def test_practice_and_today_s_spending(world):
    conn, context = world
    practice = Practice(conn)
    for hours in (2, 1):
        practice.go("tinkering", NOW - timedelta(hours=hours))
    Budget(conn, ManualClock(NOW), 3.0, PRICES).record(
        SMALL, Usage(input_tokens=1_000_000, output_tokens=0)
    )
    shown = api.who_it_is(context)
    [tinkering] = shown["practice"]["items"]
    assert tinkering["said"] == {"text": "tinkering"}
    assert tinkering["status"] == "2 goes, new to it"
    assert shown["spending"] == {
        "heading": "Today's spending (real time)",
        "spent": "$0.10 of $3.00 so far today, over 1 call.",
        "translating": "Translating the pages: $0.00 of at most $0.30 today.",
    }


def test_what_translating_the_pages_has_cost_today(world):
    conn, context = world
    Budget(conn, ManualClock(NOW), 3.0, PRICES).record(
        SMALL, Usage(input_tokens=0, output_tokens=100_000), True
    )
    spending = api.who_it_is(context)["spending"]
    assert spending["translating"] == (
        "Translating the pages: $0.05 of at most $0.30 today."
    )
    assert spending["spent"] == "$0.05 of $3.00 so far today, over 1 call."
    japanese = in_japanese(context)
    said = japanese.words.say("self.translating", spent="$0.05", ceiling="$0.30")
    assert api.who_it_is(japanese)["spending"]["translating"] == said


def test_the_counts_and_spending_in_japanese(world):
    _, context = world
    japanese = in_japanese(context)
    words = japanese.words
    shown = api.who_it_is(japanese)
    assert shown["tiles"][0] == {
        "number": 2,
        "label": words.say("self.tiles.written", count=2),
    }
    assert shown["sheet"]["count"] == words.say(
        "self.sheet_count", written=2, added=0, name=JUNIPER_IN_JAPANESE
    )
    spent = words.say("self.spent_of", spent="$0.00", allowance="$3.00")
    assert shown["spending"]["spent"] == words.say("self.spent", count=0, spent=spent)
    assert shown["sheet"]["written"]["items"][0]["locked"] == words.say("self.locked")


def test_its_own_crafts_with_its_latest_note_and_an_ask_waiting(world):
    conn, context = world
    crafts = Crafts(conn, TOWN)
    day = [*DAY, "I found a smooth piece of driftwood."]
    for name in ("whittling", "weaving"):
        craft = crafts.ask(
            ProposedCraft(name, "workshop", "why", "a smooth piece of"), day, NOW
        )
        if name == "whittling":
            crafts.answer(craft.id, True, NOW)
    Practice(conn).go("whittling", NOW - timedelta(hours=1))
    crafts.add_note(NOW, "whittling", "The knife <slipped> & I nicked the bark.")
    crafts.add_note(NOW, "tinkering", "The spring held.")
    practice = api.who_it_is(context)["practice"]
    since = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    [whittling] = [c for c in practice["items"] if c["said"]["text"] == "whittling"]
    assert whittling["status"] == f"1 go, new to it, its own since {since}"
    assert whittling["note"] == {"text": "The knife <slipped> & I nicked the bark."}
    assert whittling["tips"] == []
    # The ask, in parts: the craft as it was written, and a link to answer it.
    assert practice["asking"] == [
        "Asking you if it can learn ",
        {"said": {"text": "weaving"}},
        ": ",
        {"link": {"href": "/note", "text": "answer on the note page"}},
        ".",
    ]


def test_a_craft_of_its_own_not_yet_tried_is_shown_too(world):
    conn, context = world
    crafts = Crafts(conn, TOWN)
    craft = crafts.ask(
        ProposedCraft("whittling", "workshop", "why", "a pale moth circling"), DAY, NOW
    )
    crafts.answer(craft.id, True, NOW)
    practice = api.who_it_is(context)["practice"]
    [whittling] = practice["items"]
    assert whittling["status"].startswith("not tried yet, its own since")
    assert practice["asking"] is None


def test_crafts_show_their_level_rust_and_when_one_was_set_aside(world):
    conn, context = world
    practice = Practice(conn)
    for go in range(12):
        practice.go("tinkering", NOW - timedelta(days=20, hours=go))
    crafts = Crafts(conn, TOWN)
    craft = crafts.ask(
        ProposedCraft("whittling", "workshop", "why", "a pale moth circling"),
        DAY,
        NOW - timedelta(days=30),
    )
    crafts.answer(craft.id, True, NOW - timedelta(days=30))
    crafts.set_aside_idle(NOW - timedelta(days=2), lambda name: None)
    statuses = {
        item["said"]["text"]: item["status"]
        for item in api.who_it_is(context)["practice"]["items"]
    }
    aside = day_in_sentence(context.words, day_number(NOW - timedelta(days=2)))
    assert statuses == {
        "tinkering": "12 goes, getting the hang of it, but rusty",
        "whittling": f"not tried yet, set aside since {aside}",
    }


def test_each_craft_shows_what_it_has_worked_out(world):
    conn, context = world
    Practice(conn).go("tinkering", NOW - timedelta(hours=2))
    know_how = KnowHow(conn)
    know_how.revise(
        [
            ProposedTip("tinkering", "Oil a <spring> first.", "a pale moth circling"),
            ProposedTip("tinkering", "Work by the lamp.", "I hummed the whole time"),
        ],
        DAY,
        NOW,
    )
    know_how.go_hazy("tinkering", count=1)
    [tinkering] = api.who_it_is(context)["practice"]["items"]
    assert tinkering["tips"] == [
        {"said": {"text": "Oil a <spring> first."}, "hazy": "(hazy)"},
        {"said": {"text": "Work by the lamp."}, "hazy": None},
    ]


def test_what_it_has_said_about_itself_is_shown_with_what_it_is_about(world):
    conn, context = world
    settled = api.who_it_is(context)["settled"]
    assert settled["items"] == []
    assert settled["nothing"] == "Nothing settled yet."
    Settled(conn).revise(
        [
            ProposedStatement(
                "moths <at night>", "I like moths.", "a pale moth circling"
            )
        ],
        DAY,
        NOW,
    )
    since = day_in_sentence(context.words, day_number(NOW))
    assert api.who_it_is(context)["settled"]["items"] == [
        {
            "said": {"text": "I like moths."},
            "status": f"moths <at night>, since {since}",
        }
    ]


def test_what_it_thinks_and_used_to_think_are_shown(world):
    conn, context = world
    thinks = api.who_it_is(context)["thinks"]
    assert (thinks["items"], thinks["nothing"], thinks["usedTo"]) == (
        [],
        "No views yet.",
        None,
    )
    views = Views(conn)
    said = {"place:garden": ["I hummed the whole time I fixed the lamp."]}
    names = {"place:garden": "the <garden>"}
    first = ProposedView("place:garden", "The garden hums.", "I hummed the whole time")
    views.revise([first], said, names, reflection_day(NOW), NOW)
    second = ProposedView(
        "place:garden", "The garden is quiet.", "I hummed the whole time", "it rained"
    )
    views.revise([second], said, names, reflection_day(NOW), NOW)
    thinks = api.who_it_is(context)["thinks"]
    day = day_in_sentence(context.words, day_number(NOW))
    assert thinks["items"] == [
        {
            "said": {"text": "The garden is quiet."},
            "status": f"the <garden>, firmness 0.15, since {day}",
        }
    ]
    assert thinks["usedTo"] == {
        "heading": "What it used to think",
        "items": [
            {
                "said": {"text": "The garden hums."},
                "status": f"the <garden>, changed on {day}: it rained",
            }
        ],
    }


def test_who_it_is_names_the_keeper_and_keeps_what_the_day_costs_to_the_owner(world):
    _, owner = world
    visitor = replace(owner, visitor=True)
    shown = api.who_it_is(visitor)
    assert shown["tiles"][0]["label"] == "lines the Keeper wrote"
    assert shown["sheet"]["own"]["nothing"] == (
        "Nothing yet: Juniper is still who the Keeper wrote."
    )
    assert shown["spending"] is None
    assert "so far today" not in json.dumps(shown)
    shown = api.who_it_is(owner)
    assert shown["tiles"][0]["label"] == "lines you wrote"
    assert shown["spending"] is not None


def test_the_ask_to_learn_a_craft_asks_the_keeper_with_no_way_to_answer(world):
    conn, owner = world
    asked = Crafts(conn, TOWN).ask(
        ProposedCraft(
            "whittling", "workshop", "I want to shape sticks.", "a smooth piece of"
        ),
        ["I found a smooth piece of driftwood."],
        NOW,
    )
    assert asked is not None
    visitor = replace(owner, visitor=True)
    assert api.who_it_is(visitor)["practice"]["asking"] == [
        "Asking the Keeper if it can learn ",
        {"said": {"text": "whittling"}},
        ".",
    ]
    assert "/note" not in json.dumps(api.who_it_is(visitor))
    assert {"link": {"href": "/note", "text": "answer on the note page"}} in (
        api.who_it_is(owner)["practice"]["asking"]
    )


# --- Its days ----------------------------------------------------------------------


def test_the_days_page_shows_nights_finds_and_closed_threads(world):
    conn, context = world
    nights = Nights(conn)
    nights.record(NOW.date() - timedelta(days=2), NOW, "Rain all day.", ())
    nights.record(NOW.date() - timedelta(days=1), NOW, "I fixed the lamp.", ())
    finds = Finds(conn, [Find("a blue feather", "garden", "object", "a feather")])
    finds.come_across("garden", NOW - timedelta(days=1), random.Random(1))
    finds.keep_held(NOW - timedelta(days=1))
    threads = Threads(conn)
    threads.revise(
        [ProposedThread("mend the lamp", "fixed the lamp today")],
        ["I fixed the lamp today."],
        NOW - timedelta(days=2),
    )
    [lamp] = threads.open_threads()
    threads.revise(
        [ProposedThread(lamp.text, "fixed the lamp today", "done", lamp.id)],
        ["I fixed the lamp today."],
        NOW - timedelta(days=1),
    )
    shown = api.days(context)
    assert shown["lastNight"]["said"] == {"text": "I fixed the lamp."}
    yesterday = day_of(NOW.date() - timedelta(days=1))
    assert shown["lastNight"]["day"] == day_label(context.words, yesterday)
    assert texts(shown["week"]) == ["Rain all day."]
    [found] = shown["finds"]["items"]
    assert found["text"] == "a blue feather, in the garden"
    [closed] = shown["closed"]["items"]
    assert (closed["outcome"], closed["said"]) == ("done", {"text": "mend the lamp"})


def test_before_it_has_looked_back_it_says_so(town):
    _, owner, _ = town
    last_night = api.days(owner)["lastNight"]
    assert (last_night["day"], last_night["said"]) == (None, None)
    assert last_night["nothing"] == "Juniper has not looked back on a day yet."


def test_today_s_thoughts_are_sent_only_when_asked_for(world):
    conn, context = world
    # The fixture's turn left one thought today.
    thoughts = api.days(context)["thoughts"]
    assert (thoughts["count"], thoughts["items"]) == (1, None)
    assert thoughts["show"] == "Show today's thought"
    think(conn, NOW - timedelta(days=1), "A thought from yesterday.")
    think(conn, NOW + timedelta(minutes=1), "A thought from today.")
    closed = api.days(context)["thoughts"]
    assert (closed["count"], closed["items"]) == (2, None)
    assert closed["show"] == "Show all 2 of today's thoughts"
    opened = api.days(context, thoughts=True)["thoughts"]
    assert opened["hide"] == "Hide today's thoughts"
    # Newest first: before the fixture's, which the scripted mind made earlier.
    shown = [thought["considered"]["text"] for thought in opened["items"]]
    assert shown[0] == "A thought from today."
    assert [thought["madeBy"] for thought in opened["items"]] == [None, "scripted"]
    assert "A thought from yesterday." not in shown


def test_today_s_diary_shows_the_town_time_and_when_it_was_really_written(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    real = ManualClock(datetime(2026, 11, 28, 3, tzinfo=UTC))
    town = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=1))
    diary = Diary(tmp_path / "diary", real_time=town.real_of)
    diary.write(town.now(), "Day one, and the lamp is lit.")
    Loop(conn, TOWN, town, ScriptedMind(random.Random(1))).step()
    conn.close()
    context = load_page_context(path, TOWN, RESIDENT, town, diary=diary)
    words = context.words
    shown = api.days(context)
    [entry] = shown["diary"]["items"]
    # Town time in full, its real moment in the tooltip; then when it was really
    # written, in full.
    assert entry["at"] == api.town_moment(words, town.now(), town)
    assert real_when(words, real.now()) in entry["at"]["title"]
    assert entry["written"] == f"(written {real_when(words, real.now())})"
    assert entry["said"] == {"text": "Day one, and the lamp is lit."}
    assert shown["updated"] == f"Updated {real_when(words, real.now(), True)}."


def test_the_noticeboard_says_what_was_answered(world):
    conn, context = world
    board = Board(conn)
    board.pin(NOW, "wish", "a new spring")
    answered = board.pin(NOW, "question", "Who rings the bell?")
    board.answered(answered.id, NOW)
    pins = api.days(context)["board"]["items"]
    assert [(pin["kind"], pin["said"]["text"]) for pin in pins] == [
        ("wish", "a new spring"),
        ("question", "Who rings the bell?"),
    ]
    assert pins[0]["kindShown"] == context.words.say("cards.board.kinds.wish")
    words = context.words
    assert [pin["answered"] for pin in pins] == [
        None,
        words.say("cards.board.answered"),
    ]


def test_the_self_and_days_pages_in_japanese_show_translations(world):
    conn, context = world
    Board(conn).pin(NOW, "wish", "a new spring")
    translate(conn, "a new spring", ja="atarashii bane")
    translate(conn, "Juniper mends broken things.", ja="Juniper wa naosu.")
    japanese = in_japanese(context)
    [pin] = api.days(japanese)["board"]["items"]
    assert pin["said"] == {"text": "atarashii bane"}
    lines = api.who_it_is(japanese)["sheet"]["written"]["items"]
    assert [line["said"] for line in lines] == [
        {"text": "Juniper wa naosu."},
        {"text": "Juniper fears boredom.", "lang": "en"},
    ]


# --- Memories ----------------------------------------------------------------------


def memory_texts(section):
    """What each memory in a section was, as written."""
    return [
        part["said"]["text"]
        for item in section["items"]
        for part in item["parts"]
        if isinstance(part, dict) and "said" in part
    ]


def test_kept_memories_and_strongest_lately_are_apart_and_looking_changes_nothing(
    world,
):
    conn, context = world
    memory = Memory(conn)
    memory.remember(NOW - timedelta(days=60), "garden", "the first snow", 0.6)
    memory.remember(NOW - timedelta(hours=3), "home", "watched the rain", 0.6)
    first_snow = conn.execute(
        "SELECT id FROM memories WHERE text = 'the first snow'"
    ).fetchone()["id"]
    memory.keep(first_snow, NOW - timedelta(days=59))
    before = [tuple(row) for row in conn.execute("SELECT * FROM memories")]
    shown = api.memories(context)
    assert shown["kept"]["heading"] == "Kept for good"
    assert memory_texts(shown["kept"]) == ["the first snow"]
    assert "watched the rain" in memory_texts(shown["strongest"])
    assert "the first snow" not in memory_texts(shown["strongest"])
    assert [tuple(row) for row in conn.execute("SELECT * FROM memories")] == before


def test_a_memory_comes_with_when_how_often_and_a_strong_feeling(world):
    conn, context = world
    moody = Memory(conn, mood=lambda: 0.8)
    for hours in (4, 3, 2):
        moody.remember(NOW - timedelta(hours=hours), "stream", "skipped stones", 0.5)
    Memory(conn).remember(NOW - timedelta(hours=1), "home", "tidied the den", 0.5)
    items = {
        text: item
        for item in api.memories(context)["strongest"]["items"]
        for text in memory_texts({"items": [item]})
    }
    stones = items["skipped stones"]
    assert stones["notes"] == "3 times, cheerful"
    when = {
        "time": api.town_moment(context.words, NOW - timedelta(hours=2), context.clock)
    }
    assert stones["parts"] == [when, ": ", {"said": {"text": "skipped stones"}}]
    assert items["tidied the den"]["notes"] is None


def test_a_faded_memory_shows_how_it_is_half_remembered(world):
    conn, context = world
    memory = Memory(conn)
    long_ago = NOW - timedelta(days=200)
    memory.remember(long_ago, "stream", "skipped a stone", 0.6)  # the stream's first
    memory.remember(long_ago, "stream", "saw a heron <standing> in the reeds", 0.6)
    for (memory_id,) in conn.execute(
        "SELECT id FROM memories WHERE place = 'stream'"
    ).fetchall():
        memory.keep(memory_id, long_ago)
    [heron] = memory.faded(NOW)
    memory.half_remember(heron.id, "a heron, once, by the water")
    kept = api.memories(context)["kept"]
    [shown] = [
        item
        for item in kept["items"]
        if "saw a heron <standing> in the reeds" in memory_texts({"items": [item]})
    ]
    assert shown["gist"] == "(half remembered as: a heron, once, by the water)"


def test_a_memory_s_strength_is_a_word_for_everyone_and_a_number_for_the_owner(town):
    conn, owner, visitor = town
    memory = Memory(conn)
    for text, strength in (("a heron", 0.9), ("the moss", 0.5), ("a breeze", 0.25)):
        memory.remember(NOW - timedelta(minutes=5), "home", text, strength)
    items = api.memories(visitor)["strongest"]["items"]
    assert [item["hint"] for item in items] == ["vivid", "clear", "faint"]
    assert [item["strength"] for item in items] == [None, None, None]
    items = api.memories(owner)["strongest"]["items"]
    assert (items[0]["strength"], items[0]["hint"]) == ("0.90", "vivid")
