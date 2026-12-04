import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.resident.knowhow import (
    HAZY_ON_RETURN,
    MAX_PER_CRAFT,
    MAX_TIP_CHARS,
    KnowHow,
    ProposedTip,
)

NOW = datetime(2000, 1, 5, 22, tzinfo=UTC)
DAY = [
    "The spring kept slipping until I oiled it first.",
    "Filing the edge slowly gave a cleaner cut.",
    "I held the watch face steady with a scrap of cloth.",
]


@pytest.fixture
def know_how(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield KnowHow(conn, names=["Juniper", "the Keeper"])
    conn.close()


def new(text, evidence="until I oiled it", craft="tinkering"):
    return ProposedTip(craft, text, evidence)


def test_a_tip_its_day_bears_out_is_kept(know_how):
    changes = know_how.revise([new("Oil a spring before fitting it.")], DAY, NOW)
    [tip] = changes.added
    assert (tip.craft, tip.text, tip.hazy) == (
        "tinkering",
        "Oil a spring before fitting it.",
        False,
    )
    assert know_how.tips("tinkering") == [tip]
    assert know_how.tips("writing") == []


@pytest.mark.parametrize(
    "tip",
    [
        new("Oil a spring first.", evidence="oiled"),  # too short a quote
        new("Oil a spring first.", evidence="I oiled it twice"),  # not from the day
        new("   "),
        new("x" * (MAX_TIP_CHARS + 1)),
    ],
)
def test_a_tip_without_evidence_or_of_the_wrong_size_is_not_kept(know_how, tip):
    assert know_how.revise([tip], DAY, NOW).added == ()


def test_a_craft_holds_only_so_many_tips(know_how):
    tips = [
        "Oil a spring before fitting it.",
        "File an edge slowly for a clean cut.",
        "Hold a watch face steady with cloth.",
        "Sort screws by size first.",
        "Work near the window for light.",
        "Rest your paws between fiddly bits.",
        "Count the gears before taking them out.",
    ]
    know_how.revise([new(text) for text in tips], DAY, NOW)
    assert len(know_how.tips("tinkering")) == MAX_PER_CRAFT


def test_a_night_s_tips_that_fail_partway_change_nothing(know_how, monkeypatch):
    add, calls = KnowHow._add, []

    def locked_the_second_time(*args, **kwargs):
        calls.append(args)
        if len(calls) == 2:
            raise sqlite3.OperationalError("database is locked")
        return add(*args, **kwargs)

    # The first tip goes in before the second fails to.
    monkeypatch.setattr(KnowHow, "_add", locked_the_second_time)
    tips = ["Oil a spring before fitting it.", "File an edge slowly for a clean cut."]
    with pytest.raises(sqlite3.OperationalError):
        know_how.revise([new(text) for text in tips], DAY, NOW)
    assert know_how.tips("tinkering") == []


def test_one_idea_may_not_fill_a_craft_s_list(know_how):
    know_how.revise([new("Oil a spring before fitting it.")], DAY, NOW)
    again = new("Oil the spring well before fitting.")
    assert know_how.revise([again], DAY, NOW).added == ()


def test_a_tip_can_be_reworded_or_dropped(know_how):
    [tip] = know_how.revise([new("Oil a spring before fitting it.")], DAY, NOW).added
    later = NOW + timedelta(days=1)
    reword = ProposedTip(
        "tinkering", "Oil a spring, then fit it.", "until I oiled it", tip.id
    )
    [reworded] = know_how.revise([reword], DAY, later).reworded
    assert reworded.text == "Oil a spring, then fit it."
    drop = ProposedTip("tinkering", "", "", tip.id, drop=True)
    [dropped] = know_how.revise([drop], DAY, later).dropped
    assert dropped.id == tip.id
    assert know_how.tips("tinkering") == []


def test_a_tip_of_another_craft_cannot_be_changed(know_how):
    [tip] = know_how.revise([new("Oil a spring before fitting it.")], DAY, NOW).added
    wrong = ProposedTip(
        "writing", "Something else entirely.", "until I oiled it", tip.id
    )
    assert know_how.revise([wrong], DAY, NOW) == know_how.revise([], DAY, NOW)
    assert [t.text for t in know_how.tips("tinkering")] == [
        "Oil a spring before fitting it."
    ]


def test_a_rusty_return_makes_tips_hazy_and_each_go_brings_one_back(know_how):
    know_how.revise(
        [
            new("Oil a spring before fitting it."),
            new("File an edge slowly for a clean cut.", "Filing the edge slowly"),
            new("Hold a watch face steady with cloth.", "with a scrap of cloth"),
        ],
        DAY,
        NOW,
    )
    hazy = know_how.go_hazy("tinkering")
    assert len(hazy) == HAZY_ON_RETURN
    assert know_how.described("tinkering") == [
        "Oil a spring before fitting it. (hazy)",
        "File an edge slowly for a clean cut. (hazy)",
        "Hold a watch face steady with cloth.",
    ]
    assert know_how.clear_one("tinkering").text == "Oil a spring before fitting it."
    know_how.clear_one("tinkering")
    assert know_how.clear_one("tinkering") is None
    assert not any(tip.hazy for tip in know_how.tips("tinkering"))


def test_a_tip_changes_at_most_once_a_night(know_how):
    [tip] = know_how.revise([new("Oil a spring before fitting it.")], DAY, NOW).added
    later = NOW + timedelta(days=1)
    first = ProposedTip(
        "tinkering", "Oil a spring, then fit it.", "until I oiled it", tip.id
    )
    second = ProposedTip("tinkering", "Always oil springs.", "until I oiled it", tip.id)
    changes = know_how.revise([first, second], DAY, later)
    assert [t.text for t in changes.reworded] == ["Oil a spring, then fit it."]
    assert [t.text for t in know_how.tips("tinkering")] == [
        "Oil a spring, then fit it."
    ]
