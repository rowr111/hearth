"""The values of a Literal type, read so a vocabulary is written once."""

from typing import Literal

import pytest

from hearth.literals import literal_values

type Making = Literal["work", "painting"]
type Writing = Literal["diary", "letter"] | Making


def test_a_literals_values_come_in_order_through_aliases_and_unions():
    assert literal_values(Making) == ("work", "painting")
    assert literal_values(Writing) == ("diary", "letter", "work", "painting")


def test_a_type_that_is_not_a_literal_is_refused():
    with pytest.raises(TypeError):
        literal_values(str)
