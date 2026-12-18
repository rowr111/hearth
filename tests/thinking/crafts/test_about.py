"""Which of what the resident is into a work is about (see thinking.crafts.about):
how it is asked, and reading its answer."""

import pytest

from hearth.thinking.crafts.about import (
    ABOUT_PROPERTY,
    NONE,
    about_ask,
    names_it,
    read_about,
)


def test_with_nothing_it_is_into_it_is_asked_to_answer_none():
    assert about_ask([]) == f'As about, answer "{NONE}".'


def test_it_is_asked_for_the_name_as_listed_without_its_stage():
    asked = about_ask(["herons (a hobby)", "moss (curious)"])
    assert "as listed above, without what follows it in brackets" in asked
    assert asked.endswith(f'or "{NONE}" if it is about none of them.')


def test_the_answer_s_field_is_a_string():
    assert ABOUT_PROPERTY == {"about": {"type": "string"}}


@pytest.mark.parametrize(
    ("answer", "read"),
    [
        ("herons", "herons"),
        ("  herons  ", "herons"),
        ("herons (a hobby)", "herons"),
        ("old\n  maps", "old maps"),
        ("none", None),
        ("None", None),
        ("", None),
        ("  ", None),
        (None, None),
        (3, None),
    ],
)
def test_the_answer_is_read_as_a_name_or_none(answer, read):
    assert read_about(answer) == read


@pytest.mark.parametrize(
    ("about", "name", "same"),
    [
        ("old clocks", "old clocks", True),
        ("Old  Clocks", "old clocks", True),
        ("stepping stones in the stream", "the stepping stones in the stream", True),
        ("the moon", "moon", True),
        ("an owl", "owls", False),
        ("clocks", "old clocks", False),
        ("theater", "the ater", False),
    ],
)
def test_a_name_names_an_interest_with_or_without_an_article(about, name, same):
    assert names_it(about, name) is same
