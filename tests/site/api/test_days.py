"""The Its days page's data (see api.days): last night's look back and the days
before, today's diary and thoughts, what it found and kept, the threads it closed,
and the noticeboard."""

import random
from datetime import UTC, datetime, timedelta

from api_town import NOW, RESIDENT, TOWN, in_japanese, think, translate

from hearth import storage
from hearth.loop import Loop
from hearth.mail.board import Board
from hearth.making.works import Works
from hearth.remembering.diary import Diary
from hearth.remembering.nights import Nights
from hearth.resident.threads import ProposedThread, Threads
from hearth.site.api.days import days
from hearth.site.api.shared import town_moment
from hearth.site.context import load_page_context
from hearth.site.when import day_label, real_when
from hearth.thinking.mind import ScriptedMind
from hearth.town.clock import ManualClock, TownClock, day_of
from hearth.town.finds import Find, Finds


def texts(section):
    """What was written, of each of a section's items."""
    return [item["said"]["text"] for item in section["items"]]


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
    shown = days(context)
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
    last_night = days(owner)["lastNight"]
    assert (last_night["day"], last_night["said"]) == (None, None)
    assert last_night["nothing"] == "Juniper has not looked back on a day yet."


def test_today_s_thoughts_are_sent_only_when_asked_for(world):
    conn, context = world
    # The fixture's turn left one thought today.
    thoughts = days(context)["thoughts"]
    assert (thoughts["count"], thoughts["items"]) == (1, None)
    assert thoughts["show"] == "Show today's thought"
    think(conn, NOW - timedelta(days=1), "A thought from yesterday.")
    think(conn, NOW + timedelta(minutes=1), "A thought from today.")
    closed = days(context)["thoughts"]
    assert (closed["count"], closed["items"]) == (2, None)
    assert closed["show"] == "Show all 2 of today's thoughts"
    opened = days(context, thoughts=True)["thoughts"]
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
    shown = days(context)
    [entry] = shown["diary"]["items"]
    # Town time in full, its real moment in the tooltip; then when it was really
    # written, in full.
    assert entry["at"] == town_moment(words, town.now(), town)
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
    pins = days(context)["board"]["items"]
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


def test_the_noticeboard_in_japanese_shows_translations(world):
    conn, context = world
    Board(conn).pin(NOW, "wish", "a new spring")
    translate(conn, "a new spring", ja="atarashii bane")
    [pin] = days(in_japanese(context))["board"]["items"]
    assert pin["said"] == {"text": "atarashii bane"}


# --- What it wrote today --------------------------------------------------------------


def test_what_it_wrote_today_shows_by_title_with_each_whole_to_open(town):
    conn, owner, _ = town
    works = Works(conn)
    works.piece("a poem", "Yesterday", "Old words.", NOW - timedelta(days=1), "home")
    works.start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "It began.",
        NOW - timedelta(days=1),
        "home",
    )
    works.piece("a poem", "Moss", "Moss on the stones\nkeeps the rain.", NOW, "home")
    works.next_part(1, "The Bridge", "Then a bridge.", "A lamp, a bridge.", NOW, "home")
    shown = days(owner)["works"]
    assert shown["heading"] == "Written today"
    assert (shown["close"], shown["before"], shown["after"]) == (
        "Close",
        "The part before",
        "The part after",
    )
    # Today's alone, newest first.
    bridge, moss = shown["items"]
    at = town_moment(owner.words, NOW, owner.clock)
    # By its title, its form and when under it.
    assert moss["title"] == {"text": "Moss"}
    assert moss["status"] == [{"said": {"text": "a poem"}}, ", ", {"time": at}]
    assert moss["at"] == at
    assert moss["parts"] == [
        {
            "title": {"text": "Moss"},
            "part": None,
            "said": {"text": "Moss on the stones\nkeeps the rain."},
        }
    ]
    assert moss["shown"] == 0
    # A part of a serial comes with every part of it, to go back and forth through,
    # by its own title, saying which part it is.
    assert bridge["title"] == {"text": "The Bridge"}
    assert bridge["status"] == [
        {"said": {"text": "a little fiction"}},
        ", Part 2 of The Lantern Keeper, ",
        {"time": at},
    ]
    assert [part["title"]["text"] for part in bridge["parts"]] == [
        "The Lamp",
        "The Bridge",
    ]
    assert bridge["parts"][1]["part"] == "Part 2 of The Lantern Keeper"
    assert bridge["shown"] == 1


def test_what_it_painted_today_shows_by_title_with_its_picture_to_open(town):
    conn, owner, _ = town
    works = Works(conn)
    sun = "circle 1 1 1 fill #000000"
    works.painting(
        "a sketch", "Old", "the moon", sun, NOW - timedelta(days=1), "workshop"
    )
    works.painting("a sketch", "Noon", "the sun", sun, NOW, "workshop")
    later = works.painting("a study", "Dusk", "the hill", sun, NOW, "workshop")
    works.piece("a poem", "Moss", "Moss on the stones.", NOW, "home")
    shown = days(owner)["paintings"]
    assert (shown["heading"], shown["close"]) == ("Painted today", "Close")
    # Today's paintings alone, newest first, never its writing.
    dusk, noon = shown["items"]
    at = town_moment(owner.words, NOW, owner.clock)
    assert dusk == {
        "title": {"text": "Dusk"},
        "at": at,
        "status": [{"said": {"text": "a study"}}, ", ", {"time": at}],
        "picture": f"/paintings/{later.id}.webp",
    }
    assert noon["title"] == {"text": "Noon"}
    # Its paintings are never among what it wrote.
    assert [item["title"]["text"] for item in days(owner)["works"]["items"]] == ["Moss"]


def test_with_nothing_painted_today_it_says_so(town):
    _, owner, _ = town
    shown = days(owner)["paintings"]
    assert shown["items"] == []
    assert shown["nothing"] == "Nothing painted today yet."


def test_with_nothing_written_today_it_says_so(town):
    _, owner, _ = town
    shown = days(owner)["works"]
    assert shown["items"] == []
    assert shown["nothing"] == "Nothing of its own written today yet."


def test_what_it_wrote_shows_translated_in_japanese(town):
    conn, owner, _ = town
    Works(conn).piece("a poem", "Moss", "Moss on the stones.", NOW, "home")
    translate(conn, "Moss", ja="koke")
    translate(conn, "Moss on the stones.", ja="ishi no ue no koke.")
    [moss] = days(in_japanese(owner))["works"]["items"]
    assert moss["title"] == {"text": "koke"}
    assert moss["parts"][0]["said"] == {"text": "ishi no ue no koke."}
    # Not yet translated: as written, marked English, in a line worded in Japanese,
    # with its own comma.
    form, comma, _ = moss["status"]
    assert form == {"said": {"text": "a poem", "lang": "en"}}
    assert comma == chr(0x3001)
