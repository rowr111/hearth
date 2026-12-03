"""What the resident makes (see making.works): its pieces and serials, and the
limits kept on them in code, whatever the writer says."""

import random
from datetime import datetime, timedelta

import pytest

from hearth.making.paintings import MOST_A_DAY as MOST_PAINTED_A_DAY
from hearth.making.paintings import MOST_SUBJECT_CHARS
from hearth.making.tunes import IN_JUKEBOX, MOST_REWORKINGS
from hearth.making.tunes import MOST_A_DAY as MOST_PLAYED_A_DAY
from hearth.making.works import (
    FINISHED,
    FRAMES,
    LET_GO,
    LET_GO_AFTER,
    MOST_A_DAY,
    MOST_FOLDER_CHARS,
    MOST_FORM_CHARS,
    MOST_IN_FOLDER,
    MOST_OPEN,
    MOST_PARTS,
    MOST_TITLE_CHARS,
    MOST_TOP_FOLDERS,
    MOST_WORDS,
    MUSIC,
    PAINTING,
    PUT_DOWN,
    TITLES_COMPARED,
    WORDS_KEPT,
    WRITING,
    WorkError,
    Works,
    room_in_a_real_day,
)
from hearth.resident.interests import Interests

# A town morning, after the day began at 4 am.
NOW = datetime(2026, 11, 27, 9).astimezone()


def piece(works, title="Moss", at=NOW, body="Moss on the stones."):
    return works.piece("a poem", title, body, at, "home")


def serial(works, title="The Lantern Keeper", at=NOW, first="The Lamp"):
    return works.start_serial(
        title, "a little fiction", "A lamp is lit.", first, "It began.", at, "home"
    )


def test_a_piece_is_kept_as_written(conn):
    works = Works(conn)
    work = works.piece(" a poem ", " Moss ", " Moss on the stones.\n", NOW, "home")
    assert (work.kind, work.form, work.title, work.body) == (
        "writing",
        "a poem",
        "Moss",
        "Moss on the stones.",
    )
    assert (work.serial, work.part) == (None, None)
    assert works.latest(5) == [work]
    assert works.made_on(NOW.date()) == [work]


def test_a_piece_a_little_over_what_it_is_asked_for_is_kept(conn):
    work = Works(conn).piece("a poem", "Moss", "word " * (MOST_WORDS + 50), NOW, "home")
    assert len(work.body.split()) == MOST_WORDS + 50


@pytest.mark.parametrize(
    ("form", "title", "body", "why"),
    [
        ("a poem", "", "Words.", "A title cannot be empty"),
        ("a poem", "x" * 81, "Words.", "at most 80"),
        ("", "Moss", "Words.", "A form cannot be empty"),
        ("x" * 41, "Moss", "Words.", "at most 40"),
        ("a poem", "Moss", "   ", "needs some words"),
        ("a poem", "Moss", "word " * (WORDS_KEPT + 1), f"over {WORDS_KEPT}"),
    ],
)
def test_a_piece_empty_or_too_long_is_not_kept(conn, form, title, body, why):
    works = Works(conn)
    with pytest.raises(WorkError, match=why):
        works.piece(form, title, body, NOW, "home")
    assert works.latest(5) == []


def test_a_title_used_lately_is_not_used_again(conn):
    works = Works(conn)
    piece(works, "Moss, after Rain")
    with pytest.raises(WorkError, match="written lately"):
        piece(works, "moss after rain!")
    serial(works)
    with pytest.raises(WorkError, match="written lately"):
        piece(works, "The lantern keeper")
    # A part's own title may come again: "The Lamp" begins the serial above.
    works.next_part(1, "The Lamp", "Again.", "It goes on.", NOW, "home")
    # Long enough ago, a title is free again.
    for number in range(TITLES_COMPARED):
        piece(works, f"Piece {number}", at=NOW + timedelta(minutes=number + 1))
    piece(works, "Moss after rain", at=NOW + timedelta(hours=1))


def test_it_has_so_many_goes_at_the_desk_a_town_day_kept_or_not(conn):
    works = Works(conn)
    for number in range(MOST_A_DAY):
        assert works.room_today(NOW)
        works.went(WRITING, NOW + timedelta(minutes=number))
    assert not works.room_today(NOW)
    # What it kept does not count of itself: its goes do.
    assert works.latest(5) == []
    # The town day ends at 4 am, not midnight.
    late = NOW.replace(hour=23, minute=30)
    assert not works.room_today(late)
    assert works.room_today(late + timedelta(hours=5))


def test_a_serial_goes_on_a_part_at_a_time_with_its_summary(conn):
    works = Works(conn)
    first = serial(works)
    assert (first.serial, first.part, first.form) == (1, 1, "a little fiction")
    second = works.next_part(
        1, "The Bridge", "Then the bridge.", "A lamp, a bridge.", NOW, "garden"
    )
    assert (second.part, second.form, second.place) == (2, "a little fiction", "garden")
    [open_serial] = works.open_serials()
    assert (open_serial.title, open_serial.parts, open_serial.summary) == (
        "The Lantern Keeper",
        2,
        "A lamp, a bridge.",
    )
    assert [part.title for part in works.parts(1)] == ["The Lamp", "The Bridge"]
    works.next_part(1, "The End", "And so.", "All of it.", NOW, "home", finished=True)
    ended = works.serial(1)
    assert ended is not None
    assert (ended.ended, ended.parts) == (FINISHED, 3)
    assert works.open_serials() == []
    with pytest.raises(WorkError, match="not open"):
        works.next_part(1, "More", "More.", "More.", NOW, "home")


def test_so_many_serials_are_open_at_once(conn):
    works = Works(conn)
    for number in range(MOST_OPEN):
        serial(works, f"Serial {number}")
    with pytest.raises(WorkError, match="open already"):
        serial(works, "One too many")
    assert len(works.open_serials()) == MOST_OPEN


def test_a_serial_ends_with_its_last_part_allowed(conn):
    works = Works(conn)
    serial(works)
    for part in range(2, MOST_PARTS + 1):
        works.next_part(1, f"Part {part}", "On.", "On and on.", NOW, "home")
    ended = works.serial(1)
    assert ended is not None
    assert (ended.parts, ended.ended) == (MOST_PARTS, FINISHED)


def test_a_serial_can_be_put_down_or_is_let_go_when_left(conn):
    works = Works(conn)
    serial(works, "Put Down")
    serial(works, "Left", at=NOW + timedelta(days=1))
    put = works.put_down(1, NOW)
    assert put is not None
    assert put.ended == PUT_DOWN
    assert works.put_down(1, NOW) is None
    assert works.let_go(NOW + LET_GO_AFTER) == []
    [let_go] = works.let_go(NOW + timedelta(days=1) + LET_GO_AFTER)
    assert (let_go.title, let_go.ended) == ("Left", LET_GO)
    # Its parts are kept.
    assert [part.title for part in works.parts(2)] == ["The Lamp"]


def test_one_older_piece_is_any_but_the_latest(conn):
    works = Works(conn)
    assert works.one_older(random.Random(1), skip=1) is None
    piece(works, "One")
    assert works.one_older(random.Random(1), skip=1) is None
    piece(works, "Two", at=NOW + timedelta(minutes=1))
    piece(works, "Three", at=NOW + timedelta(minutes=2))
    seen = {
        older.title
        for seed in range(20)
        if (older := works.one_older(random.Random(seed), skip=1))
    }
    assert seen == {"One", "Two"}
    assert [work.title for work in works.latest(2)] == ["Three", "Two"]


def test_the_cabinet_shows_the_newest_first_a_serial_once_with_all_its_parts(conn):
    works = Works(conn)
    assert works.in_cabinet() == []
    serial(works, at=NOW)
    piece(works, "Moss", at=NOW + timedelta(minutes=1))
    works.next_part(
        1, "The Bridge", "Then a bridge.", "So far.", NOW + timedelta(minutes=2), "home"
    )
    piece(works, "Rain", at=NOW + timedelta(minutes=3))
    rain, lantern, moss = works.in_cabinet()
    assert (rain.serial, [part.title for part in rain.parts]) == (None, ["Rain"])
    # The serial is placed by its newest part, ahead of the piece written between.
    assert lantern.serial is not None
    assert lantern.serial.title == "The Lantern Keeper"
    assert [part.title for part in lantern.parts] == ["The Lamp", "The Bridge"]
    assert [part.title for part in moss.parts] == ["Moss"]


def test_past_so_many_the_oldest_go_to_the_archive_a_serial_counting_as_one(conn):
    works = Works(conn)
    serial(works, at=NOW)
    for minute in range(1, 4):
        works.next_part(
            1,
            f"Part {minute}",
            "More.",
            "So far.",
            NOW + timedelta(minutes=minute),
            "home",
        )
    for minute in range(4, 8):
        piece(works, f"Piece {minute}", at=NOW + timedelta(minutes=minute))
    assert works.archive_oldest(5) == []
    assert len(works.in_cabinet()) == 5
    [lantern] = works.archive_oldest(4)
    assert lantern.title == "The Lantern Keeper"
    assert [kept.title for kept in works.in_cabinet()] == [
        "Piece 7",
        "Piece 6",
        "Piece 5",
        "Piece 4",
    ]
    # Every part of it, in the archive, where it may still be read.
    [archived] = works.archived()
    assert [part.title for part in archived.parts] == [
        "The Lamp",
        "Part 1",
        "Part 2",
        "Part 3",
    ]
    assert all(part.archived for part in archived.parts)


def test_writing_is_filed_in_folders_it_names_a_serial_whole(conn):
    works = Works(conn)
    serial(works, at=NOW)
    piece(works, "Moss", at=NOW + timedelta(minutes=1))
    piece(works, "Rain", at=NOW + timedelta(minutes=2))
    rain, moss, lantern = works.in_cabinet()
    assert (rain.folder, moss.folder, lantern.folder) == (None, None, None)
    poems = works.file(moss, "Poems", None, NOW)
    # The same folder by its name, but for case, spaces and marks.
    assert works.file(rain, " poems! ", None, NOW) == poems
    weather = works.file(rain, "Weather", "Poems", NOW)
    assert weather.inside == poems.id
    works.file(lantern, "Tales of mine", None, NOW)
    rain, moss, lantern = works.in_cabinet()
    assert (moss.folder, rain.folder) == (poems.id, weather.id)
    assert {part.folder for part in lantern.parts} == {lantern.folder}
    assert [folder.name for folder in works.folders()] == [
        "Poems",
        "Tales of mine",
        "Weather",
    ]
    # A new part goes in with the rest.
    part = works.next_part(
        1, "The Bridge", "A bridge.", "So far.", NOW + timedelta(minutes=3), "home"
    )
    assert part.folder == lantern.folder


def test_a_folder_s_name_is_cut_at_a_word_to_fit_and_renamed_if_free(conn):
    works = Works(conn)
    moss = piece(works)
    [kept] = works.in_cabinet()
    long = works.file(kept, "Poems about moss and the rain on stones", None, NOW)
    assert long.name == "Poems about moss and the"
    assert len(long.name) <= MOST_FOLDER_CHARS
    works.file(kept, "Rain", None, NOW)
    with pytest.raises(WorkError):
        works.rename_folder(long, "rain")
    renamed = works.rename_folder(long, "Moss")
    assert renamed.name == "Moss"
    assert [folder.name for folder in works.folders()] == ["Moss", "Rain"]
    assert moss.folder is None


def test_folders_are_kept_to_so_many_and_two_levels_deep(conn):
    works = Works(conn)
    piece(works)
    [kept] = works.in_cabinet()
    for n in range(MOST_TOP_FOLDERS):
        works.file(kept, f"Top {n}", None, NOW)
    with pytest.raises(WorkError):
        works.file(kept, "One too many", None, NOW)
    for n in range(MOST_IN_FOLDER):
        inner = works.file(kept, f"Inner {n}", "Top 0", NOW)
    with pytest.raises(WorkError):
        works.file(kept, "One too many", "Top 0", NOW)
    # Never deeper: a folder inside one is not at the top to put another in.
    with pytest.raises(WorkError):
        works.file(kept, "Deeper", inner.name, NOW)
    # Refused, nothing was made, and it stayed where it was.
    assert len(works.folders()) == MOST_TOP_FOLDERS + MOST_IN_FOLDER
    [kept] = works.in_cabinet()
    assert kept.folder == inner.id


def test_empty_folders_are_let_go_those_inside_first(conn):
    works = Works(conn)
    piece(works, "Moss")
    piece(works, "Rain", at=NOW + timedelta(minutes=1))
    rain, moss = works.in_cabinet()
    works.file(moss, "Weather", "Poems", NOW)
    works.file(rain, "Kept", None, NOW)
    works.file(rain, "Drafts", None, NOW)
    kept = [folder for folder in works.folders() if folder.name == "Kept"]
    assert works.drop_empty_folders() == kept
    works.take_out(moss)
    dropped = works.drop_empty_folders()
    assert [folder.name for folder in dropped] == ["Weather", "Poems"]
    assert [folder.name for folder in works.folders()] == ["Drafts"]


def test_taken_out_to_the_archive_and_brought_back_by_filing(conn):
    works = Works(conn)
    piece(works, "Moss")
    [moss] = works.in_cabinet()
    works.file(moss, "Poems", None, NOW)
    works.take_out(moss)
    assert works.in_cabinet() == []
    [archived] = works.archived()
    assert (archived.folder, archived.parts[0].archived) == (None, True)
    works.file(archived, "Poems", None, NOW)
    assert works.archived() == []
    assert works.in_cabinet()[0].folder is not None


def test_a_serial_taken_out_comes_back_loose_when_it_goes_on(conn):
    works = Works(conn)
    serial(works, at=NOW)
    [lantern] = works.in_cabinet()
    works.file(lantern, "Fiction", None, NOW)
    works.take_out(works.in_cabinet()[0])
    part = works.next_part(
        1, "The Bridge", "A bridge.", "So far.", NOW + timedelta(minutes=1), "home"
    )
    assert (part.folder, part.archived) == (None, False)
    assert works.archived() == []
    [back] = works.in_cabinet()
    assert [(p.title, p.folder, p.archived) for p in back.parts] == [
        ("The Lamp", None, False),
        ("The Bridge", None, False),
    ]


PAINTED = "background #e9eef2\ncircle 760 220 80 fill #f2c14e"


def painting(works, title="The Pond", at=NOW, subject="the pond at dusk"):
    return works.painting("a sketch", title, subject, PAINTED, at, "workshop")


def test_a_painting_is_kept_with_its_subject(conn):
    works = Works(conn)
    work = works.painting(
        " a sketch ", " The Pond ", " the pond ", PAINTED, NOW, "workshop"
    )
    assert (work.kind, work.form, work.title, work.subject) == (
        PAINTING,
        "a sketch",
        "The Pond",
        "the pond",
    )
    assert works.paintings(5) == [work]
    assert works.painting_numbers() == [work.id]
    assert works.painted_on(NOW.date()) == [work]


@pytest.mark.parametrize(
    ("form", "title", "subject"),
    [
        ("", "The Pond", "the pond"),
        ("a sketch", " ", "the pond"),
        ("a sketch", "The Pond", ""),
    ],
)
def test_a_painting_needs_its_form_title_and_subject(conn, form, title, subject):
    with pytest.raises(WorkError):
        Works(conn).painting(form, title, subject, PAINTED, NOW, "workshop")


def test_a_long_form_title_or_subject_is_cut_at_a_word_to_fit(conn):
    subject = "the heron standing very still at the edge of the pond, " * 3
    work = Works(conn).painting(
        "a quick study " * 10, "Heron " * 30, subject, PAINTED, NOW, "workshop"
    )
    assert work.subject == "the heron standing very still at the edge of the pond, the"
    assert len(work.subject) <= MOST_SUBJECT_CHARS
    # Each cut at its last whole word that fits.
    assert work.title == " ".join(["Heron"] * (MOST_TITLE_CHARS // len("Heron ")))
    assert work.form == "a quick study a quick study a quick"
    assert len(work.form) <= MOST_FORM_CHARS


def test_one_long_word_is_cut_where_it_must_be(conn):
    work = Works(conn).painting(
        "a sketch", "The Pond", "x" * (MOST_SUBJECT_CHARS + 5), PAINTED, NOW, "home"
    )
    assert work.subject == "x" * MOST_SUBJECT_CHARS


def test_a_painting_takes_no_title_of_one_painted_lately(conn):
    works = Works(conn)
    painting(works)
    with pytest.raises(WorkError):
        painting(works, title="the pond!", at=NOW + timedelta(minutes=1))
    # A piece of writing may still have it.
    piece(works, title="The Pond")


def test_its_writing_and_its_paintings_are_kept_apart(conn):
    works = Works(conn)
    written = piece(works)
    painted = painting(works, at=NOW + timedelta(minutes=1))
    assert works.latest(5) == [written]
    assert works.made_on(NOW.date()) == [written]
    assert [kept.parts for kept in works.in_cabinet()] == [(written,)]
    assert works.one_older(random.Random(1), skip=0) == written
    assert works.paintings(5) == [painted]
    assert works.painted_on(NOW.date()) == [painted]
    # Goes at the easel never count against how much it may write in a day, nor
    # goes at the desk against how much it may paint.
    for minute in range(MOST_A_DAY):
        works.went(PAINTING, NOW + timedelta(minutes=minute))
    assert works.room_today(NOW)
    for minute in range(MOST_A_DAY):
        works.went(WRITING, NOW + timedelta(hours=1, minutes=minute))
    assert not works.room_today(NOW)
    assert not works.room_to_paint(NOW + timedelta(hours=2), lambda moment: moment)


def test_it_has_so_many_goes_at_the_easel_a_real_day_kept_or_not(conn):
    works = Works(conn)
    for hour in range(MOST_PAINTED_A_DAY):
        assert works.room_to_paint(NOW + timedelta(hours=hour), lambda moment: moment)
        works.went(PAINTING, NOW + timedelta(hours=hour))
    later = NOW + timedelta(hours=MOST_PAINTED_A_DAY)
    assert not works.room_to_paint(later, lambda moment: moment)
    assert works.room_to_paint(later + timedelta(days=1), lambda moment: moment)
    # What it kept does not count of itself: its goes do.
    assert works.paintings(5) == []


def test_goes_are_counted_by_the_real_day_however_fast_the_town_runs():
    at = datetime(2026, 12, 2, 10).astimezone()

    # At four times the real pace, a town day is a quarter of a real one.
    def real_time(town: datetime) -> datetime:
        return at + (town - at) / 4

    goes = [at - timedelta(hours=h) for h in range(2)]
    assert room_in_a_real_day(goes, 3, at, real_time)
    goes.append(at - timedelta(hours=3))
    assert not room_in_a_real_day(goes, 3, at, real_time)
    # Eight town hours on is only two real hours on: still the same real day.
    assert not room_in_a_real_day(goes, 3, at + timedelta(hours=8), real_time)
    # The next real day, there is room again.
    assert room_in_a_real_day(goes, 3, at + timedelta(days=4), real_time)


TUNE = "sound bell\ntempo 92\nmelody E5:1 G5:1 A5:2"


def tune(works, title="Rain on the Roof", at=NOW):
    return works.tune("a lullaby", title, TUNE, at, "workshop")


def test_a_tune_is_kept_as_its_text(conn):
    works = Works(conn)
    work = works.tune(" a lullaby ", " Rain on the Roof ", TUNE, NOW, "workshop")
    assert (work.kind, work.form, work.title, work.body) == (
        MUSIC,
        "a lullaby",
        "Rain on the Roof",
        TUNE,
    )
    assert (work.subject, work.slot) == (None, None)
    assert works.tunes(5) == [work]


def test_a_tune_needs_its_form_and_title_and_a_long_one_is_cut_to_fit(conn):
    works = Works(conn)
    with pytest.raises(WorkError):
        works.tune("", "Rain", TUNE, NOW, "workshop")
    with pytest.raises(WorkError):
        works.tune("a lullaby", " ", TUNE, NOW, "workshop")
    work = works.tune("a lullaby " * 10, "Rain " * 30, TUNE, NOW, "workshop")
    assert len(work.form) <= MOST_FORM_CHARS
    assert work.title == " ".join(["Rain"] * (MOST_TITLE_CHARS // len("Rain ")))


def test_a_tune_takes_no_title_of_one_played_lately(conn):
    works = Works(conn)
    tune(works)
    with pytest.raises(WorkError):
        tune(works, title="rain on the roof!", at=NOW + timedelta(minutes=1))
    # A painting may still have it.
    painting(works, title="Rain on the Roof")
    # And one played long enough ago may have it again.
    for minute in range(TITLES_COMPARED):
        tune(works, title=f"Tune {minute}", at=NOW + timedelta(minutes=minute + 2))
    tune(works, at=NOW + timedelta(hours=1))


def test_its_tunes_are_newest_first_and_kept_apart(conn):
    works = Works(conn)
    first = tune(works)
    painted = painting(works, at=NOW + timedelta(minutes=1))
    second = tune(works, title="Moss", at=NOW + timedelta(minutes=2))
    assert works.tunes(5) == [second, first]
    assert works.tunes(1) == [second]
    assert works.paintings(5) == [painted]
    assert works.latest(5) == []
    # By the town day each was played on, in order.
    assert works.played_on(NOW.date()) == [first, second]
    assert works.played_on(NOW.date() + timedelta(days=1)) == []
    assert works.painted_on(NOW.date()) == [painted]


def rework(works, before, title="Rain on the Roof", minutes=1):
    return works.tune(
        "a lullaby",
        title,
        TUNE,
        before.made_at + timedelta(minutes=minutes),
        "workshop",
        before=before,
    )


def test_a_tune_reworked_is_a_new_version_linked_to_the_one_before(conn):
    works = Works(conn)
    first = tune(works)
    other = tune(works, title="Moss", at=NOW + timedelta(minutes=1))
    # It may keep its own title, though it was played lately.
    second = rework(works, first, minutes=2)
    assert (second.before, second.reworked) == (first.id, 1)
    third = rework(works, second, title="Rain, Again")
    assert (third.before, third.reworked) == (second.id, 2)
    # Its tunes list each once, by its latest version, newest first.
    assert works.tunes(5) == [third, other]
    assert works.versions(third) == [second, first]
    assert works.versions(first) == []
    # Every version is kept, and was played on its day.
    assert works.played_on(NOW.date()) == [first, other, second, third]
    # Another tune's title, played lately, is still not its to take.
    with pytest.raises(WorkError):
        rework(works, third, title="Moss")


def test_only_a_tune_s_latest_version_is_reworked_and_so_many_times(conn):
    works = Works(conn)
    first = tune(works)
    second = rework(works, first)
    with pytest.raises(WorkError):
        rework(works, first)
    with pytest.raises(WorkError):
        rework(works, painting(works))
    latest = second
    for _ in range(MOST_REWORKINGS - 1):
        latest = rework(works, latest)
    assert latest.reworked == MOST_REWORKINGS
    with pytest.raises(WorkError):
        rework(works, latest)


def test_it_may_rework_any_tune_but_one_reworked_on_its_last_go(conn):
    works = Works(conn)
    first = tune(works)
    other = tune(works, title="Moss", at=NOW + timedelta(minutes=1))
    assert works.to_rework() == [other, first]
    # Made up new, its last tune may be reworked next; reworked, it may not.
    second = rework(works, first, minutes=5)
    assert works.to_rework() == [other]
    newest = tune(works, title="Fern", at=NOW + timedelta(minutes=10))
    assert works.to_rework() == [newest, second, other]
    # Nor one reworked as many times as a tune may be.
    latest = second
    for minutes in range(MOST_REWORKINGS - 1):
        latest = rework(works, latest, minutes=20 + minutes)
    tune(works, title="Bark", at=NOW + timedelta(hours=2))
    assert latest not in works.to_rework()


def test_it_has_so_many_goes_at_the_keyboard_a_real_day_kept_or_not(conn):
    works = Works(conn)
    for hour in range(MOST_PLAYED_A_DAY):
        assert works.room_to_play(NOW + timedelta(hours=hour), lambda moment: moment)
        works.went(MUSIC, NOW + timedelta(hours=hour))
    later = NOW + timedelta(hours=MOST_PLAYED_A_DAY)
    assert not works.room_to_play(later, lambda moment: moment)
    assert works.room_to_play(later + timedelta(days=1), lambda moment: moment)
    # Goes at the keyboard leave the easel's and the desk's alone.
    assert works.room_to_paint(later, lambda moment: moment)
    assert works.room_today(later)
    assert works.tunes(5) == []


def test_a_painting_hangs_in_a_frame_one_to_a_frame_the_rest_in_storage(conn):
    works = Works(conn)
    pond = painting(works)
    moon = painting(works, "The Moon", NOW + timedelta(minutes=1), "the moon")
    assert works.shown(PAINTING) == {}
    assert [work.title for work in works.put_away(PAINTING)] == [
        "The Moon",
        "The Pond",
    ]
    assert works.put_up(pond.id, PAINTING, 3) is None
    assert {frame: work.title for frame, work in works.shown(PAINTING).items()} == {
        3: "The Pond"
    }
    assert [work.title for work in works.put_away(PAINTING)] == ["The Moon"]
    # Hung in its place, what was there goes to storage.
    down = works.put_up(moon.id, PAINTING, 3)
    assert down is not None and down.title == "The Pond"
    assert works.shown(PAINTING)[3].title == "The Moon"
    assert [work.title for work in works.put_away(PAINTING)] == ["The Pond"]
    # Moved to another frame, it leaves the first free.
    assert works.put_up(moon.id, PAINTING, FRAMES) is None
    assert list(works.shown(PAINTING)) == [FRAMES]


def test_only_a_painting_hangs_and_only_in_a_frame_there_is(conn):
    works = Works(conn)
    written = piece(works)
    painted = painting(works)
    for work_id, kind, frame in (
        (written.id, PAINTING, 1),
        (written.id, WRITING, 1),
        (painted.id, PAINTING, 0),
        (painted.id, PAINTING, FRAMES + 1),
        (painted.id, MUSIC, 1),
    ):
        with pytest.raises(WorkError):
            works.put_up(work_id, kind, frame)
    assert works.shown(PAINTING) == {}


def test_a_tune_goes_in_the_jukebox_one_to_a_place_the_rest_in_the_crate(conn):
    works = Works(conn)
    rain = tune(works)
    moss = tune(works, title="Moss", at=NOW + timedelta(minutes=1))
    assert works.put_up(rain.id, MUSIC, IN_JUKEBOX) is None
    assert {place: work.title for place, work in works.shown(MUSIC).items()} == {
        IN_JUKEBOX: "Rain on the Roof"
    }
    assert [work.title for work in works.put_away(MUSIC)] == ["Moss"]
    # Its places are its own: a painting in a frame of the same number is no matter.
    pond = painting(works)
    works.put_up(pond.id, PAINTING, 1)
    assert works.put_up(moss.id, MUSIC, 1) is None
    assert set(works.shown(MUSIC)) == {1, IN_JUKEBOX}
    assert works.shown(PAINTING)[1].title == "The Pond"
    with pytest.raises(WorkError):
        works.put_up(moss.id, MUSIC, IN_JUKEBOX + 1)


def test_a_reworking_takes_its_tune_s_place_in_the_jukebox(conn):
    works = Works(conn)
    first = tune(works)
    works.put_up(first.id, MUSIC, 4)
    second = rework(works, first)
    assert second.slot == 4
    assert works.shown(MUSIC) == {4: second}
    # The earlier version is never in the crate, nor shown again.
    assert works.put_away(MUSIC) == []
    with pytest.raises(WorkError):
        works.put_up(first.id, MUSIC, 5)
    # A reworking of a tune in the crate stays in the crate.
    other = tune(works, title="Moss", at=NOW + timedelta(minutes=5))
    again = rework(works, other, title="Moss Again", minutes=6)
    assert again.slot is None
    assert works.put_away(MUSIC) == [again]


# --- Gone out into the world ------------------------------------------------------


def test_what_has_gone_out_about_an_interest_is_counted_each_work_once(conn):
    interests = Interests(conn, names=["Juniper"])
    interests.seed(["moths", "kites"], NOW)
    moths, kites = (interest.id for interest in interests.active(NOW.date()))
    works = Works(conn)
    # Writing goes into the cabinet as it is written, so out into the world.
    works.piece("a poem", "Moss", "Moss on the stones.", NOW, "home", interest=moths)
    # A painting goes out once it is hung, and stays out once taken down.
    pond = works.painting(
        "a sketch", "The Pond", "the pond", PAINTED, NOW, "workshop", interest=moths
    )
    assert works.gone_out_about(moths) == 1
    works.put_up(pond.id, PAINTING, 1)
    assert works.gone_out_about(moths) == 2
    # A serial counts once, however many parts it has.
    first = works.start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp is lit.",
        "The Lamp",
        "It began.",
        NOW,
        "home",
        interest=moths,
    )
    assert first.serial is not None
    works.next_part(
        first.serial,
        "The Bridge",
        "Then the bridge.",
        "A lamp is lit, and a bridge is crossed.",
        NOW + timedelta(minutes=1),
        "home",
        interest=moths,
    )
    assert works.gone_out_about(moths) == 3
    # A tune goes out in the jukebox, and its reworkings count with it.
    rain = works.tune(
        "a lullaby", "Rain on the Roof", TUNE, NOW, "workshop", interest=moths
    )
    assert works.gone_out_about(moths) == 3
    works.put_up(rain.id, MUSIC, 1)
    again = works.tune(
        "a lullaby",
        "Rain on the Roof",
        TUNE,
        NOW + timedelta(minutes=2),
        "workshop",
        before=rain,
        interest=moths,
    )
    assert again.slot == 1
    assert works.gone_out_about(moths) == 4
    assert works.gone_out_about(kites) == 0
