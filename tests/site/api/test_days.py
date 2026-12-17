"""The Its days page's data, section by section, in each language."""

import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from api_town import NOW, RESIDENT, TOWN, in_japanese, think, translate
from gifting import BELL, SHELL
from loop_town import make_loop

from hearth import storage
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.making.works import Occasion, Works
from hearth.remembering.diary import Diary
from hearth.remembering.nights import Nights
from hearth.resident.threads import ProposedThread, Threads
from hearth.site.api.days import days
from hearth.site.api.shared.page import town_moment
from hearth.site.context import load_page_context
from hearth.site.when import day_label, real_when
from hearth.town.clock import ManualClock, TownClock, day_of
from hearth.town.finds import Find, Finds
from hearth.town.gifts import Offerings
from hearth.town.mending import Mending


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


def test_what_it_mended_is_found_and_kept_from_the_day_it_was_mended(world):
    conn, context = world
    finds = Finds(conn, [Find("a blue feather", "garden", "object", "a feather")])
    finds.come_across("garden", NOW - timedelta(days=2), random.Random(1))
    finds.keep_held(NOW - timedelta(days=2))
    # On the shelf of half-mended things since before its first day.
    mending = Mending(conn)
    _, umbrella = mending.shelf()
    while umbrella.mended_at is None:
        umbrella = mending.work(umbrella, "A go.", NOW - timedelta(days=1)).thing
    mended, feather = days(context)["finds"]["items"]
    yesterday = day_of(NOW.date() - timedelta(days=1))
    assert mended == {
        "day": day_label(context.words, yesterday),
        "text": "an umbrella, in the workshop, mended",
    }
    assert feather["text"] == "a blue feather, in the garden"


def test_a_gift_it_kept_says_who_gave_it(world):
    conn, context = world
    mossy = People(conn).add("Mossy", NOW)
    offered = Offerings(conn).offer(
        KEEPER, NOW.date(), [(BELL, False), (SHELL, True)], NOW
    )
    finds = Finds(conn, ())
    for hours, offering, by in zip((2, 1), offered, (mossy.id, None), strict=True):
        finds.leave_gift(offering, by, NOW - timedelta(hours=hours))
        finds.take_waiting()
        finds.keep_held(NOW - timedelta(hours=hours))
    shell, bell = days(context)["finds"]["items"]
    assert bell["text"] == "a brass bell, from Mossy"
    assert shell["text"] == "a spiral shell, from someone who didn't say"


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
    make_loop(conn, town).step()
    conn.close()
    context = replace(load_page_context(path, TOWN, RESIDENT, town), diary=diary)
    words = context.words
    shown = days(context)
    [entry] = shown["diary"]["items"]
    # Town time in full, real time in the tooltip, then when it was really written.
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
    # Answered as soon as a note about it is sent, before Juniper reads it.
    Letters(conn).leave(KEEPER, NOW, "The wind does.", answered.id)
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


def test_what_it_wrote_today_shows_by_title_its_text_asked_for_when_opened(town):
    conn, owner, _ = town
    works = Works(conn)
    works.piece(
        "a poem", "Yesterday", "Old words.", Occasion(NOW - timedelta(days=1), "home")
    )
    works.start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "It began.",
        Occasion(NOW - timedelta(days=1), "home"),
    )
    poem = works.piece("a poem", "Moss", "Moss on the stones.", Occasion(NOW, "home"))
    part = works.next_part(
        1, "The Bridge", "Then.", "A lamp, a bridge.", Occasion(NOW, "home")
    )
    shown = days(owner)["works"]
    assert shown["heading"] == "Written today"
    assert (shown["opening"], shown["close"], shown["before"], shown["after"]) == (
        "Opening...",
        "Close",
        "The part before",
        "The part after",
    )
    # Today's alone, newest first, each by its number, its text not in the list.
    bridge, moss = shown["items"]
    assert (bridge["number"], moss["number"]) == (part.id, poem.id)
    assert "parts" not in moss
    at = town_moment(owner.words, NOW, owner.clock)
    # By its title, its form and when under it.
    assert moss["title"] == {"text": "Moss"}
    assert moss["status"] == [{"said": {"text": "a poem"}}, ", ", {"time": at}]
    assert moss["at"] == at
    # A part of a serial by its own title, saying which part it is.
    assert bridge["title"] == {"text": "The Bridge"}
    assert bridge["status"] == [
        {"said": {"text": "a little fiction"}},
        ", Part 2 of The Lantern Keeper, ",
        {"time": at},
    ]


def test_what_it_painted_today_shows_by_title_with_its_picture_to_open(town):
    conn, owner, _ = town
    works = Works(conn)
    sun = "circle 1 1 1 fill #000000"
    works.painting(
        "a sketch",
        "Old",
        "the moon",
        sun,
        Occasion(NOW - timedelta(days=1), "workshop"),
    )
    works.painting("a sketch", "Noon", "the sun", sun, Occasion(NOW, "workshop"))
    later = works.painting(
        "a study", "Dusk", "the hill", sun, Occasion(NOW, "workshop")
    )
    works.piece("a poem", "Moss", "Moss on the stones.", Occasion(NOW, "home"))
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


CLOCK_SONG = (
    "sound flute\nunder sound pluck\ntempo 120\n# ticking\n"
    "melody D5:1 G5:1 rest:1 B5:1\nunder [G2 D3]:2"
)


def test_what_it_made_up_today_shows_by_title_to_play_by_its_number(town):
    conn, owner, _ = town
    works = Works(conn)
    works.tune(
        "a march", "Old", "melody C4:1", Occasion(NOW - timedelta(days=1), "workshop")
    )
    ticking = works.tune(
        "a ticking song", "Clock", CLOCK_SONG, Occasion(NOW, "workshop")
    )
    works.tune(
        "a lullaby", "Hush", "sound bell\nmelody C4:4", Occasion(NOW, "workshop")
    )
    works.painting(
        "a sketch", "Noon", "the sun", "circle 1 1 1 fill #000", Occasion(NOW, "x")
    )
    shown = days(owner)["tunes"]
    assert (shown["heading"], shown["play"], shown["stop"]) == (
        "Played today",
        "Play",
        "Stop",
    )
    # Today's tunes alone, newest first.
    hush, clock = shown["items"]
    at = town_moment(owner.words, NOW, owner.clock)
    # Without its notes, which are asked for by its number when it is played.
    assert clock == {
        "number": ticking.id,
        "title": {"text": "Clock"},
        "at": at,
        "status": [
            {"said": {"text": "a ticking song"}},
            ", on the flute over the pluck, about 2 seconds, ",
            {"time": at},
        ],
        "earlier": [],
        "earlierLabel": None,
    }
    # On one sound, it says only that one.
    assert hush["status"][1] == ", on the bell, about 2 seconds, "
    assert [item["title"]["text"] for item in days(owner)["paintings"]["items"]] == [
        "Noon"
    ]


def test_a_tune_it_reworked_today_shows_with_its_earlier_versions(town):
    conn, owner, _ = town
    works = Works(conn)
    first = works.tune(
        "a lullaby",
        "Hush",
        "melody C4:4",
        Occasion(NOW - timedelta(days=1), "workshop"),
    )
    second = works.tune(
        "a lullaby", "Hush", "melody D4:4", Occasion(NOW, "workshop"), first
    )
    works.tune("a lullaby", "Hushed", "melody E4:4", Occasion(NOW, "workshop"), second)
    # Each version made today shows, the newest saying how often it was reworked.
    hushed, hush = days(owner)["tunes"]["items"]
    assert hushed["title"] == {"text": "Hushed"}
    assert hushed["status"][1] == ", reworked 2 times, on the piano, about 2 seconds, "
    assert hush["status"][1] == ", reworked once, on the piano, about 2 seconds, "
    # Under each, the versions before it, newest first, each to play.
    assert hushed["earlierLabel"] == "2 earlier versions"
    assert [version["title"]["text"] for version in hushed["earlier"]] == [
        "Hush",
        "Hush",
    ]
    assert [version["number"] for version in hushed["earlier"]] == [
        second.id,
        first.id,
    ]
    assert hushed["earlier"][1]["status"][1] == ", on the piano, about 2 seconds, "
    assert hush["earlierLabel"] == "1 earlier version"
    assert [version["earlier"] for version in hushed["earlier"]] == [[], []]


def test_with_nothing_played_today_it_says_so(town):
    _, owner, _ = town
    shown = days(owner)["tunes"]
    assert shown["items"] == []
    assert shown["nothing"] == "Nothing played today yet."


def test_what_it_made_up_shows_in_japanese(town):
    conn, owner, _ = town
    Works(conn).tune("a ticking song", "Clock", CLOCK_SONG, Occasion(NOW, "workshop"))
    translate(conn, "Clock", ja="tokei")
    japanese = in_japanese(owner)
    [clock] = days(japanese)["tunes"]["items"]
    assert clock["title"] == {"text": "tokei"}
    _, detail, _ = clock["status"]
    words = japanese.words
    said = words.say(
        "tunes.on_over",
        sound=words.say("tunes.sounds.flute"),
        under=words.say("tunes.sounds.pluck"),
        length=words.say("tunes.length", count=2),
    )
    assert detail == f"{chr(0x3001)}{said}{chr(0x3001)}"
    assert days(japanese)["tunes"]["play"] == words.say("tunes.play")


def test_with_nothing_written_today_it_says_so(town):
    _, owner, _ = town
    shown = days(owner)["works"]
    assert shown["items"] == []
    assert shown["nothing"] == "Nothing of its own written today yet."


def test_what_it_wrote_shows_translated_in_japanese(town):
    conn, owner, _ = town
    Works(conn).piece("a poem", "Moss", "Moss on the stones.", Occasion(NOW, "home"))
    translate(conn, "Moss", ja="koke")
    [moss] = days(in_japanese(owner))["works"]["items"]
    assert moss["title"] == {"text": "koke"}
    # Not translated yet: marked English, in a Japanese line with its own comma.
    form, comma, _ = moss["status"]
    assert form == {"said": {"text": "a poem", "lang": "en"}}
    assert comma == chr(0x3001)
