"""Tidying the gallery's cabinet with the small model (see thinking.crafts.tidying):
what the resident is told of it, and its moves read from its answer."""

import json
from datetime import datetime

import pytest
from fakes import RESIDENT as IDENTITY
from fakes import ROUTINE_MODEL, FakeProvider, answered

from hearth.making.cabinet import MOST_FOLDER_CHARS, MOST_IN_FOLDER, MOST_TOP_FOLDERS
from hearth.thinking.brain import Brain
from hearth.thinking.crafts.tidying import (
    Filing,
    ModelTidier,
    Renaming,
    ScriptedTidier,
    Tidy,
    TidyContext,
    TidyPiece,
    parse_tidy,
    tidy_prompt,
    tidy_system_prompt,
)

AFTERNOON = datetime(2026, 12, 3, 14).astimezone()
RAIN = TidyPiece("Rain", "a poem", 1, None, None, "It fell all night.")
MOSS = TidyPiece("Moss", "a poem", 1, "Weather", "Poems", "Green on the stones.")
LANTERN = TidyPiece("The Lantern Keeper", "a little fiction", 3, "Tales", None, "A")


def context(pieces=(RAIN, MOSS, LANTERN), room=50):
    folders = (("Poems", None), ("Tales", None), ("Weather", "Poems"))
    return TidyContext(AFTERNOON, folders, pieces, room)


def answer(file=(), rename=(), take_out=()):
    return json.dumps(
        {"file": list(file), "rename": list(rename), "take_out": list(take_out)}
    )


def test_it_is_told_its_folders_and_every_piece_where_it_is():
    prompt = tidy_prompt(context())
    assert "Your folders:\n- Poems\n  - Weather\n- Tales\n" in prompt
    assert '1. "Rain", a poem, not filed yet; it begins "It fell all night."' in prompt
    assert '2. "Moss", a poem, in Weather, inside Poems' in prompt
    assert '3. "The Lantern Keeper", a little fiction in 3 parts, in Tales' in prompt
    assert "File each piece not filed yet (1 of them) in a folder." in prompt
    assert "take out" not in prompt.split("Answer with")[0]
    # With every piece filed, nothing is said of filing them.
    assert "File each" not in tidy_prompt(context(pieces=(MOSS, LANTERN)))


def test_with_no_folders_yet_it_is_told_so():
    prompt = tidy_prompt(TidyContext(AFTERNOON, (), (RAIN,), 50))
    assert "You have no folders yet." in prompt


def test_over_its_room_it_is_told_how_many_to_take_out():
    prompt = tidy_prompt(context(room=1))
    assert "The cabinet has room for 1 and holds 3: take out at least 2." in prompt


def test_it_is_told_the_limits_on_its_folders():
    system = tidy_system_prompt(IDENTITY)
    assert f"up to {MOST_TOP_FOLDERS} at the top of the cabinet" in system
    assert f"up to {MOST_IN_FOLDER} inside each of those" in system
    assert f"at most {MOST_FOLDER_CHARS} characters" in system


def test_its_moves_are_read_from_its_answer():
    tidy = parse_tidy(
        answer(
            file=[
                {"piece": 1, "folder": " Rainy  days ", "inside": "Weather"},
                {"piece": 3, "folder": "Tales", "inside": ""},
            ],
            rename=[{"folder": "Weather", "inside": "Poems", "to": "Skies"}],
            take_out=[2],
        ),
        3,
    )
    assert tidy == Tidy(
        renamed=(Renaming("Weather", "Poems", "Skies"),),
        filed=(Filing(1, "Rainy days", "Weather"), Filing(3, "Tales", None)),
        taken_out=(2,),
    )


def test_moves_naming_no_piece_or_no_folder_are_left_out():
    tidy = parse_tidy(
        answer(
            file=[
                {"piece": 0, "folder": "Poems", "inside": ""},
                {"piece": 4, "folder": "Poems", "inside": ""},
                {"piece": 1, "folder": "  ", "inside": ""},
                {"piece": 2, "folder": "Poems", "inside": ""},
                # A piece is moved once, the first time it is named.
                {"piece": 2, "folder": "Tales", "inside": ""},
                # One taken out is not filed too.
                {"piece": 3, "folder": "Tales", "inside": ""},
                # true is not piece 1.
                {"piece": True, "folder": "Tales", "inside": ""},
            ],
            rename=[{"folder": "", "inside": "", "to": "Skies"}],
            take_out=[3, 3, 9, True],
        ),
        3,
    )
    assert tidy == Tidy((), (Filing(2, "Poems", None),), (3,))


@pytest.mark.parametrize(
    "text", ["", "not json", "[]", '{"file": []}', answer().replace("[]", "3", 1)]
)
def test_an_answer_that_cannot_be_read_makes_no_moves(text):
    assert parse_tidy(text, 3) is None


def make(budget, *answers):
    provider = FakeProvider(*answers)
    return ModelTidier(Brain(provider, budget), IDENTITY), provider


def test_the_small_model_tidies_with_a_fixed_answer_shape(budget):
    moves = answer(file=[{"piece": 1, "folder": "Rain", "inside": ""}])
    tidier, provider = make(budget, answered(moves))
    assert tidier.tidy(context()) == Tidy((), (Filing(1, "Rain", None),), ())
    [request] = provider.requests
    assert request.model == ROUTINE_MODEL
    assert request.schema["required"] == ["file", "rename", "take_out"]


@pytest.mark.allowance(0)
def test_nothing_is_tidied_once_the_allowance_is_spent(budget):
    tidier, provider = make(budget)
    assert tidier.tidy(context()) is None
    assert provider.requests == []


def test_the_scripted_tidier_makes_no_moves():
    assert ScriptedTidier().tidy(context()) is None
