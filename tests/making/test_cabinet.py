"""The gallery's cabinet (see making.cabinet): its writing as the cabinet keeps it,
the folders it files it in, and the archive."""

from datetime import timedelta

import pytest
from writing import NOW, piece, serial

from hearth.making.cabinet import (
    MOST_FOLDER_CHARS,
    MOST_IN_FOLDER,
    MOST_TOP_FOLDERS,
    Cabinet,
)
from hearth.making.works import Occasion, WorkError, Works


def test_the_cabinet_shows_the_newest_first_a_serial_once_with_all_its_parts(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    assert cabinet.in_cabinet() == []
    serial(works, at=NOW)
    piece(works, "Moss", at=NOW + timedelta(minutes=1))
    works.next_part(
        1,
        "The Bridge",
        "Then a bridge.",
        "So far.",
        Occasion(NOW + timedelta(minutes=2), "home"),
    )
    piece(works, "Rain", at=NOW + timedelta(minutes=3))
    rain, lantern, moss = cabinet.in_cabinet()
    assert (rain.serial, [part.title for part in rain.parts]) == (None, ["Rain"])
    # The serial is placed by its newest part, ahead of the piece written between.
    assert lantern.serial is not None
    assert lantern.serial.title == "The Lantern Keeper"
    assert [part.title for part in lantern.parts] == ["The Lamp", "The Bridge"]
    assert [part.title for part in moss.parts] == ["Moss"]


def listing(conn, cabinet):
    """How many statements listing the cabinet and its archive runs."""
    ran = []
    conn.set_trace_callback(ran.append)
    cabinet.in_cabinet()
    cabinet.archived()
    conn.set_trace_callback(None)
    return len(ran)


def test_the_cabinet_is_listed_in_as_many_queries_however_many_serials(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    serial(works, "One", at=NOW)
    one_serial = listing(conn, cabinet)
    works.put_down(1, NOW)
    serial(works, "Two", at=NOW + timedelta(minutes=1))
    serial(works, "Three", at=NOW + timedelta(minutes=2))
    cabinet.take_out(cabinet.in_cabinet()[-1])
    assert len(cabinet.in_cabinet()) == len(cabinet.archived()) + 1 == 2
    assert listing(conn, cabinet) == one_serial


def test_past_so_many_the_oldest_go_to_the_archive_a_serial_counting_as_one(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    serial(works, at=NOW)
    for minute in range(1, 4):
        works.next_part(
            1,
            f"Part {minute}",
            "More.",
            "So far.",
            Occasion(NOW + timedelta(minutes=minute), "home"),
        )
    for minute in range(4, 8):
        piece(works, f"Piece {minute}", at=NOW + timedelta(minutes=minute))
    assert cabinet.archive_oldest(5) == []
    assert len(cabinet.in_cabinet()) == 5
    [lantern] = cabinet.archive_oldest(4)
    assert lantern.title == "The Lantern Keeper"
    assert [kept.title for kept in cabinet.in_cabinet()] == [
        "Piece 7",
        "Piece 6",
        "Piece 5",
        "Piece 4",
    ]
    # Every part of it, in the archive, where it may still be read.
    [archived] = cabinet.archived()
    assert [part.title for part in archived.parts] == [
        "The Lamp",
        "Part 1",
        "Part 2",
        "Part 3",
    ]
    assert all(part.archived for part in archived.parts)


def test_writing_is_filed_in_folders_it_names_a_serial_whole(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    serial(works, at=NOW)
    piece(works, "Moss", at=NOW + timedelta(minutes=1))
    piece(works, "Rain", at=NOW + timedelta(minutes=2))
    rain, moss, lantern = cabinet.in_cabinet()
    assert (rain.folder, moss.folder, lantern.folder) == (None, None, None)
    poems = cabinet.file(moss, "Poems", None, NOW)
    # The same folder by its name, but for case, spaces and marks.
    assert cabinet.file(rain, " poems! ", None, NOW) == poems
    weather = cabinet.file(rain, "Weather", "Poems", NOW)
    assert weather.inside == poems.id
    cabinet.file(lantern, "Tales of mine", None, NOW)
    rain, moss, lantern = cabinet.in_cabinet()
    assert (moss.folder, rain.folder) == (poems.id, weather.id)
    assert {part.folder for part in lantern.parts} == {lantern.folder}
    assert [folder.name for folder in cabinet.folders()] == [
        "Poems",
        "Tales of mine",
        "Weather",
    ]
    # A new part goes in with the rest.
    part = works.next_part(
        1,
        "The Bridge",
        "A bridge.",
        "So far.",
        Occasion(NOW + timedelta(minutes=3), "home"),
    )
    assert part.folder == lantern.folder


def test_a_folder_s_name_is_cut_at_a_word_to_fit_and_renamed_if_free(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    moss = piece(works)
    [kept] = cabinet.in_cabinet()
    long = cabinet.file(kept, "Poems about moss and the rain on stones", None, NOW)
    assert long.name == "Poems about moss and the"
    assert len(long.name) <= MOST_FOLDER_CHARS
    cabinet.file(kept, "Rain", None, NOW)
    with pytest.raises(WorkError):
        cabinet.rename_folder(long, "rain")
    renamed = cabinet.rename_folder(long, "Moss")
    assert renamed.name == "Moss"
    assert [folder.name for folder in cabinet.folders()] == ["Moss", "Rain"]
    assert moss.folder is None


def test_folders_are_kept_to_so_many_and_two_levels_deep(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    piece(works)
    [kept] = cabinet.in_cabinet()
    for n in range(MOST_TOP_FOLDERS):
        cabinet.file(kept, f"Top {n}", None, NOW)
    with pytest.raises(WorkError):
        cabinet.file(kept, "One too many", None, NOW)
    for n in range(MOST_IN_FOLDER):
        inner = cabinet.file(kept, f"Inner {n}", "Top 0", NOW)
    with pytest.raises(WorkError):
        cabinet.file(kept, "One too many", "Top 0", NOW)
    # Never deeper: a folder inside one is not at the top to put another in.
    with pytest.raises(WorkError):
        cabinet.file(kept, "Deeper", inner.name, NOW)
    # Refused, nothing was made, and it stayed where it was.
    assert len(cabinet.folders()) == MOST_TOP_FOLDERS + MOST_IN_FOLDER
    [kept] = cabinet.in_cabinet()
    assert kept.folder == inner.id


def test_empty_folders_are_let_go_those_inside_first(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    piece(works, "Moss")
    piece(works, "Rain", at=NOW + timedelta(minutes=1))
    rain, moss = cabinet.in_cabinet()
    cabinet.file(moss, "Weather", "Poems", NOW)
    cabinet.file(rain, "Kept", None, NOW)
    cabinet.file(rain, "Drafts", None, NOW)
    kept = [folder for folder in cabinet.folders() if folder.name == "Kept"]
    assert cabinet.drop_empty_folders() == kept
    cabinet.take_out(moss)
    dropped = cabinet.drop_empty_folders()
    assert [folder.name for folder in dropped] == ["Weather", "Poems"]
    assert [folder.name for folder in cabinet.folders()] == ["Drafts"]


def test_taken_out_to_the_archive_and_brought_back_by_filing(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    piece(works, "Moss")
    [moss] = cabinet.in_cabinet()
    cabinet.file(moss, "Poems", None, NOW)
    cabinet.take_out(moss)
    assert cabinet.in_cabinet() == []
    [archived] = cabinet.archived()
    assert (archived.folder, archived.parts[0].archived) == (None, True)
    cabinet.file(archived, "Poems", None, NOW)
    assert cabinet.archived() == []
    assert cabinet.in_cabinet()[0].folder is not None


def test_a_serial_taken_out_comes_back_loose_when_it_goes_on(conn):
    works, cabinet = Works(conn), Cabinet(conn)
    serial(works, at=NOW)
    [lantern] = cabinet.in_cabinet()
    cabinet.file(lantern, "Fiction", None, NOW)
    cabinet.take_out(cabinet.in_cabinet()[0])
    part = works.next_part(
        1,
        "The Bridge",
        "A bridge.",
        "So far.",
        Occasion(NOW + timedelta(minutes=1), "home"),
    )
    assert (part.folder, part.archived) == (None, False)
    assert cabinet.archived() == []
    [back] = cabinet.in_cabinet()
    assert [(p.title, p.folder, p.archived) for p in back.parts] == [
        ("The Lamp", None, False),
        ("The Bridge", None, False),
    ]
