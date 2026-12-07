import re

import pytest

from hearth.config import CONTENT_DIR
from hearth.resident.identity import (
    LINES_FILE,
    CharacterLine,
    Identity,
    IdentityError,
    Names,
    load_identity,
    load_lines,
    load_resident,
)

VALID = """
name = "Juniper"
species = "raccoon"
"""
LINES = """
[[lines]]
text = "  Mends broken things.  "
locked = true

[[lines]]
text = "Fears boredom."
"""


def write(folder, name, text):
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_the_resident(tmp_path):
    write(tmp_path, "juniper.toml", VALID)
    identity = load_resident(tmp_path)
    assert identity.name == "Juniper"
    assert identity.species == "raccoon"


def test_the_owner_s_lines_are_in_the_lines_file_beside_it(tmp_path):
    write(tmp_path, "juniper.toml", VALID)
    write(tmp_path, LINES_FILE, LINES)
    # The lines file is not a second resident.
    assert load_resident(tmp_path).name == "Juniper"
    assert load_lines(tmp_path) == (
        CharacterLine("Mends broken things.", locked=True),
        CharacterLine("Fears boredom."),
    )


def test_the_lines_file_may_give_no_lines(tmp_path):
    write(tmp_path, LINES_FILE, "")
    assert load_lines(tmp_path) == ()


def test_a_missing_lines_file_says_what_to_do(tmp_path):
    with pytest.raises(IdentityError, match="lines.example.toml"):
        load_lines(tmp_path)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('lines = "mends things"', "'lines'"),
        ('lines = ["mends things"]', "'text'"),
        ("[[lines]]\nlocked = true", "'text'"),
        ('[[lines]]\ntext = "x"\nlocked = "yes"', "'locked'"),
    ],
)
def test_bad_lines_are_reported(tmp_path, text, problem):
    write(tmp_path, LINES_FILE, text)
    with pytest.raises(IdentityError, match=re.escape(problem)):
        load_lines(tmp_path)


def test_the_committed_lines_example_is_valid(tmp_path):
    example = (CONTENT_DIR / "lines.example.toml").read_text(encoding="utf-8")
    write(tmp_path, LINES_FILE, example)
    assert load_lines(tmp_path)


def test_missing_identity_says_what_to_do(tmp_path):
    with pytest.raises(IdentityError, match="identity.example.toml"):
        load_resident(tmp_path)


def test_two_residents_are_refused(tmp_path):
    write(tmp_path, "juniper.toml", VALID)
    write(tmp_path, "thistle.toml", VALID)
    with pytest.raises(IdentityError, match="one resident"):
        load_resident(tmp_path)


def test_bad_toml_is_reported(tmp_path):
    write(tmp_path, "juniper.toml", "name = ")
    with pytest.raises(IdentityError, match="not valid TOML"):
        load_resident(tmp_path)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('species = "raccoon"', "'name'"),
        ('name = "Juniper"\nspecies = "  "', "'species'"),
    ],
)
def test_bad_values_are_reported(tmp_path, text, problem):
    write(tmp_path, "juniper.toml", text)
    with pytest.raises(IdentityError, match=re.escape(problem)):
        load_resident(tmp_path)


def test_the_committed_example_is_valid():
    identity = load_identity(CONTENT_DIR / "identity.example.toml")
    assert identity.name


def test_what_the_resident_calls_the_owner(tmp_path):
    # Before the [[lines]] tables, so it is a top-level key, not part of a line.
    write(tmp_path, "juniper.toml", 'keeper = "the Lamplighter"\n' + VALID)
    assert load_resident(tmp_path).keeper == "the Lamplighter"


def test_the_owner_is_the_keeper_unless_the_file_says_otherwise(tmp_path):
    write(tmp_path, "juniper.toml", 'name = "Juniper"\nspecies = "raccoon"\n')
    assert load_resident(tmp_path).keeper == "the Keeper"


def test_an_empty_keeper_name_is_refused(tmp_path):
    write(tmp_path, "juniper.toml", 'name = "J"\nspecies = "r"\nkeeper = ""\n')
    with pytest.raises(IdentityError, match="'keeper'"):
        load_resident(tmp_path)


def test_interests_to_start_with_are_optional(tmp_path):
    write(
        tmp_path, "juniper.toml", 'interests = ["old clocks", " the moon "]\n' + VALID
    )
    assert load_resident(tmp_path).interests == ("old clocks", "the moon")
    write(tmp_path, "juniper.toml", VALID)
    assert load_resident(tmp_path).interests == ()


@pytest.mark.parametrize("value", ['"old clocks"', '["old clocks", ""]', "[3]"])
def test_interests_must_be_a_list_of_words(tmp_path, value):
    write(tmp_path, "juniper.toml", f"interests = {value}\n" + VALID)
    with pytest.raises(IdentityError, match="'interests'"):
        load_resident(tmp_path)


def test_the_committed_example_gives_interests_to_start_with():
    identity = load_identity(CONTENT_DIR / "identity.example.toml")
    assert identity.interests


# --- Names in other languages -----------------------------------------------------


def test_the_resident_can_be_named_in_another_language(tmp_path):
    names = '\n[names.ja]\nname = "Junipaa"\nspecies = "araiguma"\n'
    write(tmp_path, "juniper.toml", VALID + names)
    identity = load_resident(tmp_path)
    assert identity.names == {"ja": {"name": "Junipaa", "species": "araiguma"}}
    assert identity.names_in("ja") == Names("Junipaa", "araiguma", "the Keeper")


def test_a_name_not_given_in_a_language_is_as_in_english(tmp_path):
    write(tmp_path, "juniper.toml", VALID + '\n[names.ja]\nkeeper = "Kiipaa"\n')
    identity = load_resident(tmp_path)
    assert identity.names_in("ja") == Names("Juniper", "raccoon", "Kiipaa")
    assert identity.names_in("en") == Names("Juniper", "raccoon", "the Keeper")


def test_without_names_in_other_languages_every_language_has_the_english(tmp_path):
    write(tmp_path, "juniper.toml", VALID)
    identity = load_resident(tmp_path)
    assert identity.names == {}
    assert identity.names_in("ja") == Names("Juniper", "raccoon", "the Keeper")


def test_the_town_can_be_named_and_named_in_another_language(tmp_path):
    town = 'town = "Scrapwood"\n'
    ja = '\n[names.ja]\ntown = "Sukurappuuddo"\n'
    write(tmp_path, "juniper.toml", town + VALID + ja)
    identity = load_resident(tmp_path)
    assert identity.town == "Scrapwood"
    assert identity.names_in("en").town == "Scrapwood"
    assert identity.names_in("ja").town == "Sukurappuuddo"


def test_a_town_not_named_in_a_language_is_as_in_english_or_unnamed(tmp_path):
    write(tmp_path, "juniper.toml", 'town = "Scrapwood"\n' + VALID)
    assert load_resident(tmp_path).names_in("ja").town == "Scrapwood"
    write(tmp_path, "juniper.toml", VALID + '\n[names.ja]\ntown = "Sukurappuuddo"\n')
    unnamed = load_resident(tmp_path)
    # Without an English name, the town is unnamed in every language.
    assert unnamed.town is None
    assert unnamed.names_in("ja").town is None


def test_an_empty_town_name_is_refused(tmp_path):
    write(tmp_path, "juniper.toml", 'town = " "\n' + VALID)
    with pytest.raises(IdentityError, match="'town' must be some text"):
        load_resident(tmp_path)


def test_a_look_can_be_chosen_or_left_to_the_species(tmp_path):
    write(tmp_path, "juniper.toml", VALID)
    assert load_resident(tmp_path).look is None
    write(tmp_path, "juniper.toml", 'look = "red panda"\n' + VALID)
    assert load_resident(tmp_path).look == "red panda"


@pytest.mark.parametrize("look", ['" "', '"../tiles"', '"fox.txt"', "3"])
def test_a_look_that_is_not_a_plain_name_is_refused(tmp_path, look):
    write(tmp_path, "juniper.toml", f"look = {look}\n" + VALID)
    with pytest.raises(IdentityError, match="'look'"):
        load_resident(tmp_path)


@pytest.mark.parametrize(
    ("names", "problem"),
    [
        ('names = "Junipaa"', "a table for each language"),
        ("[names]\nja = 3", "a table for each language"),
        ('[names.ja]\nnickname = "J"', "not ['nickname']"),
        ('[names.ja]\nname = "  "', "[names.ja], 'name' must be some text"),
        ("[names.ja]\nspecies = 7", "'species' must be some text"),
    ],
)
def test_bad_names_in_other_languages_are_reported(tmp_path, names, problem):
    write(tmp_path, "juniper.toml", 'name = "J"\nspecies = "r"\n' + names + "\n")
    with pytest.raises(IdentityError, match=re.escape(problem)):
        load_resident(tmp_path)


def test_no_one_may_take_the_resident_s_name_or_the_owner_s_in_any_language():
    named = Identity(
        "Juniper",
        "raccoon",
        keeper="Kit",
        names={"ja": {"name": "June", "keeper": "Kitty"}, "fr": {"name": "Juni"}},
    )
    assert named.names_taken() == ["Juniper", "Kit", "June", "Kitty", "Juni", "Kit"]
