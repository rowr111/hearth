import re

import pytest

from hearth.config import PROJECT_ROOT
from hearth.identity import CharacterLine, IdentityError, load_identity, load_resident

VALID = """
name = "Juniper"
species = "raccoon"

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
    assert identity.lines == (
        CharacterLine("Mends broken things.", locked=True),
        CharacterLine("Fears boredom."),
    )


def test_lines_are_optional(tmp_path):
    write(tmp_path, "juniper.toml", 'name = "Juniper"\nspecies = "raccoon"\n')
    assert load_resident(tmp_path).lines == ()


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
        ('name = "J"\nspecies = "r"\nlines = "mends things"', "'lines'"),
        ('name = "J"\nspecies = "r"\nlines = ["mends things"]', "'text'"),
        ('name = "J"\nspecies = "r"\n[[lines]]\nlocked = true', "'text'"),
        (
            'name = "J"\nspecies = "r"\n[[lines]]\ntext = "x"\nlocked = "yes"',
            "'locked'",
        ),
    ],
)
def test_bad_values_are_reported(tmp_path, text, problem):
    write(tmp_path, "juniper.toml", text)
    with pytest.raises(IdentityError, match=re.escape(problem)):
        load_resident(tmp_path)


def test_the_committed_example_is_valid():
    identity = load_identity(PROJECT_ROOT / "content" / "identity.example.toml")
    assert identity.lines
