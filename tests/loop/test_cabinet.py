import random
from datetime import timedelta

from loop_town import (
    AFTERNOON,
    MORNING,
    ChooseFirst,
    feed,
    make_loop,
)

from hearth.making.cabinet import MOST_TOP_FOLDERS, Cabinet
from hearth.making.works import Occasion, Works
from hearth.thinking.crafts.tidying import Filing, Renaming, Tidy
from hearth.town.clock import ManualClock

# --- Looking over its work at the gallery -----------------------------------------


def gallery_loop(conn, clock):
    loop = make_loop(
        conn,
        clock,
        ChooseFirst("look over your work"),
        works=Works(conn),
        rng=random.Random(1),
    )
    loop.world.state.location = "gallery"
    return loop


def look_over_work(conn):
    """Look over its work at the gallery, and finish."""
    clock = ManualClock(AFTERNOON)
    loop = gallery_loop(conn, clock)
    loop.step()
    assert loop.world.state.underway.move.label == "look over your work"
    clock.advance(timedelta(minutes=15))
    loop.step()


def test_at_the_gallery_it_rereads_something_of_its_own(conn):
    when = AFTERNOON - timedelta(days=3)
    Works(conn).piece(
        "a poem", "Heron", "Grey and still. It waited.", Occasion(when, "home")
    )
    look_over_work(conn)
    reread = 'reread a poem, "Heron", written 3 days ago: "Grey and still."'
    assert feed(conn, "noticed") == [reread]
    assert conn.execute("SELECT 1 FROM memories WHERE text = ?", (reread,)).fetchone()


def test_a_part_of_a_serial_reread_says_which_part_it_is(conn):
    Works(conn).start_serial(
        "The Lantern Keeper",
        "a little fiction",
        "A lamp.",
        "The Lamp",
        "It began.",
        Occasion(AFTERNOON - timedelta(days=2), "home"),
    )
    look_over_work(conn)
    assert feed(conn, "noticed") == [
        (
            'reread part 1 of "The Lantern Keeper", "The Lamp", written 2 days ago: '
            '"It began."'
        )
    ]


def test_with_nothing_written_there_is_nothing_to_look_over(conn):
    loop = gallery_loop(conn, ManualClock(AFTERNOON))
    offered = [move.label for move in loop.world.offered_moves()]
    assert "look over your work" not in offered
    Works(conn).piece("a poem", "Heron", "Grey.", Occasion(MORNING, "home"))
    offered = [move.label for move in loop.world.offered_moves()]
    assert "look over your work" in offered


# --- Tidying the cabinet as it looks over its work --------------------------------


class Tidying:
    """A tidier that makes the moves it is given, keeping what it was told."""

    def __init__(self, tidy=None):
        self.tidy_made = tidy
        self.told = []

    def tidy(self, context):
        self.told.append(context)
        return self.tidy_made


def tidy_over_work(conn, tidier):
    """Look over its work at the gallery with `tidier`, and finish."""
    clock = ManualClock(AFTERNOON)
    loop = make_loop(
        conn,
        clock,
        ChooseFirst("look over your work"),
        works=Works(conn),
        tidier=tidier,
        rng=random.Random(1),
    )
    loop.world.state.location = "gallery"
    loop.step()
    clock.advance(timedelta(minutes=15))
    loop.step()


def write(conn, *titles):
    """Pieces written that morning, each a minute after the one before."""
    works = Works(conn)
    for minute, title in enumerate(titles):
        works.piece(
            "a poem",
            title,
            f"{title} all day.",
            Occasion(MORNING + timedelta(minutes=minute), "home"),
        )


def test_looking_over_its_work_it_files_what_is_loose_as_it_chooses(conn):
    write(conn, "Heron", "Rain", "Moss")
    tidier = Tidying(
        Tidy(
            renamed=(),
            filed=(
                Filing(1, "Green things", None),
                Filing(2, "Weather", "Outdoors"),
                Filing(3, "Birds", None),
            ),
            taken_out=(),
        )
    )
    tidy_over_work(conn, tidier)
    # Told of every piece, newest first, how each begins, and its folders.
    [told] = tidier.told
    assert [(p.title, p.folder, p.start) for p in told.pieces] == [
        ("Moss", None, "Moss all day."),
        ("Rain", None, "Rain all day."),
        ("Heron", None, "Heron all day."),
    ]
    assert told.folders == ()
    cabinet = Cabinet(conn)
    folders = {folder.id: folder.name for folder in cabinet.folders()}
    assert {k.title: folders[k.folder] for k in cabinet.in_cabinet()} == {
        "Moss": "Green things",
        "Rain": "Weather",
        "Heron": "Birds",
    }
    did = (
        "tidied the writing cabinet: filed 3 pieces in its folders and made new "
        'folders called "Birds", "Green things", "Outdoors" and "Weather"'
    )
    assert did in feed(conn, "did")
    assert conn.execute("SELECT 1 FROM memories WHERE text = ?", (did,)).fetchone()


def test_with_everything_filed_and_room_to_spare_it_does_not_tidy(conn):
    write(conn, "Heron")
    cabinet = Cabinet(conn)
    [heron] = cabinet.in_cabinet()
    cabinet.file(heron, "Birds", None, MORNING)
    tidier = Tidying()
    tidy_over_work(conn, tidier)
    assert tidier.told == []
    assert not [line for line in feed(conn, "did") if "cabinet" in line]


def test_it_renames_before_filing_and_a_move_past_the_limits_is_left_out(conn):
    write(conn, "Heron", "Rain")
    cabinet = Cabinet(conn)
    heron = cabinet.in_cabinet()[1]
    cabinet.file(heron, "Birds", None, MORNING)
    for n in range(MOST_TOP_FOLDERS - 1):
        cabinet.file(heron, f"Spare {n}", None, MORNING)
    cabinet.file(heron, "Birds", None, MORNING)
    tidier = Tidying(
        Tidy(
            renamed=(Renaming("birds", None, "Feathers"), Renaming("Gone", None, "X")),
            # Under the folder's new name; and a ninth folder there is no room for.
            filed=(Filing(2, "Feathers", None), Filing(1, "Weather", None)),
            taken_out=(),
        )
    )
    tidy_over_work(conn, tidier)
    rain, heron = cabinet.in_cabinet()
    feathers = cabinet.folder_named("Feathers")
    assert feathers is not None
    assert (heron.folder, rain.folder) == (feathers.id, None)
    # The spare folders were empty, so they were let go.
    assert [folder.name for folder in cabinet.folders()] == ["Feathers"]
    assert "tidied the writing cabinet: renamed a folder" in feed(conn, "did")


def test_over_its_room_what_it_takes_out_goes_and_then_the_oldest(conn, monkeypatch):
    monkeypatch.setattr("hearth.loop.cabinet.IN_CABINET", 2)
    write(conn, "Heron", "Rain", "Moss", "Fern")
    tidier = Tidying(Tidy(renamed=(), filed=(), taken_out=(2,)))
    tidy_over_work(conn, tidier)
    [told] = tidier.told
    assert told.room == 2
    cabinet = Cabinet(conn)
    assert [kept.title for kept in cabinet.in_cabinet()] == ["Fern", "Rain"]
    assert [kept.title for kept in cabinet.archived()] == ["Moss", "Heron"]
    assert "tidied the writing cabinet: took 2 pieces out to the archive" in feed(
        conn, "did"
    )


def test_without_a_tidier_its_writing_stays_loose_and_the_oldest_go(conn, monkeypatch):
    monkeypatch.setattr("hearth.loop.cabinet.IN_CABINET", 1)
    write(conn, "Heron", "Rain")
    look_over_work(conn)
    cabinet = Cabinet(conn)
    [rain] = cabinet.in_cabinet()
    assert (rain.title, rain.folder) == ("Rain", None)
    assert [kept.title for kept in cabinet.archived()] == ["Heron"]
