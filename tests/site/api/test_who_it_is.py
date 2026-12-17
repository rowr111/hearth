"""The Who it is page's data (see api.who_it_is): what is on its mind, its character
sheet, how it changed, what it has decided, said and thinks, what it is into, its
practice, and, for the owner alone, what the day costs."""

import json
from dataclasses import replace
from datetime import date, datetime, timedelta

from api_town import (
    DAY,
    JUNIPER_IN_JAPANESE,
    NOW,
    PRICES,
    RESIDENT,
    SMALL,
    TOWN,
    in_japanese,
    translate,
)

from hearth.mail.people import People
from hearth.remembering.nights import Nights
from hearth.resident.beliefs import Beliefs, ProposedBelief
from hearth.resident.character import (
    UNSUPPORTED_FOR,
    Character,
    LetGo,
    ProposedLine,
)
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.growth import Growth, Snapshot
from hearth.resident.interests import (
    FADING_AFTER,
    HOBBY_NIGHTS,
    HOBBY_WITHIN,
    MASTERED_SLOWER,
    MASTERED_WORKS,
    Interests,
    ProposedInterest,
)
from hearth.resident.knowhow import KnowHow, ProposedTip
from hearth.resident.practice import Practice
from hearth.resident.settled import ProposedStatement, Settled
from hearth.resident.threads import ProposedThread, Threads
from hearth.resident.views import ProposedView, Views
from hearth.site.api.who_it_is import who_it_is
from hearth.site.context import Viewer
from hearth.site.when import day_in_sentence, day_label
from hearth.thinking.budget import Budget, Usage
from hearth.town.clock import ManualClock, day_number, day_of, reflection_day


def test_the_character_sheet_shows_yours_beside_its_own(world):
    conn, context = world
    Character(conn, RESIDENT).revise(
        [ProposedLine("I hum when I am busy.", "hummed the whole time")], [], DAY, NOW
    )
    sheet = who_it_is(context)["sheet"]
    assert sheet["count"] == "2 written, 1 added by Juniper"
    assert sheet["written"]["items"] == [
        {
            "said": {"text": "Juniper mends broken things."},
            "locked": "locked",
            "first": None,
        },
        {"said": {"text": "Juniper fears boredom."}, "locked": None, "first": None},
    ]
    since = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    assert sheet["own"]["items"] == [
        {
            "said": {"text": "I hum when I am busy."},
            "evidence": f'"hummed the whole time": borne out on 1 night, since {since}',
        }
    ]


def test_the_sheet_in_japanese_shows_translations_or_marks_english(world):
    conn, context = world
    translate(conn, "Juniper mends broken things.", ja="Juniper wa naosu.")
    lines = who_it_is(in_japanese(context))["sheet"]["written"]["items"]
    assert [line["said"] for line in lines] == [
        {"text": "Juniper wa naosu."},
        {"text": "Juniper fears boredom.", "lang": "en"},
    ]


def test_a_line_of_yours_it_reworded_shows_how_it_was_first_written(world):
    conn, context = world
    character = Character(conn, RESIDENT)
    _, boredom = character.owners_lines()
    words = "Juniper fears boredom, most of all on rainy days."
    reworded = ProposedLine(words, "hummed the whole time", boredom.id)
    character.revise([reworded], [], DAY, NOW)
    [_, line] = who_it_is(context)["sheet"]["written"]["items"]
    assert line == {
        "said": {"text": words},
        "locked": None,
        "first": 'As you first wrote it: "Juniper fears boredom."',
    }
    anyone = replace(context, viewer=Viewer(person=None))
    [_, seen] = who_it_is(anyone)["sheet"]["written"]["items"]
    assert seen["first"] == 'As the Keeper first wrote it: "Juniper fears boredom."'


def test_a_line_of_yours_it_let_go_of_shows_in_how_it_changed(world):
    conn, context = world
    character = Character(conn, RESIDENT)
    _, boredom = character.owners_lines()
    character.revise([], [LetGo(boredom.id, "a pale moth circling")], DAY, NOW)
    shown = who_it_is(context)
    [line] = shown["sheet"]["written"]["items"]
    assert line["said"] == {"text": "Juniper mends broken things."}
    # Only its letting go: writing the owner's lines in was no change of its.
    [change] = shown["changes"]["items"]
    assert (change["kind"], change["said"]) == (
        "let go",
        {"text": "Juniper fears boredom."},
    )
    why = 'which "a pale moth circling" showed no longer fit'
    assert change["detail"] == f"a line you wrote, {why}"
    [seen] = who_it_is(replace(context, viewer=Viewer(person=None)))["changes"]["items"]
    assert seen["detail"] == f"a line the Keeper wrote, {why}"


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
    character.revise([], [LetGo(hum.id)], DAY, NOW - timedelta(days=38))  # let go of
    assert character.drop_unsupported(NOW) == [moths]  # nothing bore it out
    growth = Growth(conn)
    nap = next(a for a in TOWN.places["home"].activities if a.label == "take a nap")
    for _ in range(3):
        growth.record(NOW, nap, Snapshot(nap.label, NOW, 0.4, {}), 0.6, {}, 0.4)
    Beliefs(conn).replace([ProposedBelief("Naps restore me.", nap.label, "lifts")], NOW)

    shown = who_it_is(context)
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


def test_on_its_mind_shows_open_threads_and_tomorrow_s_notes_stand_apart(world):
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
    # Until it leaves itself notes, there are none to show.
    assert who_it_is(context)["notes"] is None
    Nights(conn).record(
        NOW.date() - timedelta(days=1), NOW, "A good day.", ("Oil the hinge.",)
    )
    shown = who_it_is(context)
    since = day_in_sentence(context.words, day_of(date(2026, 11, 26)))
    assert shown["mind"]["items"] == [
        {
            "text": "tell the Keeper about the lamp (a promise to the Keeper)",
            "since": f"since {since}",
        }
    ]
    assert shown["notes"] == {
        "heading": "Juniper's notes for tomorrow",
        "items": [{"text": "Oil the hinge."}],
    }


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
    [thread] = who_it_is(context)["mind"]["items"]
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
    into = who_it_is(context)["into"]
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
    into = who_it_is(context)["into"]
    stages = {item["said"]["text"]: item["stage"] for item in into["items"]}
    assert stages["lamps"] == "fading, too tired to keep it up"


def test_mastered_interests_say_so_fading_or_let_go(world):
    conn, context = world
    interests = Interests(conn)
    day = reflection_day(NOW)

    def master(name, last):
        """Feed `name` each night until it is a hobby on `last`, and master it."""
        for back in range(HOBBY_NIGHTS - 1, -1, -1):
            night = last - timedelta(days=back)
            held = {i.name: i.id for i in interests.active(night)}
            proposed = ProposedInterest(name, "a pale moth circling", held.get(name))
            at = datetime.combine(night, datetime.min.time()).astimezone()
            interests.revise([proposed], [], DAY, night, at)
        interests.master(last, NOW, lambda interest: MASTERED_WORKS)

    master("moths", day - FADING_AFTER * MASTERED_SLOWER - timedelta(days=1))
    master("kites", day - timedelta(days=1))
    interests.seed(["the moon"], NOW - timedelta(days=70))
    conn.execute("UPDATE interests SET mastered_at = formed_at WHERE name = 'the moon'")
    assert [i.name for i in interests.fade(day, NOW).dropped] == ["the moon"]
    into = who_it_is(context)["into"]
    stages = {item["said"]["text"]: item["stage"] for item in into["items"]}
    assert stages == {"moths": "mastered, fading", "kites": "mastered"}
    until = day_in_sentence(context.words, day_of(date(2026, 11, 27)))
    assert into["former"] == f"Used to be into: the moon (mastered, until {until})"


def test_practice_and_today_s_spending(world):
    conn, context = world
    practice = Practice(conn)
    for hours in (2, 1):
        practice.go("tinkering", NOW - timedelta(hours=hours))
    Budget(conn, ManualClock(NOW), 3.0, PRICES).record(
        SMALL, Usage(input_tokens=1_000_000, output_tokens=0)
    )
    shown = who_it_is(context)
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
    spending = who_it_is(context)["spending"]
    assert spending["translating"] == (
        "Translating the pages: $0.05 of at most $0.30 today."
    )
    assert spending["spent"] == "$0.05 of $3.00 so far today, over 1 call."
    japanese = in_japanese(context)
    said = japanese.words.say("self.translating", spent="$0.05", ceiling="$0.30")
    assert who_it_is(japanese)["spending"]["translating"] == said


def test_the_sheet_count_and_spending_in_japanese(world):
    _, context = world
    japanese = in_japanese(context)
    words = japanese.words
    shown = who_it_is(japanese)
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
    practice = who_it_is(context)["practice"]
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
    practice = who_it_is(context)["practice"]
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
        for item in who_it_is(context)["practice"]["items"]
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
    [tinkering] = who_it_is(context)["practice"]["items"]
    assert tinkering["tips"] == [
        {"said": {"text": "Oil a <spring> first."}, "hazy": "(hazy)"},
        {"said": {"text": "Work by the lamp."}, "hazy": None},
    ]


def test_what_it_has_said_about_itself_is_shown_with_what_it_is_about(world):
    conn, context = world
    settled = who_it_is(context)["settled"]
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
    assert who_it_is(context)["settled"]["items"] == [
        {
            "said": {"text": "I like moths."},
            "status": f"moths <at night>, since {since}",
        }
    ]


def test_what_it_thinks_and_used_to_think_are_shown(world):
    conn, context = world
    thinks = who_it_is(context)["thinks"]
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
    thinks = who_it_is(context)["thinks"]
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
    visitor = replace(owner, viewer=Viewer(person=None))
    shown = who_it_is(visitor)
    assert shown["sheet"]["own"]["nothing"] == (
        "Nothing yet: Juniper is still who the Keeper wrote."
    )
    assert shown["spending"] is None
    assert "so far today" not in json.dumps(shown)
    shown = who_it_is(owner)
    assert shown["sheet"]["own"]["nothing"] == (
        "Nothing yet: Juniper is still who you wrote."
    )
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
    visitor = replace(owner, viewer=Viewer(person=None))
    assert who_it_is(visitor)["practice"]["asking"] == [
        "Asking the Keeper if it can learn ",
        {"said": {"text": "whittling"}},
        ".",
    ]
    assert "/note" not in json.dumps(who_it_is(visitor))
    assert {"link": {"href": "/note", "text": "answer on the note page"}} in (
        who_it_is(owner)["practice"]["asking"]
    )
