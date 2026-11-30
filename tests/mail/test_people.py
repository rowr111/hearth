import uuid
from datetime import UTC, datetime, timedelta

import pytest

from hearth import storage
from hearth.mail.people import (
    KEEPER,
    MAX_USERNAME_CHARS,
    People,
    PersonError,
    clean_username,
    fold,
    name_of,
)

MORNING = datetime(2026, 11, 30, 9, tzinfo=UTC)


@pytest.fixture
def people(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield People(conn, taken=("Juniper", "the Keeper", "Jun"))
    conn.close()


def test_a_new_person_gets_a_uuid_and_keeps_their_username(people):
    mossy = people.add("  Mossy  ", MORNING)
    assert mossy.username == "Mossy"
    assert uuid.UUID(mossy.id).version == 4
    assert mossy.came_at == MORNING
    assert mossy.revoked_at is None
    assert people.get(mossy.id) == mossy
    assert people.get("no one") is None


def test_no_two_people_share_a_name_however_it_is_written(people):
    people.add("Moss Y", MORNING)
    for same in (
        "mossy",
        "MOSSY",
        "moss-y",
        "Moss_Y",
        "\uff2d\uff4f\uff53\uff53\uff59",
    ):
        with pytest.raises(PersonError) as error:
            people.add(same, MORNING)
        assert error.value.reason == "taken"
    assert [p.username for p in people.everyone()] == ["Moss Y"]


def test_names_are_compared_lowercase_by_their_letters_and_digits_only():
    assert fold("The_Keeper") == fold("the keeper") == fold("TheKeeper") == "thekeeper"
    # A full-width letter is the letter.
    assert fold("\uff2b\uff45\uff45\uff50\uff45\uff52") == "keeper"
    assert fold("Stra\u00dfe") == "strasse"


@pytest.mark.parametrize(
    "name",
    [
        "keeper",
        "KEEPER",
        "Keeper Bob",
        "bookkeeper",
        "the_keeper",
        "the Keeper",
        "Juniper",
        "JUNIPER",
        "Jun",
        "you",
        "Your_Self",
        "no one",
        "No-One",
        "System",
        "assistant",
        "admin",
        "it",
    ],
)
def test_names_that_stand_for_someone_else_are_refused(name):
    with pytest.raises(PersonError) as error:
        clean_username(name, taken=("Juniper", "the Keeper", "Jun"))
    assert error.value.reason == "refused"


@pytest.mark.parametrize(
    "name",
    [
        "Mossy",
        "Al",
        "Zo\u00eb",
        "S\u00f8ren",
        "\u82b1\u5b50",
        "\u30cf\u30ca\u30b3",
        "Moss-Y_2 Bea",
        "Junebug",
        "x" * MAX_USERNAME_CHARS,
    ],
)
def test_letters_and_digits_of_any_language_make_a_username(name):
    assert clean_username(name, taken=("Juniper", "the Keeper", "Jun")) == name


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("", "too_short"),
        ("   ", "too_short"),
        ("A", "too_short"),
        ("x" * (MAX_USERNAME_CHARS + 1), "too_long"),
        ("Moss  Y", "characters"),
        ("Moss__Y", "characters"),
        ("-Mossy", "characters"),
        ("Mossy_", "characters"),
        ("Moss.Y", "characters"),
        ("Moss\u200bY", "characters"),
        ("Moss\nY", "characters"),
        ("Moss<b>", "characters"),
        ("__", "characters"),
    ],
)
def test_other_usernames_are_refused_with_the_reason(name, reason):
    with pytest.raises(PersonError) as error:
        clean_username(name)
    assert error.value.reason == reason


def test_a_username_is_kept_in_one_form():
    # Full-width letters, as a Japanese keyboard can type them, are kept as letters.
    assert clean_username("\uff2d\uff4f\uff53\uff53\uff59") == "Mossy"


def test_a_search_finds_names_however_the_words_are_written(people):
    mossy = people.add("Moss Y", MORNING)
    bea = people.add("bea", MORNING)
    mosswood = people.add("Mosswood", MORNING)
    # By their names, as compared: "mossw" comes before "mossy".
    assert people.search("moss") == [mosswood, mossy]
    assert people.search("SS-Y") == [mossy]
    assert people.search("Bea") == [bea]
    assert people.search("nobody here") == []
    # Words with no letters or digits find everyone.
    assert people.search("  %_ ") == [bea, mosswood, mossy]
    assert people.everyone() == [bea, mosswood, mossy]


def test_revoking_an_invite_is_for_good_and_keeps_when_it_was(people):
    mossy = people.add("Mossy", MORNING)
    later = MORNING + timedelta(days=3)
    revoked = people.revoke(mossy.id, later)
    assert revoked is not None
    assert revoked.revoked_at == later
    again = people.revoke(mossy.id, later + timedelta(days=1))
    assert again is not None
    assert again.revoked_at == later
    assert people.revoke("no one", later) is None
    # The name stays theirs.
    with pytest.raises(PersonError):
        people.add("mossy", later)


def test_everyone_known_is_named_the_keeper_by_their_name(people):
    mossy = people.add("Mossy", MORNING)
    bea = people.add("Bea", MORNING)
    people.revoke(bea.id, MORNING)
    known = people.known("the Keeper")
    assert known == {KEEPER: "the Keeper", mossy.id: "Mossy", bea.id: "Bea"}
    assert name_of(KEEPER, known) == "the Keeper"
    assert name_of(mossy.id, known) == "Mossy"
    assert name_of("a stranger", known) == "someone"
