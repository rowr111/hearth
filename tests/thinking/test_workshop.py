"""What making something in the workshop shares, at the easel and the keyboard (see
thinking.workshop): reading what it would mend, and what it made of it looking
back; its lines shown by number; and the scripted makers' titles. Its day as it
sits down to make something is tested with the prompts (see test_prompts), and
asking the big model with the calls (see test_calls)."""

import json
import logging
from dataclasses import dataclass
from datetime import datetime

import pytest

from hearth.making.unread import Unread
from hearth.making.works import PAINTING, Work
from hearth.thinking.painting import HANGING
from hearth.thinking.workshop import (
    MOST_IMPRESSION_CHARS,
    Mending,
    mending_ask,
    numbered_lines,
    parse_mending,
    unused_title,
)


def test_what_it_would_mend_is_read_and_its_impression_kept_short():
    data = {
        "impression": " " + "x" * 500,
        "title": " Rain ",
        "changes": [{"line": 2, "becomes": ""}],
        "add": "melody C4:1",
        "more": True,
    }
    assert parse_mending(data) == Mending(
        "x" * MOST_IMPRESSION_CHARS, "Rain", {2: ""}, "melody C4:1"
    )
    with pytest.raises(TypeError):
        parse_mending({**data, "changes": [{"line": "2", "becomes": ""}]})
    with pytest.raises(KeyError):
        parse_mending({"impression": "ok", "title": "Rain", "changes": []})


def test_it_is_asked_where_added_lines_go():
    asked = mending_ask("play after all the rest")
    assert asked.startswith("As changes, any lines to change where they are")
    assert asked.endswith('any lines to play after all the rest ("" for none).')


def test_looking_back_reads_the_mending_and_whether_to_show_it(caplog):
    answer = {
        "impression": "Bright.",
        "title": "Noon",
        "changes": [{"line": 1, "becomes": ""}],
        "add": "",
        "hang": True,
        "take_down": 0,
    }
    assert HANGING.look_back(json.dumps(answer)) == (
        Mending("Bright.", "Noon", {1: ""}, ""),
        True,
        None,
    )
    with caplog.at_level(logging.WARNING):
        assert HANGING.look_back(json.dumps({**answer, "hang": "yes"})) is None
    assert "What it made of its painting could not be read" in caplog.text


@dataclass(frozen=True)
class Read:
    kept: str

    def text(self) -> str:
        return self.kept


def test_its_lines_are_numbered_and_those_that_could_not_be_read_listed():
    lines = [Read("circle 1 1 1"), "# the sun"]
    assert numbered_lines(lines, [], "painted") == ["1: circle 1 1 1", "2: # the sun"]
    assert numbered_lines(lines, [Unread(3, "blob", "too few points")], "played") == [
        "1: circle 1 1 1",
        "2: # the sun",
        "",
        "These lines of what you wrote could not be played:",
        '- "blob": too few points',
    ]


def test_a_scripted_title_is_the_first_not_used():
    assert unused_title("The hill", []) == "The hill, 1"
    at = datetime(2026, 12, 2, 15).astimezone()
    made = [
        Work(n, PAINTING, "a sketch", f"The hill, {n}", "", at, "workshop")
        for n in (1, 3)
    ]
    assert unused_title("The hill", [None, *made]) == "The hill, 2"
