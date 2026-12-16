import re
from datetime import datetime, timedelta

import pytest
from gifting import CAKE, FROG

from hearth import storage
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER
from hearth.making.cabinet import Cabinet
from hearth.making.works import Works
from hearth.remembering.diary import Diary
from hearth.remembering.memory import Memory
from hearth.remembering.nights import Nights
from hearth.remembering.thoughts import Thought, Thoughts
from hearth.resident.character import Character, ProposedLine
from hearth.resident.crafts import Crafts, ProposedCraft
from hearth.resident.identity import CharacterLine, Identity
from hearth.town.finds import Find, Finds
from hearth.town.gifts import Offerings
from hearth.town.world import load_town
from hearth.translations import (
    DIARY_KIND,
    FEELINGS_KIND,
    MAX_TRIES,
    NOTES_KIND,
    PRACTICE_KIND,
    SOURCES,
    TOLD_KIND,
    Translations,
    told_lines,
)

TOWN = load_town()
NOW = datetime(2026, 11, 29, 14).astimezone()
FEED = "a line in {resident}'s feed of what it did, felt and noticed"
# The names of what a new town's shelf of half-mended things starts with, and what is
# wrong with each.
SEEDED = (
    "a little brass music box",
    "an umbrella",
    "it plays three notes and stops",
    "two of its ribs are bent",
)


@pytest.fixture
def conn(conn):
    """A new database, tracked as at a start, the names of what its shelf of
    half-mended things starts with and what is wrong with each translated already,
    so only what a test adds waits."""
    translations = Translations(conn)
    translations.track()
    translations.keep({name: {"en": name, "ja": name} for name in SEEDED}, NOW)
    return conn


def test_a_new_town_waits_only_on_what_its_mending_shelf_starts_with(tmp_path):
    fresh = storage.connect(tmp_path / "fresh.sqlite3")
    try:
        translations = Translations(fresh)
        counted = translations.track()
        waiting = translations.waiting(1000)
    finally:
        fresh.close()
    assert sorted(text for text, _ in waiting) == sorted(SEEDED)
    assert counted == len(SEEDED)


def at(minutes):
    return NOW + timedelta(minutes=minutes)


def test_every_source_can_be_read_and_a_new_town_has_nothing_waiting(conn):
    for source in SOURCES:
        conn.execute(source.query()).fetchall()
    assert len({source.kind for source in SOURCES}) == len(SOURCES)
    assert Translations(conn).waiting(1000) == []


def test_a_painting_s_title_and_form_wait_but_never_its_lines(conn):
    works = Works(conn)
    works.painting(
        "a sketch", "Noon", "the sun", "circle 1 1 1 fill #000", at(1), "workshop"
    )
    works.piece("a poem", "Moss", "Moss on the stones.", at(2), "home")
    waiting = dict(Translations(conn).waiting(1000))
    assert waiting["Noon"] == "the title of something {resident} painted of its own"
    assert waiting["a sketch"] == (
        'the form of something {resident} painted, named as in a sentence ("a sketch")'
    )
    assert waiting["Moss"] == "the title of something {resident} wrote of its own"
    assert "Moss on the stones." in waiting
    assert not any(text.startswith(("circle", "background")) for text in waiting)
    # Its subject is its own to compare, never shown, so never translated.
    assert "the sun" not in waiting


def test_the_names_of_the_writing_s_folders_wait(conn):
    works = Works(conn)
    works.piece("a poem", "Moss", "Moss on the stones.", at(1), "home")
    cabinet = Cabinet(conn)
    [moss] = cabinet.in_cabinet()
    cabinet.file(moss, "Weather", "Poems", at(2))
    waiting = dict(Translations(conn).waiting(1000))
    for name in ("Weather", "Poems"):
        assert waiting[name] == "the name of a folder {resident} keeps its writing in"


def test_a_tune_s_title_and_form_wait_but_never_its_notes(conn):
    Works(conn).tune("a lullaby", "Hush", "melody C4:4", at(1), "workshop")
    waiting = dict(Translations(conn).waiting(1000))
    assert waiting == {
        "Hush": "the title of a tune {resident} made up of its own",
        "a lullaby": (
            "the form of a tune {resident} made up, named as in a sentence "
            '("a lullaby")'
        ),
    }


def test_what_waits_is_newest_first_each_text_once_with_its_kind(conn):
    memory = Memory(conn)
    memory.add_feed(at(1), "did", "watered the herbs")
    memory.add_feed(at(5), "did", "watered the herbs")
    Letters(conn).leave(KEEPER, at(2), "Hello, Juniper!")
    Thoughts(conn).record(
        Thought(
            at(3),
            "garden",
            "The herbs look dry.",
            ("water the herbs",),
            "They need it.",
            "claude",
        )
    )
    Board(conn).pin(at(4), "wish", "a new watering can")
    assert Translations(conn).waiting(1000) == [
        ("watered the herbs", FEED),
        ("a new watering can", "something {resident} pinned on the noticeboard"),
        ("The herbs look dry.", "what {resident} considered before it chose"),
        ("They need it.", "why {resident} chose what it did"),
        ("Hello, Juniper!", "a letter from {owner} to {resident}"),
    ]


def test_a_letter_s_kind_says_who_wrote_to_whom(conn):
    letters = Letters(conn)
    first = letters.leave(KEEPER, at(1), "How are you?")
    letters.mark_read([first], at(2))
    letters.reply([first], at(3), "Dear Keeper, very well.")
    kinds = dict(Translations(conn).waiting(1000))
    assert kinds["How are you?"] == "a letter from {owner} to {resident}"
    assert kinds["Dear Keeper, very well."] == "a letter from {resident} to {owner}"


def test_a_friend_s_letter_and_the_reply_are_said_to_be_a_friend_s(conn):
    letters = Letters(conn)
    note = letters.leave("mossy-id", at(1), "Do you like frogs?")
    # Not until it has passed its check.
    assert "Do you like frogs?" not in dict(Translations(conn).waiting(1000))
    letters.screened(note, True, at(2))
    [note] = letters.unread()
    letters.mark_read([note], at(3))
    letters.reply([note], at(4), "Dear Mossy, very much.")
    kinds = dict(Translations(conn).waiting(1000))
    assert kinds["Do you like frogs?"] == "a letter from a friend to {resident}"
    assert kinds["Dear Mossy, very much."] == "a letter from {resident} to a friend"


def test_a_letter_taken_down_waits_no_more(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, at(1), "How are you?")
    letters.mark_read([note], at(2))
    reply = letters.reply([note], at(3), "Dear Keeper, very well.")
    letters.hide(note.id, at(4))
    letters.hide(reply.id, at(4))
    assert Translations(conn).waiting(1000) == []


def test_a_night_s_notes_wait_one_by_one(conn):
    Nights(conn).record(
        NOW.date(), at(1), "A quiet day.", ("Water the herbs.", "Ask about the key.")
    )
    waiting = Translations(conn).waiting(1000)
    assert ("Water the herbs.", NOTES_KIND) in waiting
    assert ("Ask about the key.", NOTES_KIND) in waiting
    assert ("A quiet day.", "{resident} looking back on its day") in waiting


def test_what_it_was_told_waits_line_by_line_and_only_the_latest(conn):
    translations = Translations(conn)
    translations.keep_told(
        at(1), "It is morning.\n\nYou are in the garden.", "a bit tired"
    )
    assert translations.waiting(1000) == [
        ("It is morning.", TOLD_KIND),
        ("You are in the garden.", TOLD_KIND),
        ("a bit tired", FEELINGS_KIND),
    ]
    translations.keep_told(at(2), "It is noon.", "")
    assert told_lines(conn) == [(at(2), "It is noon.", TOLD_KIND)]


def test_a_made_up_find_s_name_waits_but_a_listed_one_s_does_not(conn):
    finds = Finds(conn, [])
    feather = Find("a blue feather", "stream", "object", "a blue feather in the reeds")
    finds.record(feather, at(1), made_up=True)
    key = Find("a rusty key", "stream", "object", "a rusty key in the mud")
    finds.record(key, at(2))
    waiting = Translations(conn).waiting(1000)
    assert ("a blue feather", "the name of something {resident} came across") in waiting
    assert all(text != "a rusty key" for text, _ in waiting)


def test_what_is_wrong_with_a_broken_find_waits(conn):
    box = Find("a tin box", "stream", "object", "a tin box", wrong="its lid sticks")
    Finds(conn, []).record(box, at(1), made_up=True)
    waiting = dict(Translations(conn).waiting(1000))
    assert waiting["its lid sticks"].startswith(
        "what is wrong with something broken {resident} came across"
    )


def test_the_day_s_gifts_wait_made_up_or_listed(conn):
    Offerings(conn).offer(KEEPER, NOW.date(), [(CAKE, False), (FROG, True)], at(1))
    waiting = dict(Translations(conn).waiting(1000))
    assert (
        waiting["a honey cake"]
        == "the name of a gift visitors may leave for {resident}"
    )
    assert waiting["a honey cake wrapped in a fig leaf"].startswith(
        "how a gift visitors may leave for {resident} looks"
    )
    assert waiting["its key will not turn"].startswith(
        "what is wrong with something to mend visitors may leave for {resident}"
    )


def test_the_diary_and_its_crafts_wait_too(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(at(1), "The lamp was lit early.")
    crafts = Crafts(conn, TOWN)
    asked = crafts.ask(
        ProposedCraft(
            "whittling", "workshop", "I like shaping wood.", "a smooth stick"
        ),
        ["I found a smooth stick by the stream."],
        at(2),
    )
    assert asked is not None
    crafts.answer(asked.id, True, at(3))
    translations = Translations(conn, diary=diary, crafts=crafts)
    translations.track()  # as at a start, which queues the diary's entries
    waiting = translations.waiting(1000)
    assert ("The lamp was lit early.", DIARY_KIND) in waiting
    assert ("practice whittling", PRACTICE_KIND) in waiting
    assert ("whittling", "a craft {resident} asked to learn") in waiting


def test_a_diary_entry_waits_from_when_it_is_written_however_long_ago(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    translations = Translations(conn, diary=diary)
    for days in range(4):
        written = diary.write(at(1) + timedelta(days=days), f"Day {days}.")
        translations.queue_diary([written])
    assert ("Day 0.", DIARY_KIND) in translations.waiting(1000)


def test_the_owner_s_lines_wait_as_they_wrote_them_and_as_reworded(conn):
    character = Character(conn, Identity("Juniper", "raccoon"))
    character.seed((CharacterLine("Juniper mends broken things."),), at(1))
    [line] = character.owners_lines()
    words = "Juniper mends broken clocks."
    reworded = ProposedLine(words, "the lamp was lit early", line.id)
    character.revise([reworded], [], ["The lamp was lit early."], at(2))
    waiting = dict(Translations(conn).waiting(1000))
    written = "a line {owner} wrote about who {resident} is"
    assert waiting["Juniper mends broken things."] == written
    assert waiting[words] == written + ", in {resident}'s own words"


def test_a_text_in_both_languages_waits_no_more(conn):
    memory = Memory(conn)
    memory.add_feed(at(1), "did", "tidied the den")
    memory.add_feed(at(2), "did", "wound the clock")
    translations = Translations(conn)
    translations.keep(
        {
            "tidied the den": {"en": "tidied the den", "ja": "su o katazuketa"},
            # Only one language yet: it still waits.
            "wound the clock": {"ja": "tokei no neji o maita"},
        },
        NOW,
    )
    assert translations.waiting(1000) == [("wound the clock", FEED)]
    assert translations.in_language(
        ["tidied the den", "wound the clock", "x"], "ja"
    ) == {
        "tidied the den": "su o katazuketa",
        "wound the clock": "tokei no neji o maita",
    }
    assert translations.in_language(["tidied the den"], "en") == {
        "tidied the den": "tidied the den"
    }


def test_a_text_that_keeps_failing_is_let_be(conn):
    Memory(conn).add_feed(at(1), "did", "hummed")
    translations = Translations(conn)
    for _ in range(MAX_TRIES - 1):
        translations.failed(["hummed"], NOW)
    assert translations.waiting(1000) == [("hummed", FEED)]
    translations.failed(["hummed"], NOW)
    assert translations.waiting(1000) == []


def test_a_text_kept_at_last_is_no_longer_counted_as_failing(conn):
    Memory(conn).add_feed(at(1), "did", "hummed")
    translations = Translations(conn)
    translations.failed(["hummed"], NOW)
    translations.keep({"hummed": {"en": "hummed", "ja": "hanauta"}}, NOW)
    assert conn.execute("SELECT COUNT(*) FROM translation_tries").fetchone()[0] == 0


def test_as_many_as_fit_but_always_one(conn):
    memory = Memory(conn)
    memory.add_feed(at(1), "did", "a" * 30)
    memory.add_feed(at(2), "did", "b" * 30)
    memory.add_feed(at(3), "did", "c" * 30)
    translations = Translations(conn)
    assert [text for text, _ in translations.waiting(65)] == ["c" * 30, "b" * 30]
    assert [text for text, _ in translations.waiting(0)] == ["c" * 30]


def queued(conn):
    """What is in the queue of what waits to be translated, as (text, kind)."""
    rows = conn.execute("SELECT source, kind FROM untranslated").fetchall()
    return {(row[0], row[1]) for row in rows}


def test_what_was_written_before_the_start_waits_once_it_is_tracked(tmp_path):
    fresh = storage.connect(tmp_path / "fresh.sqlite3")
    try:
        Memory(fresh).add_feed(at(1), "did", "tidied the den")
        translations = Translations(fresh)
        assert ("tidied the den", FEED) not in translations.waiting(1000)
        translations.track()
        assert ("tidied the den", FEED) in translations.waiting(1000)
    finally:
        fresh.close()


def test_a_text_leaves_the_queue_once_it_is_in_every_language(conn):
    Memory(conn).add_feed(at(1), "did", "tidied the den")
    translations = Translations(conn)
    assert queued(conn) == {("tidied the den", FEED)}
    translations.keep({"tidied the den": {"ja": "su o katazuketa"}}, NOW)
    assert queued(conn) == {("tidied the den", FEED)}
    translations.keep({"tidied the den": {"en": "tidied the den"}}, NOW)
    assert queued(conn) == set()


def test_a_line_reworded_before_it_was_translated_waits_only_as_it_is_now(conn):
    character = Character(conn, Identity("Juniper", "raccoon"))
    character.seed((CharacterLine("Juniper mends broken things."),), at(1))
    [line] = character.owners_lines()
    words = "Juniper mends broken clocks."
    reworded = ProposedLine(words, "the lamp was lit early", line.id)
    character.revise([reworded], [], ["The lamp was lit early."], at(2))
    written = "a line {owner} wrote about who {resident} is"
    own = written + ", in {resident}'s own words"
    assert (words, own) in queued(conn)
    assert ("Juniper mends broken things.", own) not in queued(conn)
    assert ("Juniper mends broken things.", written) in queued(conn)


def test_what_came_of_a_forgotten_letter_waits_no_more(conn):
    note = Letters(conn).leave(KEEPER, at(1), "Mind the stove.")
    memory = Memory(conn)
    text = "read the Keeper's note about the stove"
    memory.note(at(2), "noticed", text, "home", 0.5, letter=note.id)
    assert {(text, FEED), (text, "one of {resident}'s memories")} <= queued(conn)
    memory.forget_letters([note.id])
    assert text not in {source for source, _ in queued(conn)}


def test_a_text_two_rows_hold_waits_until_neither_does(conn):
    letters, memory = Letters(conn), Memory(conn)
    first = letters.leave(KEEPER, at(1), "Hello!")
    second = letters.leave(KEEPER, at(2), "Hello again!")
    memory.add_feed(at(3), "did", "waved hello", letter=first.id)
    memory.add_feed(at(4), "did", "waved hello", letter=second.id)
    memory.forget_letters([first.id])
    assert ("waved hello", FEED) in queued(conn)
    memory.forget_letters([second.id])
    assert ("waved hello", FEED) not in queued(conn)


def test_a_note_dropped_from_a_night_waits_no_more(conn):
    nights = Nights(conn)
    notes = ("Water the herbs.", "Ask about the key.")
    nights.record(NOW.date(), at(1), "A quiet day.", notes)
    nights.record(NOW.date(), at(2), "A quiet day.", notes[:1])
    waiting = {text for text, kind in queued(conn) if kind == NOTES_KIND}
    assert waiting == {"Water the herbs."}


def test_tracking_again_changes_nothing(conn):
    Memory(conn).add_feed(at(1), "did", "tidied the den")
    triggers = (
        "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name"
    )
    before = (queued(conn), conn.execute(triggers).fetchall())
    Translations(conn).track()
    assert (queued(conn), conn.execute(triggers).fetchall()) == before


def test_finding_what_waits_reads_no_table_the_texts_are_in(conn):
    Memory(conn).add_feed(at(1), "did", "tidied the den")
    statements = []
    conn.set_trace_callback(statements.append)
    try:
        assert Translations(conn).waiting(1000) == [("tidied the den", FEED)]
    finally:
        conn.set_trace_callback(None)
    tables = {source.table for source in SOURCES}
    read = {
        table
        for statement in statements
        for table in tables
        if re.search(rf"\b{table}\b", statement)
    }
    assert statements
    assert read == set()
