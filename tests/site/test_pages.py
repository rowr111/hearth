"""What each page shows, from a database seeded through the real stores."""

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
from hearth.resident.identity import CharacterLine, Identity, IdentityError
from hearth.resident.interests import Interests, ProposedInterest
from hearth.resident.knowhow import KnowHow, ProposedTip
from hearth.resident.practice import Practice
from hearth.resident.settled import ProposedStatement, Settled
from hearth.resident.threads import ProposedThread, Threads
from hearth.resident.views import ProposedView, Views
from hearth.site.language import LANGUAGES, picker
from hearth.site.pages import (
    GAUGES,
    THOUGHTS_SHOWN,
    esc,
    load_page_context,
    render_page,
    render_town_page,
)
from hearth.site.panels import town_panels
from hearth.site.when import day_in_sentence, real_when, town_time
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
from hearth.town.moves import NEEDS, Activity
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


@pytest.fixture
def world(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    clock = ManualClock(NOW)
    loop = Loop(conn, TOWN, clock, ScriptedMind(random.Random(1)))
    loop.step()
    context = load_page_context(path, TOWN, RESIDENT, clock, allowance=3.0)
    yield conn, context
    conn.close()


def page(context, path):
    return render_page(context, path)


# --- The menu ---------------------------------------------------------------------


def test_every_page_has_the_menu_with_its_own_page_marked(world):
    _, context = world
    for path in ("/details", "/self", "/days", "/memories"):
        text = page(context, path)
        assert f'<a href="{path}" aria-current="page">' in text
        assert '<a href="/self">' in text or path == "/self"
        assert '<a href="/note">Leave a note</a>' in text
    assert "Who Juniper is" in page(context, "/details")
    assert "Juniper&#x27;s days" in page(context, "/details")
    assert '<a href="/">Town</a>' in page(context, "/details")


def test_the_town_page_is_a_canvas_its_script_draws_and_never_reloads(world):
    _, context = world
    text = render_town_page(context, town_panels(context))
    assert '<a href="/" aria-current="page">Town</a>' in text
    assert '<div class="frame">\n          <canvas id="town"' in text
    assert "http-equiv" not in text


def test_the_town_page_has_a_button_to_see_inside_or_out_hidden_at_first(world):
    _, context = world
    text = render_town_page(context, town_panels(context))
    # Its words for both views come with it, for town.js to show.
    button = (
        '<button type="button" class="view-toggle" id="view-toggle" '
        'data-inside="Inside" data-outside="Outside" data-show-town="Show the town" '
        'data-show-inside="Show inside" hidden>Outside</button>'
    )
    assert button in text
    assert text.index('<div class="frame">') < text.index(button)


def test_the_town_page_is_first_served_with_its_panels_in_place(world):
    _, context = world
    panels = town_panels(context)
    text = render_town_page(context, panels)
    for name, html in panels.items():
        assert f'id="panel-{name}">{html}</' in text
    assert '<aside class="right" id="panel-right"><section class="thinking">' in text
    # The needs sit in the town's column, above the frame, with it on its stage.
    stage = text.index('<div class="stage">')
    assert text.index('<section class="town">') < stage < text.index('id="panel-needs"')
    assert text.index('id="panel-needs"') < text.index('<div class="frame">')
    assert text.index('<canvas id="town"') < text.index('id="panel-under"')
    assert text.index('<canvas id="town"') < text.index('id="panel-right"')
    assert '<script src="/town.js"></script>' in text
    assert '<script type="module" src="/panels.js"></script>' in text
    assert '<script type="module" src="/sounds.js"></script>' in text


def test_the_town_page_has_its_speaker_in_the_header_s_corner_off_at_first(world):
    _, context = world
    text = render_town_page(context, town_panels(context))
    # Its titles for on, off and waiting to be heard come with it, for sounds.js.
    speaker = (
        '<button type="button" class="sound-toggle" '
        'id="sound-toggle" aria-label="Sound" aria-pressed="false" '
        'title="Sound off" data-on="Sound on" data-off="Sound off" '
        'data-waiting="Click anywhere to hear the sounds">&#x1F507;</button></div>'
    )
    assert speaker in text
    # The language picker comes first, beside it.
    assert f'<div class="corner">{picker("en", "/")}{speaker}' in text
    assert text.index(speaker) < text.index("</header>") < text.index("<main>")
    assert chr(0x1F507) not in text  # the emoji is written as its code point


def test_the_other_pages_have_the_language_picker_in_the_corner(world):
    _, context = world
    for path in ("/details", "/self", "/days", "/memories"):
        text = page(context, path)
        assert f'<div class="corner">{picker("en", path)}</div>' in text
        assert "sound-toggle" not in text


@pytest.mark.parametrize("language", ["en", "ja"])
def test_each_page_says_its_language_and_marks_it_on_the_picker(world, language):
    _, context = world
    in_language = replace(context, language=language)
    pages = [page(in_language, path) for path in ("/details", "/self", "/days")]
    pages.append(render_town_page(in_language, town_panels(in_language)))
    for text in pages:
        assert f'<html lang="{language}">' in text
        assert f">{LANGUAGES[language].label}</summary>" in text
        assert f'hreflang="{language}" ' in text
        [marked] = [link for link in text.split("<a ") if 'aria-current="true"' in link]
        assert f'hreflang="{language}"' in marked


# Juniper in katakana, as the identity file can name it in Japanese.
JUNIPER_IN_JAPANESE = "".join(map(chr, (0x30B8, 0x30E5, 0x30CB, 0x30D1, 0x30FC)))


def in_japanese(context):
    """The context in Japanese, with the resident named in Japanese too."""
    resident = replace(context.resident, names={"ja": {"name": JUNIPER_IN_JAPANESE}})
    return replace(context, language="ja", resident=resident)


def test_the_town_page_in_japanese_is_worded_in_japanese(world):
    _, context = world
    japanese = in_japanese(context)
    english, words = context.wording["en"], context.wording["ja"]
    text = render_town_page(japanese, town_panels(japanese))
    for key in (
        "menu.town",
        "menu.memories",
        "menu.details",
        "menu.note",
        "picker.label",
        "panels.lately",
        "panels.whole_feed",
        "town.outside",
        "speaker.off",
    ):
        assert esc(words.say(key)) in text
        assert esc(english.say(key)) not in text
    assert esc(words.say("layout.subtitle", species="raccoon")) in text
    made = real_when(words, NOW, seconds=True)
    assert f"<footer>{esc(words.say('layout.updated', time=made))}</footer>" in text
    # The resident goes by its Japanese name.
    assert esc(words.say("menu.days", name=JUNIPER_IN_JAPANESE)) in text
    assert esc(english.say("menu.days", name="Juniper")) not in text
    # The scripts' words come in Japanese too.
    assert f'data-inside="{esc(words.say("town.inside"))}"' in text
    assert f'data-show-town="{esc(words.say("town.show_town"))}"' in text
    assert f'data-waiting="{esc(words.say("speaker.waiting"))}"' in text


def test_a_named_town_is_named_on_the_pages_in_each_language(world):
    _, context = world
    sukurappuuddo = "".join(
        map(chr, (0x30B9, 0x30AF, 0x30E9, 0x30C3, 0x30D7, 0x30A6, 0x30C3, 0x30C9))
    )
    resident = replace(
        context.resident, town="Scrapwood", names={"ja": {"town": sukurappuuddo}}
    )
    named = replace(context, resident=resident)
    text = render_town_page(named, town_panels(named))
    assert "the raccoon, at home in Scrapwood" in text
    assert "Scrapwood, Juniper&#x27;s town, drawn in pixels." in text
    japanese = replace(named, language="ja")
    words = japanese.words
    text = render_town_page(japanese, town_panels(japanese))
    subtitle = words.say("layout.subtitle_town", species="raccoon", town=sukurappuuddo)
    assert esc(subtitle) in text
    canvas = words.say("town.canvas_town", name="Juniper", town=sukurappuuddo)
    assert esc(canvas) in text
    # Unnamed, it is at home in hearth.
    plain = render_town_page(context, town_panels(context))
    assert "the raccoon, at home in hearth" in plain
    assert "Juniper&#x27;s town, drawn in pixels." in plain


def test_a_page_s_footer_says_how_often_it_reloads_in_its_language(world):
    _, context = world
    japanese = in_japanese(context)
    text = page(context, "/details")
    # When it was made is real time, in full, to the second.
    made = real_when(context.words, NOW, seconds=True)
    assert (
        f"<footer>Updated {made}. This page reloads every 2 seconds.</footer>" in text
    )
    made = real_when(japanese.words, NOW, seconds=True)
    said = japanese.words.say("layout.updated_reloading", count=2, time=made)
    assert f"<footer>{esc(said)}</footer>" in page(japanese, "/details")


@pytest.mark.parametrize(
    ("path", "keys"),
    [
        ("/details", ("details.told", "details.thinking", "details.feed")),
        (
            "/self",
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
            "/days",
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
            "/memories",
            ("memories.kept", "memories.strongest", "memories.nothing_kept"),
        ),
    ],
)
def test_each_page_in_japanese_is_worded_in_japanese(world, path, keys):
    _, context = world
    english, words = context.wording["en"], context.wording["ja"]
    text = page(in_japanese(context), path)
    for key in keys:
        assert esc(words.say(key, name=JUNIPER_IN_JAPANESE)) in text, key
        assert esc(english.say(key, name="Juniper")) not in text, key


def test_the_self_page_s_counts_and_spending_in_japanese(world):
    _, context = world
    japanese = in_japanese(context)
    words = japanese.words
    text = page(japanese, "/self")
    lines = esc(words.say("self.tiles.written", count=2))
    assert f'<span class="number">2</span> {lines}</p>' in text
    counted = words.say(
        "self.sheet_count", written=2, added=0, name=JUNIPER_IN_JAPANESE
    )
    assert esc(counted) in text
    spent = words.say("self.spent_of", spent="$0.00", allowance="$3.00")
    assert f"<p>{esc(words.say('self.spent', count=0, spent=spent))}</p>" in text
    locked = f'<span class="status">{esc(words.say("self.locked"))}</span>'
    assert locked in text


@pytest.mark.parametrize("language", ["de", "en"])
def test_naming_the_resident_in_a_language_the_pages_lack_is_refused(
    world, tmp_path, language
):
    _, context = world
    resident = replace(RESIDENT, names={language: {"name": "Junie"}})
    with pytest.raises(IdentityError, match=rf"in \['{language}'\]"):
        load_page_context(context.database, TOWN, resident, ManualClock(NOW))


def test_what_it_notices_where_it_is_shows_on_the_page_too(world):
    conn, context = world
    Letters(conn).leave(KEEPER, NOW - timedelta(hours=1), "Hello, Juniper!")
    state, _ = load_state(conn, TOWN)
    flag = "The mailbox flag is up: there is mail waiting."
    assert state.location == "home"
    assert flag in page(context, "/details")


def test_the_page_about_now_reloads_often_and_the_others_now_and_then(world):
    _, context = world
    assert '<meta http-equiv="refresh" content="2">' in page(context, "/details")
    assert '<meta http-equiv="refresh" content="30">' in page(context, "/self")


# --- Now --------------------------------------------------------------------------


def test_each_need_has_a_gauge_but_not_on_the_details_page(world):
    _, context = world
    assert set(GAUGES) == set(NEEDS)
    # The gauges are on the Town page (see test_panels), not again here.
    text = page(context, "/details")
    assert 'class="gauges"' not in text
    assert '<label class="gauge">' not in text


def test_what_it_is_holding_is_shown(world):
    conn, context = world
    Finds(conn, [Find("a rusty key", "stream", "object", "a rusty key")]).come_across(
        "stream", NOW, random.Random(1)
    )
    text = page(context, "/details")
    assert "In its paws: a rusty key, found on the path by the stream." in text


def test_between_choices_the_now_page_offers_what_the_loop_would(world):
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
    text = page(context, "/details")
    assert "- check the mailbox" in text  # only while mail is waiting
    assert "- practice whittling" in text  # a craft of its own


def think(conn, at, consider, made_by="claude", moves=("tinker at the workbench",)):
    Thoughts(conn).record(
        Thought(at, "workshop", consider, moves, "I like taking things apart.", made_by)
    )


def test_its_latest_thoughts_run_newest_first(world):
    conn, context = world
    for minute in range(1, THOUGHTS_SHOWN + 2):
        think(conn, NOW + timedelta(minutes=minute), f"Thought number {minute}.")
    text = page(context, "/details")
    shown = [n for n in range(1, THOUGHTS_SHOWN + 2) if f"number {n}." in text]
    assert shown == list(range(2, THOUGHTS_SHOWN + 2))  # the oldest has gone
    assert text.index("Thought number 11.") < text.index("Thought number 10.")


def test_a_thought_shows_when_where_and_what_it_chose_and_why(world):
    conn, context = world
    at = NOW + timedelta(minutes=1)
    think(conn, at, "That loose spring again.")
    # When, in town time in full, with its real moment.
    when = town_time(context.words, at, context.clock)
    assert "Day " in when
    # The thought on a line of its own, under when and where.
    assert (
        f'<li>{when} <span class="status">in the workshop</span><p class="considered">'
        'That loose spring again.</p><p class="chose">Chose to tinker at the '
        "workbench. I like taking things apart.</p></li>"
    ) in page(context, "/details")


def test_thoughts_not_claude_s_are_quieter_and_say_which_mind_made_them(world):
    conn, context = world
    moves = ("go to the garden", "water the herbs")
    at = NOW + timedelta(minutes=1)
    think(conn, at, "Foggy.", made_by="autopilot", moves=moves)
    text = page(context, "/details")
    when = town_time(context.words, at, context.clock)
    assert (
        f'<li class="aside">{when} <span class="kind">autopilot</span> '
        '<span class="status">in the workshop</span><p class="considered">Foggy.</p>'
    ) in text
    assert "Chose to go to the garden, then water the herbs." in text
    # The fixture's step was the scripted mind's.
    assert '<span class="kind">scripted</span>' in text


# --- Who it is --------------------------------------------------------------------


def test_the_character_sheet_shows_yours_beside_its_own(world):
    conn, context = world
    Character(conn, RESIDENT).revise(
        [ProposedLine("I hum when I am busy.", "hummed the whole time")], [], DAY, NOW
    )
    text = page(context, "/self")
    assert "2 written, 1 added by Juniper" in text
    assert 'Juniper mends broken things. <span class="status">locked</span>' in text
    assert "I hum when I am busy." in text
    since = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    borne_out = f'"hummed the whole time": borne out on 1 night, since {since}'
    assert esc(borne_out) in text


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

    text = page(context, "/self")
    assert "let go</span> I hum when I am busy." in text
    assert (
        f'faded</span> Moths fascinate me.<p class="evidence">nothing bore it out for '
        f"{UNSUPPORTED_FOR.days} nights" in text
    )
    assert "came to believe</span> Naps restore me." in text
    assert text.index("Naps restore me.") < text.index("let go</span>")
    assert 'Naps restore me. <span class="status">borne out 3 times</span>' in text
    assert "Nothing yet: Juniper is still who you wrote." in text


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
    text = page(context, "/self")
    since = day_in_sentence(context.words, day_of(date(2026, 11, 26)))
    assert (
        "tell the Keeper about the lamp (a promise to the Keeper) "
        f'<span class="status">since {since}</span>' in text
    )
    assert "Notes for tomorrow" in text
    assert "<li>Oil the hinge.</li>" in text
    assert '<span class="number">1</span> thing on its mind' in text
    assert '<span class="number">2</span> lines you wrote' in text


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
    assert "draw Mossy the stream (a promise to Mossy)" in page(context, "/self")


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
    text = page(context, "/self")
    assert 'moths <span class="status">curious</span>' in text
    assert 'lamps <span class="status">a spark</span>' in text
    assert 'aria-label="fed on 2 of the last 14 nights"' in text
    assert text.count('class="night fed"') == 3
    until = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    assert f"Used to be into: the moon (until {until})" in text
    interests.hold_to(1, day)
    text = page(context, "/self")
    assert 'lamps <span class="status">fading, too tired to keep it up</span>' in text


def test_practice_and_today_s_spending(world):
    conn, context = world
    practice = Practice(conn)
    for hours in (2, 1):
        practice.go("tinkering", NOW - timedelta(hours=hours))
    Budget(conn, ManualClock(NOW), 3.0, PRICES).record(
        SMALL, Usage(input_tokens=1_000_000, output_tokens=0)
    )
    text = page(context, "/self")
    assert 'tinkering <span class="status">2 goes, new to it</span>' in text
    assert "$0.10 of $3.00 so far today, over 1 call." in text
    assert "Translating the pages: $0.00 of at most $0.30 today." in text


def test_what_translating_the_pages_has_cost_today(world):
    conn, context = world
    Budget(conn, ManualClock(NOW), 3.0, PRICES).record(
        SMALL, Usage(input_tokens=0, output_tokens=100_000), True
    )
    text = page(context, "/self")
    said = "Translating the pages: $0.05 of at most $0.30 today."
    assert f'<p class="status">{said}</p>' in text
    assert "$0.05 of $3.00 so far today, over 1 call." in text
    words = in_japanese(context).words
    japanese = words.say("self.translating", spent="$0.05", ceiling="$0.30")
    assert esc(japanese) in page(in_japanese(context), "/self")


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
    text = page(context, "/self")
    since = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    assert (
        f'whittling <span class="status">1 go, new to it, its own since {since}</span>'
        '<p class="entry">The knife &lt;slipped&gt; &amp; I nicked the bark.</p>'
    ) in text
    assert "Asking you if it can learn weaving" in text
    assert '<a href="/note">answer on the note page</a>' in text


def test_a_craft_of_its_own_not_yet_tried_is_shown_too(world):
    conn, context = world
    crafts = Crafts(conn, TOWN)
    craft = crafts.ask(
        ProposedCraft("whittling", "workshop", "why", "a pale moth circling"), DAY, NOW
    )
    crafts.answer(craft.id, True, NOW)
    text = page(context, "/self")
    assert 'whittling <span class="status">not tried yet, its own since' in text
    assert "Asking you" not in text


# --- Its days ---------------------------------------------------------------------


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
    text = page(context, "/days")
    assert '<p class="entry">I fixed the lamp.</p>' in text
    assert "Rain all day." in text
    assert "a blue feather, in the garden" in text
    assert "done</span> mend the lamp" in text


def test_today_s_thoughts_wait_behind_a_link_whose_address_keeps_them_open(world):
    conn, context = world
    # The fixture's step left one thought today.
    assert '<a href="/days?thoughts=1">Show today&#x27;s thought</a>' in page(
        context, "/days"
    )
    think(conn, NOW - timedelta(days=1), "A thought from yesterday.")
    think(conn, NOW + timedelta(minutes=1), "A thought from today.")
    closed = page(context, "/days")
    assert "Show all 2 of today&#x27;s thoughts</a>" in closed
    assert "A thought from today." not in closed
    opened = render_page(context, "/days", open_thoughts=True)
    assert '<a href="/days">Hide today&#x27;s thoughts</a>' in opened
    # Newest first: before the fixture's, which the scripted mind made earlier.
    scripted = opened.index('<span class="kind">scripted</span>')
    assert opened.index("A thought from today.") < scripted
    assert "A thought from yesterday." not in opened
    assert '<meta http-equiv="refresh" content="30">' in opened


# --- Memories ---------------------------------------------------------------------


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
    text = page(context, "/memories")
    kept, lately = text.split("Strongest lately")
    assert "the first snow" in kept
    assert "watched the rain" in lately
    assert "the first snow" not in lately
    assert [tuple(row) for row in conn.execute("SELECT * FROM memories")] == before


def test_a_memory_shows_how_often_it_happened_and_a_strong_feeling(world):
    conn, context = world
    moody = Memory(conn, mood=lambda: 0.8)
    for hours in (4, 3, 2):
        moody.remember(NOW - timedelta(hours=hours), "stream", "skipped stones", 0.5)
    Memory(conn).remember(NOW - timedelta(hours=1), "home", "tidied the den", 0.5)
    text = page(context, "/memories")
    assert 'skipped stones <span class="status">3 times, cheerful</span></li>' in text
    assert "tidied the den</li>" in text


# --- Escaping ---------------------------------------------------------------------


def test_everything_juniper_wrote_is_escaped_on_every_page(world):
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
    for path in ("/details", "/self", "/days", "/memories"):
        assert "<script>" not in page(context, path)
    assert "&lt;script&gt;" in page(context, "/self")


def test_the_now_page_shows_the_weather_only_as_it_is_told(world):
    conn, context = world
    rain = Weather(NOW - timedelta(minutes=20), "rain", 6.0, 10.0, 15.0)
    with conn:
        save_state(conn, "weather", weather_to_json(rain), NOW)
    text = page(context, "/details")
    # In what it is told, but not as a line of its own: the Town page has that,
    # with its credit (see test_panels).
    assert rain.describe() in text
    assert 'class="weather"' not in text
    assert "Open-Meteo" not in text
    assert "Open-Meteo" not in page(context, "/self")


def test_weather_heard_too_long_ago_is_not_shown(world):
    conn, context = world
    old = Weather(NOW - KEEP_FOR - timedelta(minutes=1), "rain", 6.0, 10.0, 15.0)
    with conn:
        save_state(conn, "weather", weather_to_json(old), NOW)
    text = page(context, "/details")
    assert "Outside it is" not in text
    assert "Open-Meteo" not in text


def test_the_now_page_shows_what_the_chores_tell_it(world):
    conn, context = world
    chores = Chores(conn, TOWN)
    chores.tend("lamp", NOW - timedelta(hours=40))
    chores.tend("clock", NOW - timedelta(hours=73))
    text = page(context, "/details")
    assert "The lamp&#x27;s oil is getting low." in text
    assert "The clock on the shelf has stopped." in text
    assert "but you are not sure of the time." in text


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
    text = page(context, "/days")
    words = context.words
    # Town time in full, its real moment in the tooltip; then when it was really
    # written, in full.
    when = town_time(words, town.now(), town)
    assert f"<article>{when}" in text
    assert esc(real_when(words, real.now())) in when
    assert f"(written {real_when(words, real.now())})" in text
    assert "Day one, and the lamp is lit." in text
    assert f"Updated {real_when(words, real.now(), seconds=True)}." in text


def test_the_now_page_tells_what_feels_stale_today(world):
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
    text = page(context, "/details")
    assert (
        "After so much tinkering at the workbench yesterday, it feels stale today."
        in text
    )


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
    text = page(context, "/self")
    assert (
        'tinkering <span class="status">12 goes, getting the hang of it, but rusty</span>'
        in text
    )
    aside = day_in_sentence(context.words, day_number(NOW - timedelta(days=2)))
    assert (
        f'whittling <span class="status">not tried yet, set aside since {aside}</span>'
        in text
    )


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
    text = page(context, "/self")
    assert (
        '<ul class="tips"><li>Oil a &lt;spring&gt; first. <span class="status">(hazy)'
        "</span></li><li>Work by the lamp.</li></ul>"
    ) in text


def test_what_it_has_said_about_itself_is_shown_with_what_it_is_about(world):
    conn, context = world
    assert "<li>Nothing settled yet.</li>" in page(context, "/self")
    Settled(conn).revise(
        [
            ProposedStatement(
                "moths <at night>", "I like moths.", "a pale moth circling"
            )
        ],
        DAY,
        NOW,
    )
    text = page(context, "/self")
    since = day_in_sentence(context.words, day_number(NOW))
    assert (
        '<li>I like moths. <span class="status">moths &lt;at night&gt;, since '
        f"{since}</span></li>"
    ) in text


def test_what_it_thinks_and_used_to_think_are_shown(world):
    conn, context = world
    assert "<li>No views yet.</li>" in page(context, "/self")
    views = Views(conn)
    said = {"place:garden": ["I hummed the whole time I fixed the lamp."]}
    names = {"place:garden": "the <garden>"}
    first = ProposedView("place:garden", "The garden hums.", "I hummed the whole time")
    views.revise([first], said, names, reflection_day(NOW), NOW)
    second = ProposedView(
        "place:garden", "The garden is quiet.", "I hummed the whole time", "it rained"
    )
    views.revise([second], said, names, reflection_day(NOW), NOW)
    text = page(context, "/self")
    day = day_in_sentence(context.words, day_number(NOW))
    assert (
        '<li>The garden is quiet. <span class="status">the &lt;garden&gt;, firmness '
        f"0.15, since {day}</span></li>"
    ) in text
    assert (
        "<h3>What it used to think</h3>\n<ul>\n<li>The garden hums. "
        '<span class="status">the &lt;garden&gt;, changed on '
        f"{day}: it rained</span></li>"
    ) in text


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
    text = page(context, "/memories")
    assert (
        "saw a heron &lt;standing&gt; in the reeds "
        '<span class="status">(half remembered as: a heron, once, by the water)</span>'
    ) in text


# --- What was written, translated ---------------------------------------------------


def translate(conn, source, **languages):
    Translations(conn).keep({source: languages}, NOW)


def test_a_thought_in_japanese_shows_its_translation_or_is_marked_english(world):
    conn, context = world
    think(conn, NOW + timedelta(minutes=1), "That loose spring again.")
    translate(
        conn, "That loose spring again.", en="That loose spring again.", ja="mata bane"
    )
    text = page(in_japanese(context), "/details")
    assert '<p class="considered">mata bane</p>' in text
    # Its reason has no translation yet: as it was written, marked as English.
    assert '<span lang="en">I like taking things apart.</span>' in text
    # In English, nothing is marked.
    english = page(context, "/details")
    assert "That loose spring again." in english
    assert 'lang="en">I like' not in english


def test_a_craft_s_own_move_in_a_thought_is_translated_too(world):
    conn, context = world
    think(conn, NOW + timedelta(minutes=1), "Wood.", moves=("practice whittling",))
    translate(
        conn, "practice whittling", en="practice whittling", ja="kezuri o renshuu suru"
    )
    words = in_japanese(context).words
    chose = words.say("thoughts.chose", moves="kezuri o renshuu suru")
    assert esc(chose) in page(in_japanese(context), "/details")


def test_the_details_page_in_japanese_shows_what_it_was_told_at_its_latest_turn(world):
    conn, context = world
    told_at = NOW - timedelta(minutes=5)
    Translations(conn).keep_told(told_at, "It is morning.\n\nYou are home.", "content")
    translate(conn, "It is morning.", en="It is morning.", ja="asa desu.")
    translate(conn, "content", en="content", ja="manzoku")
    japanese = in_japanese(context)
    text = page(japanese, "/details")
    # Line by line: translated, or as it was written, marked as English.
    observation = 'asa desu.\n\n<span lang="en">You are home.</span>'
    assert f'<pre class="observation">{observation}</pre>' in text
    assert '<p class="feelings">manzoku</p>' in text
    when = town_time(japanese.words, told_at, context.clock)
    said = japanese.words.html("details.told_at", when=when)
    assert f'<p class="status">{said}</p>' in text
    # In English, what it is told is live, and no time is given.
    english = page(context, "/details")
    assert "You are home." not in english
    assert 'class="status">As it was told' not in english


def test_the_self_and_days_pages_in_japanese_show_translations(world):
    conn, context = world
    Board(conn).pin(NOW, "wish", "a new spring")
    translate(conn, "a new spring", en="a new spring", ja="atarashii bane")
    translate(conn, "Juniper mends broken things.", ja="Juniper wa naosu.")
    japanese = in_japanese(context)
    assert "atarashii bane" in page(japanese, "/days")
    assert "Juniper wa naosu." in page(japanese, "/self")
    assert '<span lang="en">Juniper fears boredom.</span>' in page(japanese, "/self")
