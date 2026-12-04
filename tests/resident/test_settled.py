import sqlite3
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.resident import settled as settled_module
from hearth.resident.settled import (
    MAX_ABOUT_CHARS,
    MAX_STATEMENT_CHARS,
    SETTLED_A_NIGHT,
    ProposedStatement,
    Settled,
)

NIGHT = datetime(2026, 11, 27, 23).astimezone()
OWN_WORDS = [
    "Dear Keeper, my favorite color is blue, like the kingfisher.",
    "I never get my paws wet if I can help it.",
    "I have named the marble Moonstone, because it glows.",
    "Gears are my favorite thing to mend, and gears never bore me.",
]
BLUE = ProposedStatement(
    "favorite color", "My favorite color is blue.", "my favorite color is blue"
)
PAWS = ProposedStatement("wet paws", "I keep my paws dry.", "I never get my paws wet")
MARBLE = ProposedStatement(
    "the marble", "I call the marble Moonstone.", "named the marble Moonstone"
)


@pytest.fixture
def settled(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Settled(conn, names=("Juniper", "the Keeper"))
    conn.close()


def test_what_its_own_words_show_is_settled(settled):
    changes = settled.revise([BLUE], OWN_WORDS, NIGHT)
    [statement] = settled.held()
    assert changes.added == (statement,)
    assert (statement.about, statement.text) == ("favorite color", BLUE.text)
    assert statement.said_at == NIGHT


def test_nothing_is_settled_without_a_quote_from_its_own_words(settled):
    told = ProposedStatement(
        "favorite color", "My favorite color is green.", "your favorite color is green"
    )
    assert settled.revise([told], OWN_WORDS, NIGHT).added == ()
    assert settled.held() == []


@pytest.mark.parametrize(
    "item",
    [
        ProposedStatement("x" * (MAX_ABOUT_CHARS + 1), BLUE.text, BLUE.evidence),
        ProposedStatement(BLUE.about, "x" * (MAX_STATEMENT_CHARS + 1), BLUE.evidence),
        ProposedStatement("the", BLUE.text, BLUE.evidence),
        ProposedStatement("   ", BLUE.text, BLUE.evidence),
    ],
)
def test_a_statement_needs_sensible_words(settled, item):
    assert settled.revise([item], OWN_WORDS, NIGHT).added == ()


def test_saying_something_new_about_the_same_thing_replaces_it(settled):
    settled.revise([BLUE], OWN_WORDS, NIGHT)
    later = NIGHT + timedelta(days=2)
    green = ProposedStatement(
        "Favorite colors", "My favorite color is green now.", "my favorite is green"
    )
    changes = settled.revise(
        [green], ["I think my favorite is green these days."], later
    )
    [(old, new)] = changes.replaced
    assert old.text == BLUE.text
    assert settled.held() == [new]
    assert new.text == "My favorite color is green now."
    [row] = settled.conn.execute(
        "SELECT replaced_at FROM settled WHERE id = ?", (old.id,)
    ).fetchall()
    assert row["replaced_at"] is not None


def test_a_replacement_that_fails_partway_changes_nothing(settled, monkeypatch):
    settled.revise([BLUE], OWN_WORDS, NIGHT)
    before = settled.held()
    green = ProposedStatement(
        "Favorite colors", "My favorite color is green now.", "my favorite is green"
    )

    def locked(*_, **__):
        raise sqlite3.OperationalError("database is locked")

    # The new statement goes in before the old one fails to be replaced.
    monkeypatch.setattr(Settled, "_replace", locked)
    with pytest.raises(sqlite3.OperationalError):
        settled.revise(
            [green],
            ["I think my favorite is green these days."],
            NIGHT + timedelta(days=2),
        )
    assert settled.held() == before
    assert settled.conn.execute("SELECT count(*) FROM settled").fetchone()[0] == 1


def test_saying_the_same_again_changes_nothing(settled):
    settled.revise([BLUE], OWN_WORDS, NIGHT)
    again = settled.revise([BLUE], OWN_WORDS, NIGHT + timedelta(days=1))
    assert (again.added, again.replaced) == ((), ())
    assert len(settled.held()) == 1


def test_only_a_few_are_settled_a_night(settled):
    gears = ProposedStatement(
        "mending gears", "Gears are what I like to mend.", "Gears are my favorite thing"
    )
    changes = settled.revise([BLUE, PAWS, MARBLE, gears], OWN_WORDS, NIGHT)
    assert len(changes.added) == SETTLED_A_NIGHT
    assert gears.text not in [s.text for s in settled.held()]


def test_no_one_idea_fills_the_list(settled):
    evidence = "gears never bore me"
    gears = [
        ProposedStatement(f"{kind} gears", f"{kind.title()} gears {are}.", evidence)
        for kind, are in [
            ("brass", "gleam best"),
            ("tiny", "are fiddly"),
            ("rusty", "need oil"),
            ("silver", "are rare"),
        ]
    ]
    settled.revise(gears[:3], OWN_WORDS, NIGHT)
    assert settled.revise(gears[3:], OWN_WORDS, NIGHT).added == ()
    assert len(settled.held()) == 3


def test_a_new_statement_needs_room_but_a_change_does_not(settled, monkeypatch):
    monkeypatch.setattr(settled_module, "MOST_HELD", 2)
    settled.revise([BLUE, PAWS], OWN_WORDS, NIGHT)
    assert settled.revise([MARBLE], OWN_WORDS, NIGHT).added == ()
    dry = ProposedStatement("wet paws", "Wet paws make me grumpy.", PAWS.evidence)
    assert len(settled.revise([dry], OWN_WORDS, NIGHT).replaced) == 1


def test_two_statements_about_one_thing_in_a_night_count_once(settled):
    red = ProposedStatement(
        "favorite color", "My favorite color is red.", "my favorite color is blue"
    )
    changes = settled.revise([BLUE, red], OWN_WORDS, NIGHT)
    assert [s.text for s in changes.added] == [BLUE.text]
    assert changes.replaced == ()
    assert [s.text for s in settled.held()] == [BLUE.text]
