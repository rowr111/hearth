from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from fakes import RESIDENT as IDENTITY
from fakes import RESIDENT_LINES

from hearth import storage
from hearth.resident.character import (
    MAX_LINE_CHARS,
    MAX_OWN_LINES,
    UNSUPPORTED_FOR,
    Character,
    LetGo,
    ProposedLine,
    how_it_ended,
)
from hearth.resident.identity import CharacterLine

NIGHT = datetime(2026, 11, 27, 23).astimezone()
DAY = [
    "I hummed the whole time I fixed the lamp.",
    "read a note from the Keeper, for the first time",
    "The rain on the roof sounded like applause.",
]


@pytest.fixture
def unseeded(tmp_path):
    """Its character before the owner's lines are written in."""
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Character(conn, IDENTITY)
    conn.close()


@pytest.fixture
def character(unseeded):
    """Its character, with the owner's lines written in a day before NIGHT."""
    unseeded.seed(RESIDENT_LINES, NIGHT - timedelta(days=1))
    return unseeded


def new(text, evidence="hummed the whole time"):
    return ProposedLine(text, evidence)


# --- Adding, keeping and letting go -----------------------------------------------


def test_a_line_borne_out_by_its_day_is_added(character):
    revision = character.revise([new("I hum when I am busy.")], [], DAY, NIGHT)
    [line] = revision.added
    assert character.own_lines() == [line]
    assert (line.text, line.evidence, line.nights) == (
        "I hum when I am busy.",
        "hummed the whole time",
        1,
    )
    assert character.texts() == ["Juniper mends things.", "I hum when I am busy."]


def test_a_line_without_evidence_from_its_day_is_not_added(character):
    revision = character.revise(
        [new("I am the bravest raccoon.", "fought a bear")], [], DAY, NIGHT
    )
    assert revision.added == ()
    assert character.own_lines() == []


@pytest.mark.parametrize(
    "text",
    ["", "x" * (MAX_LINE_CHARS + 1), "Juniper mends things.", "juniper  MENDS things."],
)
def test_empty_overlong_and_owner_lines_are_not_added(character, text):
    assert character.revise([new(text)], [], DAY, NIGHT).added == ()


def test_the_same_line_is_only_added_once(character):
    lines = [new("I hum when I am busy."), new("I hum when I am busy.")]
    assert len(character.revise(lines, [], DAY, NIGHT).added) == 1
    again = character.revise(lines[:1], [], DAY, NIGHT + timedelta(days=1))
    assert again.added == ()


DIFFERENT = [
    "I hum when I am busy.",
    "Rain makes me sleepy.",
    "I collect bright buttons.",
    "Moths fascinate me.",
    "I talk to the lamp.",
]


def test_no_more_lines_than_the_cap(character):
    revision = character.revise([new(text) for text in DIFFERENT], [], DAY, NIGHT)
    assert len(revision.added) == MAX_OWN_LINES
    assert len(character.own_lines()) == MAX_OWN_LINES


def test_letting_one_go_makes_room_for_another(character):
    lines = [new(text) for text in DIFFERENT[:MAX_OWN_LINES]]
    character.revise(lines, [], DAY, NIGHT)
    oldest = character.own_lines()[0]
    tomorrow = NIGHT + timedelta(days=1)
    # A line of its own is let go of without evidence.
    revision = character.revise(
        [new("Moths fascinate me.")], [LetGo(oldest.id)], DAY, tomorrow
    )
    assert revision.let_go == (oldest,)
    assert [line.text for line in revision.added] == ["Moths fascinate me."]
    assert [line.text for line in character.own_lines()] == [
        "Rain makes me sleepy.",
        "I collect bright buttons.",
        "Moths fascinate me.",
    ]


def test_giving_a_line_again_bears_it_out_and_can_reword_it(character):
    character.revise([new("I hum when I am busy.")], [], DAY, NIGHT)
    [line] = character.own_lines()
    tomorrow = NIGHT + timedelta(days=1)
    reworded = ProposedLine("I hum while I work.", "fixed the lamp", line.id)
    revision = character.revise([reworded, reworded], [], DAY, tomorrow)
    assert revision.added == ()
    [after] = character.own_lines()
    assert (after.id, after.text, after.evidence) == (
        line.id,
        "I hum while I work.",
        "fixed the lamp",
    )
    assert after.nights == 2  # given twice, but borne out once a night
    assert after.borne_out_at == tomorrow
    assert after.formed_at == NIGHT


def test_a_line_not_mentioned_is_left_as_it_is(character):
    character.revise([new("I hum when I am busy.")], [], DAY, NIGHT)
    character.revise([], [], DAY, NIGHT + timedelta(days=1))
    [line] = character.own_lines()
    assert (line.nights, line.borne_out_at) == (1, NIGHT)


def test_a_line_let_go_of_cannot_be_borne_out_the_same_night(character):
    character.revise([new("I hum when I am busy.")], [], DAY, NIGHT)
    [line] = character.own_lines()
    again = ProposedLine(line.text, "hummed the whole time", line.id)
    character.revise([again], [LetGo(line.id)], DAY, NIGHT + timedelta(days=1))
    assert character.own_lines() == []


# --- The owner's lines ------------------------------------------------------------

OWNERS = (
    CharacterLine("Juniper decides its own day.", locked=True),
    CharacterLine("Juniper loves books."),
)


def test_the_owner_s_lines_are_written_in_once_in_their_order(unseeded):
    assert not unseeded.seeded()
    unseeded.seed(OWNERS, NIGHT)
    assert unseeded.seeded()
    assert unseeded.texts() == ["Juniper decides its own day.", "Juniper loves books."]
    locked, books = unseeded.owners_lines()
    assert (locked.given, locked.locked, locked.evidence) == (locked.text, True, "")
    assert (books.given, books.locked, books.nights) == (books.text, False, 0)
    assert unseeded.own_lines() == []
    assert unseeded.changeable() == [books]
    assert unseeded.locked_texts() == ["Juniper decides its own day."]


def test_written_in_stays_so_even_once_every_line_is_let_go(unseeded):
    unseeded.seed(OWNERS[1:], NIGHT)
    [books] = unseeded.owners_lines()
    unseeded.revise([], [LetGo(books.id, "the rain on the roof")], DAY, NIGHT)
    assert unseeded.held() == []
    assert unseeded.seeded()


def test_an_owner_s_unlocked_line_may_be_reworded_and_stays_theirs(unseeded):
    unseeded.seed(OWNERS, NIGHT)
    _, books = unseeded.owners_lines()
    words = "Juniper loves books about how machines work."
    reworded = ProposedLine(words, "fixed the lamp", books.id)
    unseeded.revise([reworded], [], DAY, NIGHT + timedelta(days=1))
    _, after = unseeded.owners_lines()
    assert (after.id, after.text, after.given, after.evidence) == (
        books.id,
        words,
        "Juniper loves books.",
        "fixed the lamp",
    )
    assert unseeded.own_lines() == []


def test_rewording_an_owner_s_line_needs_evidence_too(unseeded):
    unseeded.seed(OWNERS, NIGHT)
    _, books = unseeded.owners_lines()
    reworded = ProposedLine("Juniper hates books.", "fought a bear", books.id)
    unseeded.revise([reworded], [], DAY, NIGHT + timedelta(days=1))
    assert unseeded.owners_lines()[1] == books


def test_a_locked_line_is_never_reworded_or_let_go(unseeded):
    unseeded.seed(OWNERS, NIGHT)
    locked, _ = unseeded.owners_lines()
    quote = "hummed the whole time"
    reworded = ProposedLine("Juniper does as it is told.", quote, locked.id)
    revision = unseeded.revise(
        [reworded], [LetGo(locked.id, quote)], DAY, NIGHT + timedelta(days=1)
    )
    assert revision.let_go == ()
    assert unseeded.owners_lines()[0] == locked


def test_letting_go_of_an_owner_s_line_needs_evidence_and_keeps_it(unseeded):
    unseeded.seed(OWNERS, NIGHT)
    _, books = unseeded.owners_lines()
    tomorrow = NIGHT + timedelta(days=1)
    assert unseeded.revise([], [LetGo(books.id)], DAY, tomorrow).let_go == ()
    unproven = LetGo(books.id, "fought a bear")
    assert unseeded.revise([], [unproven], DAY, tomorrow).let_go == ()
    proven = LetGo(books.id, "the rain on the roof")
    assert unseeded.revise([], [proven], DAY, tomorrow).let_go == (books,)
    assert unseeded.texts() == ["Juniper decides its own day."]
    [gone] = [line for line in unseeded.history() if line.dropped_at is not None]
    assert gone.evidence == "the rain on the roof"
    assert how_it_ended(gone) == "let go"


def test_the_owner_s_lines_never_fade_nor_count_toward_the_cap(unseeded):
    unseeded.seed(OWNERS, NIGHT)
    much_later = NIGHT + UNSUPPORTED_FOR * 2
    assert unseeded.drop_unsupported(much_later) == []
    revision = unseeded.revise([new(text) for text in DIFFERENT], [], DAY, much_later)
    assert len(revision.added) == MAX_OWN_LINES
    assert len(unseeded.held()) == len(OWNERS) + MAX_OWN_LINES


@pytest.mark.parametrize(
    "text", ["Juniper decides its own day.", "juniper  DECIDES its own day."]
)
def test_a_new_line_that_copies_a_locked_one_is_not_taken(unseeded, text):
    unseeded.seed(OWNERS, NIGHT)
    assert unseeded.revise([new(text)], [], DAY, NIGHT).added == ()


# --- Fading -----------------------------------------------------------------------


def test_a_line_nothing_bears_out_for_too_long_fades_but_is_kept_on_record(character):
    character.revise([new("I hum when I am busy.")], [], DAY, NIGHT)
    assert character.drop_unsupported(NIGHT + UNSUPPORTED_FOR) == []
    [faded] = character.drop_unsupported(NIGHT + UNSUPPORTED_FOR + timedelta(hours=1))
    assert faded.text == "I hum when I am busy."
    assert character.own_lines() == []
    [row] = character.conn.execute(
        "SELECT dropped_at FROM character_lines WHERE given IS NULL"
    )
    assert row["dropped_at"] is not None


# --- Fixation ---------------------------------------------------------------------


def test_a_line_that_rewords_the_owner_s_is_not_taken(character):
    assert character.revise([new("I mend things all day.")], [], DAY, NIGHT).added == ()


def test_one_word_may_run_through_at_most_two_lines(character):
    lines = [
        new("I hum when I work."),
        new("Work makes me happy."),
        new("I work best."),
    ]
    revision = character.revise(lines, [], DAY, NIGHT)
    assert [line.text for line in revision.added] == [
        "I hum when I work.",
        "Work makes me happy.",
    ]


def test_names_never_count_toward_the_ceiling(character):
    lines = [
        new("Juniper likes the Keeper's handwriting."),
        new("Juniper writes to the Keeper often."),
        new("Juniper wonders what the Keeper is like."),
    ]
    assert len(character.revise(lines, [], DAY, NIGHT).added) == MAX_OWN_LINES


def test_its_names_in_other_languages_never_count_either(tmp_path):
    named = replace(IDENTITY, names={"ja": {"name": "June", "keeper": "Kitty"}})
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    lines = [
        new("June likes Kitty's handwriting."),
        new("June writes to Kitty often."),
        new("June wonders what Kitty is like."),
    ]
    added = Character(conn, named).revise(lines, [], DAY, NIGHT).added
    conn.close()
    assert len(added) == MAX_OWN_LINES


def test_a_line_cannot_be_reworded_into_a_copy_of_another(character):
    character.revise([new(text) for text in DIFFERENT[:2]], [], DAY, NIGHT)
    hum, rain = character.own_lines()
    copy = ProposedLine("Rain makes me so sleepy.", "hummed the whole time", hum.id)
    character.revise([copy], [], DAY, NIGHT + timedelta(days=1))
    assert [line.text for line in character.own_lines()] == [hum.text, rain.text]
