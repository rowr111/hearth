import random
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from fakes import Choose

from hearth.config import PROJECT_ROOT
from hearth.loop import Loop
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.remembering.diary import Diary
from hearth.remembering.lookups import Lookups, Source, Topic
from hearth.remembering.memory import Memory
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.identity import Identity
from hearth.resident.threads import ProposedThread, Threads
from hearth.site.pages import GAUGES, esc, load_page_context, weather_line
from hearth.site.panels import LOOKUPS_SHOWN, town_cards, town_panels
from hearth.site.when import day_label, real_time_html, town_time
from hearth.site.words import load_words
from hearth.state import world_to_json
from hearth.storage import save_state
from hearth.town.clock import ManualClock, day_number
from hearth.town.finds import Find, Finds
from hearth.town.weather import Weather, weather_to_json
from hearth.town.world import Underway, WorldState, load_town
from hearth.translations import Translations

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
RESIDENT = Identity("Juniper", "raccoon", ())
ENGLISH = load_words()["en"]
NOW = datetime(2026, 11, 27, 15).astimezone()
RISKY = "<script>x</script>"


def panels(database, label="tidy the den", at=NOW, later=timedelta()):
    """The panels `later` after one step, at `at`, of a loop whose mind chooses
    `label`."""
    path, conn = database
    clock = ManualClock(at)
    Loop(conn, TOWN, clock, Choose(label)).step()
    clock.advance(later)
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
    assert (shown["needs"], shown["right"], shown["under"]) == (waking,) * 3
    assert day_label(ENGLISH, day_number(NOW)) in shown["top"]


# --- The top ----------------------------------------------------------------------


def test_the_top_tells_the_town_s_day_and_time(database):
    # In town time in full, with the part of the day; its real moment in the tooltip.
    when = town_time(ENGLISH, NOW, ManualClock(NOW))
    assert when.startswith(f'<time datetime="{NOW.isoformat()}" title="')
    assert f">{day_label(ENGLISH, day_number(NOW))}, " in when
    assert panels(database)["top"] == f'<p class="when">{when}, afternoon</p>'


def test_on_its_birthday_in_the_town_the_top_says_so(database):
    path, _ = database
    # Day 366, the first of year 2 (2000 was a leap year: days, not dates).
    birthday = datetime(2000, 12, 31, 15).astimezone()
    clock = ManualClock(birthday)
    top = town_panels(load_page_context(path, TOWN, RESIDENT, clock))["top"]
    assert top.endswith(
        '<p class="birthday">Today is Juniper&#x27;s birthday in the town: Juniper '
        "came to live here a year ago today.</p>"
    )
    clock.advance(timedelta(days=365))  # day 1 of year 3
    top = town_panels(load_page_context(path, TOWN, RESIDENT, clock))["top"]
    assert "came to live here 2 years ago today." in top
    clock.advance(timedelta(days=1))
    top = town_panels(load_page_context(path, TOWN, RESIDENT, clock))["top"]
    assert "birthday" not in top
    # In Japanese, with its name in Japanese.
    context = replace(japanese(database), clock=ManualClock(birthday))
    said = context.words.say("panels.birthday", count=1, name=JUNIPER_IN_JAPANESE)
    assert f'<p class="birthday">{esc(said)}</p>' in town_panels(context)["top"]


def test_the_top_tells_the_weather_and_credits_where_it_is_from(database):
    _, conn = database
    rain = Weather(NOW - timedelta(minutes=20), "rain", 6.0, 10.0, 15.0)
    with conn:
        save_state(conn, "weather", weather_to_json(rain), NOW)
    top = panels(database)["top"]
    assert "Rain, 6 degrees" in top
    assert '<a href="https://open-meteo.com/">Open-Meteo</a>' in top


@pytest.mark.parametrize(
    ("weather", "daylight", "words"),
    [
        (("rain", 5.4, 45.0, 70.0), True, "Rain, 5 degrees, strong wind"),
        (("clear", 21.0, 10.0, 15.0), True, "Sunny, 21 degrees"),
        (("clear", 3.0, 10.0, 15.0), False, "Clear, 3 degrees"),
        (("partly cloudy", 9.0, 12.0, 25.0), True, "Partly cloudy, 9 degrees, breezy"),
        (("storm", -0.4, 10.0, 15.0), True, "Storm, 0 degrees, strong wind"),
    ],
)
def test_the_weather_in_a_few_words(weather, daylight, words):
    shown = weather_line(ENGLISH, Weather(NOW, *weather), daylight)
    assert shown.startswith(f'<p class="weather">{words} <span class="status">')


def test_the_weather_and_the_part_of_the_day_in_japanese(database):
    _, conn = database
    windy = Weather(NOW - timedelta(minutes=20), "clear", 13.0, 25.0, 30.0)
    with conn:
        save_state(conn, "weather", weather_to_json(windy), NOW)
    context = japanese(database)
    words = context.words
    top = town_panels(context)["top"]
    sky = words.say("weather.separator").join(
        [
            words.say("weather.sky.sunny"),
            words.say("weather.degrees", degrees=13),
            words.say("weather.wind.breeze"),
        ]
    )
    assert f'<p class="weather">{esc(sky)} ' in top
    link = '<a href="https://open-meteo.com/">Open-Meteo</a>'
    assert words.html("weather.credit", source=link) in top
    assert esc(words.say("time.parts.afternoon")) in top


# --- The needs --------------------------------------------------------------------


def test_the_needs_are_the_gauges(database):
    needs = panels(database)["needs"]
    assert needs.startswith('<section class="gauges"')
    for gauge in [*GAUGES, "mood"]:
        label = ENGLISH.say(f"gauges.{gauge}")
        assert f'<label class="gauge">{label} <meter' in needs
    assert '<label class="gauge">Mood <meter' in needs


# --- The right --------------------------------------------------------------------


def test_the_thinking_box_shows_only_the_newest_thought_and_links_to_them_all(
    database,
):
    path, conn = database
    panels(database)
    for minute, words in [(1, "The first thought."), (2, "The newest thought.")]:
        think(conn, minute, words)
    shown = town_panels(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))
    right = shown["right"]
    assert "thought." not in shown["needs"]
    assert right.startswith('<section class="thinking">\n<h2>Thinking</h2>')
    assert right.count("The newest thought.") == 1
    # The thought on a line of its own, under when and where.
    assert '<p class="considered">The newest thought.</p>' in right
    assert "The first thought." not in right
    assert '<a href="/details#thinking">All of Juniper&#x27;s thoughts</a>' in right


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
    right = panels(database)["right"]  # its turn: it starts tidying the den
    lately = right[right.index('<section class="lately">') :]
    assert lately.startswith('<section class="lately">\n<h2>Just now</h2>')
    # What it is doing now is said under the town, so not again here.
    assert "started tidying the den" not in lately
    shown = [lately.index(text) for text in ("felt calm", "bee", "watered")]
    assert shown == sorted(shown)  # newest first
    assert "a robin sang" not in lately  # only the newest three
    # What happened, under its time and kind rather than running on after them.
    assert '</span><p class="what">felt calm</p></li>' in lately
    assert '<a href="/details#feed">Everything that has happened</a>' in lately


def test_the_right_no_longer_shows_what_it_is_up_to(database):
    _, conn = database
    open_thread(conn, "mend the pocket watch", "project")
    Letters(conn).leave(KEEPER, NOW, "Hello, Juniper!")
    Board(conn).pin(NOW, "wish", "a new spring for the clock")
    right = panels(database)["right"]
    for gone in ("Right now", "Earlier thoughts", "Working on", "On the noticeboard"):
        assert gone not in right
    assert "mend the pocket watch" not in right
    assert "mail waiting" not in right


# --- Under the town ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "doing"),
    [
        ("tidy the den", "Juniper is tidying the den, at home."),
        ("go to the garden", "Juniper is walking to the garden."),
    ],
)
def test_under_the_town_it_says_what_it_is_doing_and_where(database, label, doing):
    assert panels(database, label)["under"].startswith(f'<p class="doing">{doing}</p>')


@pytest.mark.parametrize(
    ("label", "doing"),
    [
        ("look around the garden", "Juniper is looking around the garden."),
        ("water the herbs", "Juniper is watering the herbs, in the garden."),
    ],
)
def test_where_it_is_goes_unsaid_when_what_it_is_doing_names_it(database, label, doing):
    path, conn = database
    panels(database)
    garden = TOWN.activities_in(TOWN.places["garden"])
    activity = next(a for a in garden if a.label == label)
    underway = Underway(activity, NOW, NOW + timedelta(minutes=activity.minutes))
    state = WorldState(location="garden", underway=underway)
    with conn:
        save_state(conn, "world", world_to_json(state), NOW)
    shown = town_panels(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))
    assert shown["under"].startswith(f'<p class="doing">{doing}</p>')


def span(start, end, same_day=True):
    """When something under way began and ends, as the line under the town says it:
    in town time, the end only as a time of day when it ends the day it began."""
    clock = ManualClock(start)
    began = town_time(ENGLISH, start, clock)
    ends = town_time(ENGLISH, end, clock, time_only=same_day)
    return f'<p class="along">{began} to {ends}</p>'


def test_under_the_town_it_says_when_it_began_and_ends_and_how_far_along(database):
    under = panels(database, "tidy the den", later=timedelta(minutes=5))["under"]
    assert span(NOW, NOW + timedelta(minutes=20)) in under
    assert '<progress max="1" value="0.25" aria-label="How far along">25%' in under


def test_a_walk_has_its_bar_too(database):
    under = panels(database, "go to the garden")["under"]
    assert span(NOW, NOW + timedelta(minutes=2)) in under
    assert '<progress max="1" value="0.00"' in under


def test_what_lasts_until_dawn_says_until_when_in_full_since_it_is_the_next_day(
    database,
):
    night = datetime(2026, 11, 27, 23).astimezone()
    dawn = datetime(2026, 11, 28, 7).astimezone()
    under = panels(database, "sleep", at=night, later=timedelta(hours=2))["under"]
    assert under.startswith('<p class="doing">Juniper is sleeping, at home.</p>')
    assert span(night, dawn, same_day=False) in under
    assert f">{day_label(ENGLISH, day_number(dawn))}, " in span(
        night, dawn, same_day=False
    )
    assert '<progress max="1" value="0.25"' in under


def test_with_nothing_under_way_there_is_no_bar(database):
    _, conn = database
    panels(database)
    with conn:
        save_state(conn, "world", world_to_json(WorldState(location="home")), NOW)
    path, _ = database
    shown = town_panels(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))
    assert shown["under"] == '<p class="doing">Juniper is at home.</p>'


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
    # The newest thought and what it noticed: the rest is not shown on the right.
    assert shown["right"].count("&lt;script&gt;") == 2


# --- Cards ------------------------------------------------------------------------


def cards(database, diary=None):
    path, _ = database
    clock = ManualClock(NOW)
    return town_cards(load_page_context(path, TOWN, RESIDENT, clock, diary=diary))


# Juniper in katakana, as the identity file can name it in Japanese.
JUNIPER_IN_JAPANESE = "".join(map(chr, (0x30B8, 0x30E5, 0x30CB, 0x30D1, 0x30FC)))


def japanese(database):
    """A page context in Japanese, the resident named in Japanese too."""
    path, _ = database
    resident = replace(RESIDENT, names={"ja": {"name": JUNIPER_IN_JAPANESE}})
    context = load_page_context(path, TOWN, resident, ManualClock(NOW))
    return replace(context, language="ja")


def test_the_mailbox_card_counts_the_letters_waiting_in_each_language(database):
    _, conn = database
    letters = Letters(conn)
    letters.leave(KEEPER, NOW - timedelta(hours=1), "One.")
    assert "<p>1 letter waiting for Juniper.</p>" in cards(database)["mail"]
    letters.leave(KEEPER, NOW, "Two.")
    assert "<p>2 letters waiting for Juniper.</p>" in cards(database)["mail"]
    context = japanese(database)
    said = context.words.say("cards.mail.waiting", count=2, name=JUNIPER_IN_JAPANESE)
    assert f"<p>{esc(said)}</p>" in town_cards(context)["mail"]


def test_the_cards_in_japanese_are_worded_in_japanese(database):
    _, conn = database
    Board(conn).pin(NOW, "wish", "a new spring")
    context = japanese(database)
    english, words = context.wording["en"], context.words
    shown = town_cards(context)
    for card, keys in {
        "mail": ("title", "nothing", "leave_note"),
        "board": ("title", "answer", "kinds.wish"),
        "finds": ("title", "nothing"),
        "diary": ("title", "nothing"),
        "terminal": ("title", "nothing"),
    }.items():
        # As shown text, between tags (the kind's own name is in its class).
        for key in keys:
            assert f">{esc(words.say(f'cards.{card}.{key}'))}<" in shown[card]
            assert f">{esc(english.say(f'cards.{card}.{key}'))}<" not in shown[card]
    days = words.say("cards.diary.days", name=JUNIPER_IN_JAPANESE)
    assert f'<a href="/days">{esc(days)}</a>' in shown["diary"]
    # The kind of pin is worded, but keeps its own name for the page's colors.
    assert '<span class="kind kind-wish">' in shown["board"]


def test_the_panels_in_japanese_are_worded_in_japanese(database):
    _, conn = database
    Loop(conn, TOWN, ManualClock(NOW), Choose("tidy the den")).step()
    context = japanese(database)
    english, words = context.wording["en"], context.words
    shown = town_panels(context)
    for key in ("lately", "whole_feed"):
        assert esc(words.say(f"panels.{key}")) in shown["right"]
        assert esc(english.say(f"panels.{key}")) not in shown["right"]
    every = words.say("panels.all_thoughts", name=JUNIPER_IN_JAPANESE)
    assert esc(every) in shown["right"]
    assert esc(words.say("details.thinking")) in shown["right"]
    needs = words.say("panels.needs", name=JUNIPER_IN_JAPANESE)
    assert f'aria-label="{esc(needs)}"' in shown["needs"]
    # What it is doing is a Japanese sentence around its name, and the bar is named
    # in Japanese.
    assert shown["under"].startswith(f'<p class="doing">{JUNIPER_IN_JAPANESE}')
    assert f'aria-label="{esc(words.say("under.along"))}"' in shown["under"]


def test_before_anything_the_panels_say_it_is_waking_up_in_japanese(database):
    shown = town_panels(japanese(database))
    words = japanese(database).words
    waking = f"<p>{esc(words.say('panels.waking', name=JUNIPER_IN_JAPANESE))}</p>"
    assert shown["right"] == shown["needs"] == shown["under"] == waking


def test_the_noticeboard_card_links_to_answer_each_unanswered_pin(database):
    _, conn = database
    board = Board(conn)
    asked = board.pin(NOW - timedelta(hours=2), "question", "Who hums at night?")
    wished = board.pin(NOW - timedelta(hours=1), "wish", "a new spring")
    # Answered as soon as a note about it is sent, before Juniper reads it.
    Letters(conn).leave(KEEPER, NOW, "Here is a spring.", wished.id)
    card = cards(database)["board"]
    assert card.startswith("<h3>The noticeboard</h3>")
    assert (
        f'Who hums at night? <a href="/note?about={asked.id}">Answer this</a>' in card
    )
    assert 'a new spring <span class="status">answered</span>' in card
    assert card.count("Answer this") == 1


def test_the_mailbox_card_says_what_is_waiting_and_the_latest_letters(database):
    _, conn = database
    letters = Letters(conn)
    first = letters.leave(KEEPER, NOW - timedelta(days=1), "Hello, Juniper!")
    letters.mark_read([first], NOW - timedelta(hours=20))
    letters.reply([first], NOW - timedelta(hours=19), "Dear Keeper, the moss is soft.")
    letters.leave(KEEPER, NOW, "How is the moss?")
    card = cards(database)["mail"]
    assert "<p>1 letter waiting for Juniper.</p>" in card
    newest, oldest = card.index("How is the moss?"), card.index("Hello, Juniper!")
    assert newest < card.index("the moss is soft") < oldest
    # A letter crosses from the reader's world: in real time, in full.
    assert f"from you, {real_time_html(ENGLISH, NOW)}" in card
    assert f"from Juniper, {real_time_html(ENGLISH, NOW - timedelta(hours=19))}" in card
    assert '<a href="/note">Leave a note</a>' in card


def test_the_mailbox_card_names_a_friend_and_juniper_s_reply_to_them(database):
    _, conn = database
    mossy = People(conn).add("Mossy", NOW - timedelta(days=2))
    letters = Letters(conn)
    note = letters.leave(mossy.id, NOW - timedelta(hours=3), "Hello from the hill.")
    letters.screened(note, True, NOW - timedelta(hours=3))
    letters.mark_read([note], NOW - timedelta(hours=2))
    letters.reply([note], NOW - timedelta(hours=1), "Hello, Mossy.")
    letters.leave(KEEPER, NOW, "And hello from me.")
    card = cards(database)["mail"]
    assert f"from Mossy, {real_time_html(ENGLISH, NOW - timedelta(hours=3))}" in card
    reply_at = real_time_html(ENGLISH, NOW - timedelta(hours=1))
    assert f"from Juniper to Mossy, {reply_at}" in card
    assert f"from you, {real_time_html(ENGLISH, NOW)}" in card


def test_a_letter_on_the_mailbox_card_opens_to_the_whole_of_it(database):
    _, conn = database
    long = " ".join(f"word{n}" for n in range(60)) + "\nA second line & more."
    Letters(conn).leave(KEEPER, NOW, long)
    card = cards(database)["mail"]
    summary = card[card.index("<summary>") : card.index("</summary>")]
    assert "word0" in summary
    assert "word59" not in summary  # folded to its start
    assert "..." in summary
    # The start is its own, hidden while the letter is open, so it is not twice.
    assert '<span class="start">word0 ' in summary
    whole = esc(long)
    assert f'</summary><p class="letter">{whole}</p></details>' in card
    assert "A second line &amp; more." in card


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
    card = cards(database)["finds"]
    key = card.index("a rusty key, found on the path by the stream")
    bead = card.index("a blue bead, found in the garden")
    assert bead < key
    found = town_time(ENGLISH, NOW - timedelta(days=3), ManualClock(NOW))
    assert f'<span class="status">{found}</span>' in card


def test_the_desk_card_shows_today_s_diary(database, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(NOW - timedelta(hours=1), "The moss was soft today.")
    card = cards(database, diary)["diary"]
    assert card.startswith("<h3>Today&#x27;s diary</h3>")
    assert "The moss was soft today." in card
    assert '<a href="/days">Juniper&#x27;s days</a>' in card


def test_the_terminal_card_shows_what_it_looked_up_newest_first(database):
    _, conn = database
    lookups = Lookups(conn)
    moss = Topic("question", "7", "why does moss grow?")
    wiki = Source("Moss - Wikipedia", "https://en.wikipedia.org/wiki/Moss")
    untitled = Source("https://example.org/moss", "https://example.org/moss")
    lookups.record(
        NOW - timedelta(hours=3),
        moss,
        "found",
        "Moss keeps damp in the shade.",
        [wiki, untitled],
        searches=1,
        pages=1,
    )
    moths = Topic("interest", "1", "moths")
    lookups.record(NOW - timedelta(hours=2), moths, "declined")
    herons = Topic("interest", "2", "herons")
    lookups.record(NOW - timedelta(hours=1), herons, "hummed")
    card = cards(database)["terminal"]
    assert card.startswith("<h3>The old terminal</h3>")
    shown = [card.index(text) for text in ("herons", "moths", "moss")]
    assert shown == sorted(shown)  # newest first
    # What it found, folded to when and what, opening to it and the titles of the
    # pages it read.
    when = town_time(ENGLISH, NOW - timedelta(hours=3), ManualClock(NOW))
    assert (
        f'<summary><span class="status">{when}</span> why does moss grow?</summary>'
        '<p class="looked">Moss keeps damp in the shade.</p>'
    ) in card
    assert '<ul class="sources"><li>Moss - Wikipedia</li></ul>' in card
    # The tries that found nothing say how they went.
    assert 'moths <span class="status">thought better of it</span>' in card
    assert 'herons <span class="status">the terminal only hummed' in card
    # No links, and no addresses: not the pages' it read.
    assert "<a" not in card
    assert "http" not in card
    assert "example." not in card


def test_the_terminal_card_shows_only_the_latest_few(database):
    _, conn = database
    lookups = Lookups(conn)
    for hours in range(LOOKUPS_SHOWN + 1):
        topic = Topic("interest", str(hours), f"topic number {hours}")
        lookups.record(NOW - timedelta(hours=hours), topic, "declined")
    card = cards(database)["terminal"]
    assert card.count("<li>") == LOOKUPS_SHOWN
    assert f"topic number {LOOKUPS_SHOWN}" not in card  # the oldest


def test_each_card_says_when_there_is_nothing_in_it(database):
    shown = cards(database, None)
    assert "<p>Nothing waiting.</p>" in shown["mail"]
    assert "<p>Nothing pinned.</p>" in shown["board"]
    assert "<p>Nothing kept yet.</p>" in shown["finds"]
    assert "<p>Nothing written today yet.</p>" in shown["diary"]
    assert "<p>Nothing looked up yet.</p>" in shown["terminal"]


def test_everything_juniper_or_you_wrote_is_escaped_in_the_cards(database, tmp_path):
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
    shown = cards(database, diary)
    for html in shown.values():
        assert "<script>" not in html
    for name in ("board", "mail", "diary"):
        assert "&lt;script&gt;" in shown[name]
    assert shown["terminal"].count("&lt;script&gt;") == 3


# --- The town's own words in Japanese -----------------------------------------------


def test_under_the_town_in_japanese_tells_the_place_and_activity_in_japanese(database):
    _, conn = database
    Loop(conn, TOWN, ManualClock(NOW), Choose("tidy the den")).step()
    context = japanese(database)
    words, town_words = context.words, context.town_words
    tidy = next(a for a in TOWN.places["home"].activities if a.label == "tidy the den")
    said = words.say(
        "under.doing_at",
        name=JUNIPER_IN_JAPANESE,
        where=town_words.where("home"),
        doing=town_words.doing(tidy),
    )
    under = town_panels(context)["under"]
    assert under.startswith(f'<p class="doing">{esc(said)}</p>')
    assert town_words.doing(tidy) != tidy.doing


def test_a_walk_under_the_town_in_japanese_reads_as_the_walk_there(database):
    _, conn = database
    Loop(conn, TOWN, ManualClock(NOW), Choose("go to the garden")).step()
    context = japanese(database)
    going = context.town_words.places["garden"].going
    said = context.words.say("under.doing", name=JUNIPER_IN_JAPANESE, doing=going)
    assert town_panels(context)["under"].startswith(f'<p class="doing">{esc(said)}</p>')


def test_a_thought_s_moves_in_japanese(database):
    _, conn = database
    Loop(conn, TOWN, ManualClock(NOW), Choose("tidy the den")).step()
    think(conn, 1, "That loose spring again.")
    context = japanese(database)
    move = context.town_words.move("tinker at the workbench")
    chose = context.words.say("thoughts.chose", moves=move)
    assert esc(chose) in town_panels(context)["right"]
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
    assert f"<li>{esc(kept)} " in town_cards(context)["finds"]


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
    assert f"<li>{esc(kept)} " in town_cards(context)["finds"]
    english = cards(database)["finds"]
    assert "<li>a blue feather, found on the path by the stream " in english


# --- What was written, translated ---------------------------------------------------


def test_a_letter_written_in_japanese_reads_in_english_on_english_pages(database):
    path, conn = database
    Letters(conn).leave(KEEPER, NOW, "Genki desu ka?")
    Translations(conn).keep(
        {"Genki desu ka?": {"en": "How are you?", "ja": "Genki desu ka?"}}, NOW
    )
    card = town_cards(load_page_context(path, TOWN, RESIDENT, ManualClock(NOW)))["mail"]
    assert '<p class="letter">How are you?</p>' in card
    assert "Genki desu ka?" not in card


def test_a_letter_not_yet_translated_is_marked_english_on_japanese_pages(database):
    _, conn = database
    Letters(conn).leave(KEEPER, NOW, "Hello, Juniper!")
    card = town_cards(japanese(database))["mail"]
    assert '<span class="start" lang="en">Hello, Juniper!</span></summary>' in card
    assert '<p class="letter" lang="en">Hello, Juniper!</p>' in card


def test_the_feed_box_in_japanese_shows_its_lines_translated(database):
    _, conn = database
    Memory(conn).add_feed(NOW - timedelta(minutes=5), "noticed", "a robin sang")
    Loop(conn, TOWN, ManualClock(NOW), Choose("tidy the den")).step()
    Translations(conn).keep({"a robin sang": {"ja": "komadori ga utatta"}}, NOW)
    right = town_panels(japanese(database))["right"]
    assert "komadori ga utatta" in right
