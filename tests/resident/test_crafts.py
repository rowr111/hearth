from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.resident.crafts import (
    ASK_AGAIN_AFTER,
    MAX_NOTE_CHARS,
    MAX_OWN_CRAFTS,
    PRACTICE_EASES,
    PRACTICE_MINUTES,
    SET_ASIDE_AFTER,
    Craft,
    Crafts,
    ProposedCraft,
    practice_activity,
)
from hearth.town.clock import ManualClock, TownClock
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
NOW = datetime(2026, 11, 28, 23, 0).astimezone()
DAY_TEXTS = [
    "I watched a pale moth circling the lamp for ages.",
    "the old clock in the workshop chimed twice",
    "I found a smooth piece of driftwood by the stream.",
]


@pytest.fixture
def crafts(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Crafts(conn, TOWN)
    conn.close()


def proposed(
    name="whittling", place="workshop", evidence="a smooth piece of driftwood"
):
    return ProposedCraft(name, place, "I want to shape the driftwood I find.", evidence)


def given(crafts, name, at=NOW):
    """Ask for a craft and say yes to it."""
    craft = crafts.ask(proposed(name), DAY_TEXTS, at)
    assert craft is not None
    return crafts.answer(craft.id, True, at)


# --- Asking -----------------------------------------------------------------------


def test_an_ask_that_passes_every_check_waits_for_an_answer(crafts):
    craft = crafts.ask(proposed("  Whittling "), DAY_TEXTS, NOW)
    assert (craft.name, craft.place, craft.answer) == ("whittling", "workshop", None)
    assert crafts.waiting() == craft
    assert crafts.own() == []
    assert crafts.activities_at("workshop") == ()


@pytest.mark.parametrize(
    "ask",
    [
        proposed(place="the moon"),
        proposed(name="whittling 2"),
        proposed(name="carving little wooden birds"),
        proposed(name="x" * 31),
        proposed(name="whittling!"),
        proposed(name=""),
        proposed(evidence="driftwood"),
        proposed(evidence="a smooth piece of glass"),
        proposed(name="tinkering"),
        ProposedCraft("whittling", "workshop", "  ", "a smooth piece of driftwood"),
        ProposedCraft(
            "whittling", "workshop", "x" * 301, "a smooth piece of driftwood"
        ),
    ],
)
def test_an_ask_that_fails_a_check_is_not_taken(crafts, ask):
    assert crafts.ask(ask, DAY_TEXTS, NOW) is None
    assert crafts.waiting() is None


def test_only_one_ask_waits_at_a_time(crafts):
    first = crafts.ask(proposed("whittling"), DAY_TEXTS, NOW)
    assert crafts.ask(proposed("weaving"), DAY_TEXTS, NOW) is None
    assert crafts.waiting() == first


def test_it_cannot_ask_for_a_craft_it_already_has(crafts):
    given(crafts, "whittling")
    assert crafts.ask(proposed("whittling"), DAY_TEXTS, NOW) is None


def test_it_has_at_most_so_many_crafts_of_its_own(crafts):
    names = ["whittling", "weaving", "knot tying", "pressing flowers"]
    for name in names[:MAX_OWN_CRAFTS]:
        given(crafts, name)
    assert crafts.ask(proposed(names[MAX_OWN_CRAFTS]), DAY_TEXTS, NOW) is None
    assert [craft.name for craft in crafts.own()] == names[:MAX_OWN_CRAFTS]


def test_after_a_no_it_waits_a_while_before_asking_again(crafts):
    craft = crafts.ask(proposed(), DAY_TEXTS, NOW)
    crafts.answer(craft.id, False, NOW)
    soon = NOW + ASK_AGAIN_AFTER - timedelta(minutes=1)
    assert crafts.ask(proposed(), DAY_TEXTS, soon) is None
    later = NOW + ASK_AGAIN_AFTER
    assert crafts.ask(proposed(), DAY_TEXTS, later) is not None


def test_a_no_to_one_craft_does_not_hold_back_another(crafts):
    craft = crafts.ask(proposed("whittling"), DAY_TEXTS, NOW)
    crafts.answer(craft.id, False, NOW)
    assert crafts.ask(proposed("weaving"), DAY_TEXTS, NOW) is not None


# --- Answering ----------------------------------------------------------------------


def test_a_yes_makes_it_a_craft_of_its_own_practiced_at_its_place(crafts):
    craft = crafts.ask(proposed(), DAY_TEXTS, NOW)
    later = NOW + timedelta(hours=2)
    answered = crafts.answer(craft.id, True, later)
    assert (answered.answer, answered.answered_at) == ("yes", later)
    assert crafts.waiting() is None
    assert crafts.own() == [answered]
    [activity] = crafts.activities_at("workshop")
    assert activity == practice_activity(answered)
    assert crafts.activities_at("garden") == ()


def test_a_no_adds_nothing(crafts):
    craft = crafts.ask(proposed(), DAY_TEXTS, NOW)
    answered = crafts.answer(craft.id, False, NOW)
    assert answered.answer == "no"
    assert crafts.own() == []
    assert crafts.activities_at("workshop") == ()


def test_only_the_waiting_ask_can_be_answered_and_only_once(crafts):
    craft = crafts.ask(proposed(), DAY_TEXTS, NOW)
    assert crafts.answer(craft.id + 1, True, NOW) is None
    assert crafts.answer(craft.id, True, NOW) is not None
    assert crafts.answer(craft.id, False, NOW) is None
    assert crafts.own()[0].answer == "yes"


def test_an_answer_saved_meanwhile_is_never_overwritten(crafts):
    craft = crafts.ask(proposed(), DAY_TEXTS, NOW)
    seen_waiting = crafts.waiting()
    crafts.answer(craft.id, True, NOW)  # a first submit
    # A second submit that saw the ask still waiting, a moment before.
    crafts.waiting = lambda: seen_waiting
    assert crafts.answer(craft.id, False, NOW) is None
    assert crafts.own()[0].answer == "yes"


def test_it_hears_each_answer_once(crafts):
    craft = crafts.ask(proposed(), DAY_TEXTS, NOW)
    assert crafts.untold() == []
    answered = crafts.answer(craft.id, True, NOW)
    assert crafts.untold() == [answered]
    crafts.told(answered, NOW)
    assert crafts.untold() == []


def test_a_craft_of_its_own_is_practiced_from_one_template():
    craft = Craft(1, "whittling", "workshop", "why", "a quote", NOW, "yes", NOW)
    activity = practice_activity(craft)
    assert (activity.label, activity.doing, activity.skill) == (
        "practice whittling",
        "practicing whittling",
        "whittling",
    )
    assert activity.minutes == PRACTICE_MINUTES
    assert activity.satisfies == PRACTICE_EASES
    assert activity.writes is None


# --- Practice notes -----------------------------------------------------------------


def test_notes_are_kept_per_craft_latest_last(crafts):
    for minutes, text in enumerate(["first go", "second go", "third go"]):
        crafts.add_note(NOW + timedelta(minutes=minutes), "tinkering", text)
    crafts.add_note(NOW, "whittling", "a whittling note")
    assert [note.text for note in crafts.notes("tinkering", 2)] == [
        "second go",
        "third go",
    ]
    assert [note.text for note in crafts.notes("whittling", 5)] == ["a whittling note"]


def test_a_note_is_tidied_and_must_be_a_sensible_length(crafts):
    note = crafts.add_note(NOW, "tinkering", "  the spring   held  ")
    assert note.text == "the spring held"
    assert crafts.add_note(NOW, "tinkering", "   ") is None
    assert crafts.add_note(NOW, "tinkering", "x" * (MAX_NOTE_CHARS + 1)) is None
    assert len(crafts.notes("tinkering", 5)) == 1


def test_a_note_too_long_is_kept_up_to_its_last_whole_sentence(crafts):
    sentence = "Took the music box apart on the bench and found the comb bent. "
    # Four fit, the fifth would not.
    assert len(sentence * 4) - 1 <= MAX_NOTE_CHARS < len(sentence * 5) - 1
    note = crafts.add_note(NOW, "tinkering", sentence * 6)
    assert note.text == (sentence * 4).strip()
    assert [n.text for n in crafts.notes("tinkering", 5)] == [note.text]


def test_notes_between_two_times(crafts):
    crafts.add_note(NOW - timedelta(days=1), "tinkering", "yesterday")
    crafts.add_note(NOW, "tinkering", "today")
    crafts.add_note(NOW + timedelta(hours=1), "whittling", "later")
    notes = crafts.notes_between(NOW - timedelta(hours=1), NOW + timedelta(hours=1))
    assert [note.text for note in notes] == ["today"]


def test_after_a_no_it_waits_a_real_week_however_fast_the_town_runs(tmp_path):
    conn = storage.connect(tmp_path / "town.sqlite3")
    real = ManualClock(NOW)
    town = TownClock.carry_on(real, 4)
    crafts = Crafts(conn, TOWN, real_time=town.real_of)
    craft = crafts.ask(proposed(), DAY_TEXTS, town.now())
    crafts.answer(craft.id, False, town.now())
    real.advance(timedelta(days=2))  # eight town days
    assert crafts.ask(proposed(), DAY_TEXTS, town.now()) is None
    real.advance(ASK_AGAIN_AFTER)
    assert crafts.ask(proposed(), DAY_TEXTS, town.now()) is not None
    conn.close()


# --- Setting aside and taking up ------------------------------------------------------


def test_a_craft_left_unpracticed_is_set_aside_and_frees_its_place(crafts):
    whittling = given(crafts, "whittling")
    weaving = given(crafts, "weaving")
    later = NOW + SET_ASIDE_AFTER

    def last_go(name):
        return later - timedelta(days=1) if name == "weaving" else None

    [aside] = crafts.set_aside_idle(later, last_go)
    assert (aside.name, aside.set_aside_at) == ("whittling", later)
    assert [c.name for c in crafts.own()] == ["weaving"]
    assert [c.name for c in crafts.set_aside()] == ["whittling"]
    assert crafts.activities_at(whittling.place) == (practice_activity(weaving),)
    assert crafts.set_aside_idle(later, last_go) == []


def test_a_set_aside_craft_is_not_asked_for_again_but_can_be_taken_up(crafts):
    given(crafts, "whittling")
    crafts.set_aside_idle(NOW + SET_ASIDE_AFTER, lambda name: None)
    assert crafts.ask(proposed("whittling"), DAY_TEXTS, NOW + SET_ASIDE_AFTER) is None
    back = NOW + SET_ASIDE_AFTER + timedelta(days=3)
    taken = crafts.take_up("whittling", back)
    assert (taken.name, taken.set_aside_at, taken.taken_up_at) == (
        "whittling",
        None,
        back,
    )
    assert [c.name for c in crafts.own()] == ["whittling"]
    assert crafts.take_up("whittling", back) is None  # not set aside any more
    assert crafts.take_up("weaving", back) is None


def test_a_craft_taken_up_again_has_a_while_before_it_is_set_aside_again(crafts):
    given(crafts, "whittling")
    crafts.set_aside_idle(NOW + SET_ASIDE_AFTER, lambda name: None)
    back = NOW + SET_ASIDE_AFTER + timedelta(days=3)
    crafts.take_up("whittling", back)
    # No go at it since long before it was set aside, yet the next night is too soon.
    assert crafts.set_aside_idle(back + timedelta(days=1), lambda name: NOW) == []
    [aside] = crafts.set_aside_idle(back + SET_ASIDE_AFTER, lambda name: NOW)
    assert aside.name == "whittling"


def test_a_craft_is_only_taken_up_when_there_is_room(crafts):
    given(crafts, "whittling")
    crafts.set_aside_idle(NOW + SET_ASIDE_AFTER, lambda name: None)
    for name in ("weaving", "knot tying", "pressing flowers")[:MAX_OWN_CRAFTS]:
        given(crafts, name, NOW + SET_ASIDE_AFTER)
    assert crafts.take_up("whittling", NOW + SET_ASIDE_AFTER) is None
    assert [c.name for c in crafts.set_aside()] == ["whittling"]
