import sqlite3
from datetime import timedelta

import pytest
from loop_town import (
    AFTERNOON,
    TOWN,
    WHITTLING,
    FakeReflector,
    Plans,
    PracticeWriter,
    Prefer,
    asked,
    crafts_loop,
    feed,
    kept_texts,
    live,
    locked_on,
)

from hearth.loop import Loop
from hearth.mail.people import KEEPER
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.knowhow import KnowHow, ProposedTip
from hearth.resident.practice import RUST_AFTER, Practice
from hearth.town.clock import ManualClock

# --- Crafts -----------------------------------------------------------------------


def test_reflection_can_ask_the_keeper_to_learn_a_craft(conn):
    clock = ManualClock(AFTERNOON)
    _, crafts, reflector = asked(conn, clock)
    [context] = reflector.contexts
    assert context.places["workshop"] == "the workshop"
    assert (context.own_crafts, context.asking) == ([], None)
    waiting = crafts.waiting()
    assert waiting.name == "whittling"
    assert "asked the Keeper if it could learn whittling" in feed(conn, "did")
    [person] = conn.execute(
        "SELECT person FROM memories WHERE text LIKE 'asked the Keeper%'"
    ).fetchone()
    assert person == KEEPER


def test_an_ask_its_day_does_not_bear_out_is_not_made(conn):
    clock = ManualClock(AFTERNOON)
    reflector = FakeReflector()
    reflector.new_craft = WHITTLING
    loop, crafts = crafts_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    assert crafts.waiting() is None
    assert not [text for text in feed(conn, "did") if text.startswith("asked ")]


def test_a_yes_is_heard_and_the_craft_is_practiced_with_a_note_after(conn):
    clock = ManualClock(AFTERNOON)
    writer = PracticeWriter()
    mind = Prefer("practice whittling", "go to the workshop")
    loop, crafts, _ = asked(conn, clock, mind, writer)
    crafts.answer(crafts.waiting().id, True, clock.now())
    live(loop, clock, hours=1)

    noticed = feed(conn, "noticed")
    assert (
        noticed.count("the Keeper said yes: it can learn whittling in the workshop")
        == 1
    )
    assert crafts.untold() == []
    assert "finished practicing whittling" in feed(conn, "did")
    assert "made a note on how the whittling went" in feed(conn, "did")
    [first, *_] = writer.practice
    assert (first.craft, first.doing, first.earlier_notes) == (
        "whittling",
        "practicing whittling",
        [],
    )
    assert crafts.notes("whittling", 1)[0].text == "The spring held this time."
    assert Growth(conn).practice()["whittling"] >= 1


def test_a_no_is_heard_and_nothing_is_added(conn):
    clock = ManualClock(AFTERNOON)
    mind = Prefer("go to the workshop", "sort the jars of parts")
    loop, crafts, _ = asked(conn, clock, mind)
    crafts.answer(crafts.waiting().id, False, clock.now())
    live(loop, clock, hours=1)
    assert "the Keeper said no to learning whittling, for now" in feed(conn, "noticed")
    assert loop.world.state.location == "workshop"
    assert "practice whittling" not in [m.label for m in loop.world.offered_moves()]


def test_tinkering_leaves_a_note_too(conn):
    clock = ManualClock(AFTERNOON)
    writer = PracticeWriter()
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop, crafts = crafts_loop(conn, clock, mind, writer=writer)
    live(loop, clock, hours=1)
    assert [context.craft for context in writer.practice] == ["tinkering"]
    assert crafts.notes("tinkering", 5)[0].text == "The spring held this time."


def test_a_go_hands_back_the_note_it_wrote_or_none(conn):
    clock = ManualClock(AFTERNOON)
    writer = PracticeWriter("  The spring held\nthis time.  ")
    loop, _ = crafts_loop(conn, clock, Prefer("sleep"), writer=writer)
    tinker = next(
        a for a in TOWN.places["workshop"].activities if a.skill == "tinkering"
    )
    note = loop.crafting.practice_go(AFTERNOON, tinker, "workshop", ["Made it."])
    # As it was kept: on one line.
    assert note == "The spring held this time."
    assert writer.practice[0].made == ["Made it."]
    writer.note = ""
    assert loop.crafting.practice_go(AFTERNOON, tinker, "workshop") is None


def test_a_craft_answer_that_fails_partway_is_heard_once(conn, monkeypatch):
    clock = ManualClock(AFTERNOON)
    loop, crafts, _ = asked(conn, clock)
    crafts.answer(crafts.waiting().id, True, clock.now())
    yes = "the Keeper said yes: it can learn whittling in the workshop"
    # What it makes of the yes goes in before marking it told fails.
    locked_on(monkeypatch, Crafts, "told")
    clock.advance(timedelta(minutes=1))
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert len(crafts.untold()) == 1
    assert yes not in feed(conn, "noticed")
    clock.advance(timedelta(minutes=1))
    loop.step()
    assert feed(conn, "noticed").count(yes) == 1
    assert crafts.untold() == []


# --- Levels, rust, and setting crafts aside ---------------------------------------


def test_a_new_level_is_remembered_where_the_go_was_not_where_it_walked_after(
    conn,
):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    for _ in range(2):  # one go short of learning
        practice.go("tinkering", AFTERNOON - timedelta(hours=1))
    mind = Plans("tinker at the workbench", "go home")
    loop = Loop(conn, TOWN, clock, mind, practice=practice)
    loop.world.state.location = "workshop"
    loop.step()  # starts tinkering
    clock.advance(timedelta(minutes=45 + 3))
    loop.step()  # finishes the go, and walks home, all in one catching up
    [place] = conn.execute(
        "SELECT place FROM memories WHERE text = 'began to learn tinkering'"
    ).fetchone()
    assert (place, loop.world.state.location) == ("workshop", "home")


def test_each_go_at_a_craft_counts_toward_its_level(conn):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    mind = Prefer(
        "tinker at the workbench", "go to the workshop", "sort the jars of parts"
    )
    loop = Loop(conn, TOWN, clock, mind, practice=practice)
    live(loop, clock, hours=2)
    standing = practice.standing("tinkering")
    assert standing is not None and standing.goes >= 1
    assert practice.standing("writing") is None


def test_coming_back_after_a_while_the_note_knows_it_was_rusty(conn):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    for go in range(12):
        practice.go("tinkering", AFTERNOON - RUST_AFTER - timedelta(days=2, hours=go))
    writer = PracticeWriter()
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop, _ = crafts_loop(conn, clock, mind, writer=writer, practice=practice)
    live(loop, clock, hours=1)
    [first, *_] = writer.practice
    assert first.away_days == (RUST_AFTER + timedelta(days=2)).days
    assert first.standing.endswith(", but rusty")


def test_a_craft_left_unpracticed_is_set_aside_at_night(conn):
    clock = ManualClock(AFTERNOON)
    crafts = Crafts(conn, TOWN)
    asked_at = AFTERNOON - timedelta(days=20)
    craft = crafts.ask(WHITTLING, ["found a smooth piece of driftwood"], asked_at)
    crafts.answer(craft.id, True, asked_at)
    reflector = FakeReflector()
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        crafts=crafts,
        practice=Practice(conn),
    )
    loop.step()
    assert "set whittling aside for now" in feed(conn, "noticed")
    [context] = reflector.contexts
    assert [c.name for c in context.set_aside] == ["whittling"]
    assert crafts.own() == []


def test_reflection_can_take_a_set_aside_craft_up_again(conn):
    clock = ManualClock(AFTERNOON)
    crafts = Crafts(conn, TOWN)
    asked_at = AFTERNOON - timedelta(days=20)
    craft = crafts.ask(WHITTLING, ["found a smooth piece of driftwood"], asked_at)
    crafts.answer(craft.id, True, asked_at)
    crafts.set_aside_idle(AFTERNOON - timedelta(days=3), lambda name: None)
    reflector = FakeReflector()
    reflector.take_up = "whittling"
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        crafts=crafts,
        practice=Practice(conn),
    )
    loop.step()
    assert "took up whittling again" in feed(conn, "did")
    assert [c.name for c in crafts.own()] == ["whittling"]


def test_reaching_a_new_level_is_noticed_and_kept(conn):
    clock = ManualClock(AFTERNOON)
    practice = Practice(conn)
    for go in range(2):
        practice.go("tinkering", AFTERNOON - timedelta(hours=go + 1))
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop = Loop(conn, TOWN, clock, mind, practice=practice)
    live(loop, clock, hours=1)
    assert "began to learn tinkering" in feed(conn, "noticed")
    assert "began to learn tinkering" in kept_texts(conn)


# --- Know-how ---------------------------------------------------------------------


def test_reflection_is_shown_the_tips_of_crafts_practiced_today_and_adds_one(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    practice, know_how = Practice(conn), KnowHow(conn)
    practice.go("tinkering", yesterday)
    crafts = Crafts(conn, TOWN)
    crafts.add_note(yesterday, "tinkering", "The spring slipped until I oiled it.")
    reflector = FakeReflector()
    reflector.know_how = [
        ProposedTip("tinkering", "Oil a spring before fitting it.", "until I oiled it")
    ]
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        crafts=crafts,
        practice=practice,
        know_how=know_how,
    )
    loop.step()
    [context] = reflector.contexts
    assert list(context.know_how) == ["tinkering"]
    assert [n.text for n in context.practice_notes] == [
        "The spring slipped until I oiled it."
    ]
    assert (
        'worked out something about tinkering: "Oil a spring before fitting it."'
        in (feed(conn, "noticed"))
    )
    assert know_how.described("tinkering") == ["Oil a spring before fitting it."]


def test_a_rusty_return_makes_tips_hazy_and_the_next_go_brings_one_back(conn):
    clock = ManualClock(AFTERNOON)
    practice, know_how = Practice(conn), KnowHow(conn)
    long_ago = AFTERNOON - RUST_AFTER - timedelta(days=1)
    practice.go("tinkering", long_ago)
    know_how.revise(
        [
            ProposedTip(
                "tinkering", "Oil a spring before fitting it.", "until I oiled it"
            ),
            ProposedTip("tinkering", "File an edge slowly.", "Filing the edge slowly"),
        ],
        ["until I oiled it first", "Filing the edge slowly gave"],
        long_ago,
    )
    writer = PracticeWriter()
    mind = Prefer("tinker at the workbench", "go to the workshop")
    loop, _ = crafts_loop(
        conn, clock, mind, writer=writer, practice=practice, know_how=know_how
    )
    live(loop, clock, hours=0.9)
    [first, *_] = writer.practice
    assert first.know_how == [
        "Oil a spring before fitting it. (hazy)",
        "File an edge slowly. (hazy)",
    ]
    live(loop, clock, hours=0.9)
    assert [tip.hazy for tip in know_how.tips("tinkering")] == [False, True]
