import sqlite3
from datetime import date, datetime, timedelta

import pytest

from hearth import storage
from hearth.resident import views as views_module
from hearth.resident.views import (
    CHANGED_SHARE,
    FIRST_FIRMNESS,
    HOLDS_UP_SHARE,
    LAPSES_AFTER,
    LAPSES_UNDER,
    ON_MIND_WITHIN,
    UNTHOUGHT_AFTER,
    VIEWS_A_NIGHT,
    WEAKENS_BY,
    ProposedView,
    Subject,
    Views,
    on_its_mind,
)

DAY = date(2026, 11, 27)
NIGHT = datetime(2026, 11, 27, 23).astimezone()
STREAM = Subject("place:stream", "place", "the path by the stream")
TINKERING = Subject("craft:tinkering", "craft", "tinkering")
CLOCKS = Subject("interest:3", "interest", "old clocks")
SOMEONE = Subject("place:nowhere", "place", "someone")
SAID = {"place:stream": ["The stream was loud and cold today."]}
NAMES = {"place:stream": "the path by the stream"}
LOUD = ProposedView(
    "place:stream", "The stream is loudest when I am sad.", "loud and cold"
)


@pytest.fixture
def views(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Views(conn)
    conn.close()


# --- On its mind --------------------------------------------------------------------


def test_what_its_own_words_name_is_on_its_mind_with_the_first_sentence_naming_it():
    texts = [
        "I woke early. The stream was loud today! I sat by the stream again.",
        "Dear Keeper, I found an old clock in the shed.",
    ]
    said = on_its_mind([STREAM, TINKERING, CLOCKS, SOMEONE], texts)
    assert said == {
        "place:stream": "The stream was loud today!",
        "interest:3": "Dear Keeper, I found an old clock in the shed.",
    }


def test_a_note_after_practicing_puts_its_craft_on_its_mind():
    said = on_its_mind([TINKERING], [], [("tinkering", "The spring slipped. Oil it.")])
    assert said == {"craft:tinkering": "The spring slipped."}


def test_what_was_on_its_mind_lately_comes_latest_first_within_the_week(views):
    views.note_on_mind(DAY - ON_MIND_WITHIN, {"place:stream": "too long ago"})
    views.note_on_mind(DAY - timedelta(days=3), {"place:stream": "earlier"})
    views.note_on_mind(DAY - timedelta(days=1), {"interest:3": "not today"})
    views.note_on_mind(DAY, {"place:stream": "today"})
    assert views.lately(DAY) == {
        "place:stream": [(DAY, "today"), (DAY - timedelta(days=3), "earlier")]
    }
    assert views.on_mind_on(DAY) == {"place:stream"}


# --- Forming and changing views ------------------------------------------------------


def test_a_view_quoting_what_it_said_is_formed_at_first_firmness(views):
    changes = views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    [view] = views.current()
    assert changes.formed == (view,)
    assert (view.name, view.text, view.firmness) == (
        "the path by the stream",
        LOUD.text,
        FIRST_FIRMNESS,
    )
    assert view.held_on == DAY


@pytest.mark.parametrize(
    "item",
    [
        ProposedView("place:stream", "It is loud.", "the stream is quiet"),
        ProposedView("place:garden", "It is green.", "loud and cold"),
        ProposedView("place:stream", "x" * 201, "loud and cold"),
    ],
)
def test_a_view_needs_a_shown_subject_and_a_quote_of_what_it_said(views, item):
    assert views.revise([item], SAID, NAMES, DAY, NIGHT).formed == ()


def test_only_a_few_views_are_formed_a_night(views):
    said = {f"place:{n}": ["The stream was loud and cold today."] for n in range(5)}
    names = {key: key for key in said}
    proposed = [ProposedView(key, "Loud.", "loud and cold") for key in said]
    assert len(views.revise(proposed, said, names, DAY, NIGHT).formed) == VIEWS_A_NIGHT


def test_changing_its_mind_needs_a_why_and_keeps_the_old_view(views):
    views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    calm = ProposedView("place:stream", "The stream calms me.", "loud and cold")
    assert views.revise([calm], SAID, NAMES, DAY, NIGHT).changed == ()
    calm = ProposedView(
        "place:stream", "The stream calms me.", "loud and cold", "it soothed me"
    )
    [(old, new)] = views.revise([calm], SAID, NAMES, DAY, NIGHT).changed
    assert old.text == LOUD.text
    assert views.current() == [new]
    assert new.firmness == pytest.approx(FIRST_FIRMNESS * CHANGED_SHARE)
    [former] = views.former(5)
    assert (former.text, former.ended, former.why) == (
        LOUD.text,
        "changed",
        "it soothed me",
    )


def test_a_view_changed_after_a_week_unthought_is_not_let_go_the_same_night(views):
    views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    later = DAY + timedelta(days=8)  # past a week unthought, it has weakened
    calm = ProposedView(
        "place:stream", "The stream calms me.", "loud and cold", "it soothed me"
    )
    [(_, new)] = views.revise([calm], SAID, NAMES, later, NIGHT).changed
    assert new.firmness == LAPSES_UNDER  # half the old would have been under it
    assert views.fade(later, NIGHT) == []
    assert views.current() == [new]


def test_saying_the_same_again_is_no_change_of_mind(views):
    views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    again = ProposedView(LOUD.subject, LOUD.text, LOUD.evidence, "still true")
    assert views.revise([again], SAID, NAMES, DAY, NIGHT).changed == ()


# --- Firmness -----------------------------------------------------------------------


def test_a_view_holds_up_each_day_its_subject_is_on_its_mind(views):
    views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    views.note_on_mind(DAY, {"place:stream": "loud"})
    assert views.hold(DAY) == []
    tomorrow = DAY + timedelta(days=1)
    views.note_on_mind(tomorrow, {"place:stream": "loud again"})
    [held] = views.hold(tomorrow)
    [view] = views.current()
    assert held.id == view.id
    firmer = FIRST_FIRMNESS + (1 - FIRST_FIRMNESS) * HOLDS_UP_SHARE
    assert view.firmness == pytest.approx(firmer)
    assert view.held_on == tomorrow
    assert views.hold(tomorrow + timedelta(days=1)) == []


def test_an_unthought_view_weakens_after_a_week_and_lapses(views):
    views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    [view] = views.current()
    assert view.firmness_on(DAY + UNTHOUGHT_AFTER) == FIRST_FIRMNESS
    later = DAY + UNTHOUGHT_AFTER + timedelta(days=2)
    assert view.firmness_on(later) == pytest.approx(
        FIRST_FIRMNESS * (1 - WEAKENS_BY) ** 2
    )
    assert view.firmly(DAY) == "you are starting to think so"
    assert views.fade(later, NIGHT) == []
    weak = DAY + UNTHOUGHT_AFTER + timedelta(days=7)
    assert views.fade(weak, NIGHT) == [view]
    assert views.current() == []
    [former] = views.former(5)
    assert (former.ended, former.why) == ("lapsed", None)


def locked(*_, **__):
    raise sqlite3.OperationalError("database is locked")


def fails_on_the_last(views, column):
    """Make writing `column` of the last current view fail, as a locked database
    would, after the ones before it were written."""
    last = views.current()[-1].id
    views.conn.execute(
        f"CREATE TEMP TRIGGER fails BEFORE UPDATE OF {column} ON views "
        f"WHEN NEW.id = {last} BEGIN SELECT RAISE(ABORT, 'database is locked'); END"
    )


TINKER_SAID = {**SAID, "craft:tinkering": ["Tinkering went well today."]}
TINKER_NAMES = {**NAMES, "craft:tinkering": "tinkering"}
TINKER = ProposedView("craft:tinkering", "Tinkering suits me.", "tinkering went well")


def test_a_change_of_mind_that_fails_partway_changes_nothing(views, monkeypatch):
    views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    calm = ProposedView(
        "place:stream", "The stream calms me.", "loud and cold", "it soothed me"
    )
    # The old view is ended before the new one fails to go in.
    monkeypatch.setattr(Views, "_add", locked)
    with pytest.raises(sqlite3.OperationalError):
        views.revise([calm], SAID, NAMES, DAY, NIGHT)
    assert [view.text for view in views.current()] == [LOUD.text]
    assert views.former(5) == []


def test_views_hold_up_all_at_once_or_not_at_all(views):
    views.revise([LOUD, TINKER], TINKER_SAID, TINKER_NAMES, DAY, NIGHT)
    tomorrow = DAY + timedelta(days=1)
    views.note_on_mind(tomorrow, {"place:stream": "loud", "craft:tinkering": "fun"})
    before = views.current()
    assert len(before) == 2
    fails_on_the_last(views, "firmness")
    with pytest.raises(sqlite3.DatabaseError):
        views.hold(tomorrow)
    assert views.current() == before


def test_views_lapse_all_at_once_or_not_at_all(views):
    views.revise([LOUD, TINKER], TINKER_SAID, TINKER_NAMES, DAY, NIGHT)
    before = views.current()
    assert len(before) == 2
    fails_on_the_last(views, "ended")
    with pytest.raises(sqlite3.DatabaseError):
        views.fade(DAY + LAPSES_AFTER, NIGHT)
    assert views.current() == before
    assert views.former(5) == []


def test_even_a_firm_view_lapses_after_weeks_unthought(views, monkeypatch):
    monkeypatch.setattr(views_module, "WEAKENS_BY", 0.0)
    views.revise([LOUD], SAID, NAMES, DAY, NIGHT)
    views.conn.execute("UPDATE views SET firmness = 1.0")
    [view] = views.current()
    assert view.firmly(DAY) == "you are sure of it"
    assert views.fade(DAY + LAPSES_AFTER - timedelta(days=1), NIGHT) == []
    assert len(views.fade(DAY + LAPSES_AFTER, NIGHT)) == 1
