import random
from datetime import timedelta

from loop_town import (
    AFTERNOON,
    MORNING,
    TOWN,
    ChooseFirst,
    feed,
    make_loop,
    offered,
)

from hearth.making.cabinet import MOST_TOP_FOLDERS, Cabinet
from hearth.making.paintings import PICTURE_TYPE, picture_file
from hearth.making.tunes import describe, read_tune
from hearth.making.works import MUSIC, PAINTING, Occasion, Works
from hearth.resident.crafts import Crafts
from hearth.state import OnTheBench, on_the_bench
from hearth.thinking.composing import read_back
from hearth.thinking.providers.request import Picture
from hearth.thinking.tidying import Filing, Renaming, Tidy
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
    monkeypatch.setattr("hearth.loop.gallery.IN_CABINET", 2)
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
    monkeypatch.setattr("hearth.loop.gallery.IN_CABINET", 1)
    write(conn, "Heron", "Rain")
    look_over_work(conn)
    cabinet = Cabinet(conn)
    [rain] = cabinet.in_cabinet()
    assert (rain.title, rain.folder) == ("Rain", None)
    assert [kept.title for kept in cabinet.archived()] == ["Heron"]


# --- Sitting on the bench with its own work ---------------------------------------


RAIN = "sound bell\ntempo 92\nmelody E5:1 G5:1 A5:2"


class Revisiting:
    """A revisiter choosing the work titled `chosen` (None: none) and noticing
    `impression` in it (None: nothing), keeping what it was given."""

    def __init__(self, chosen, impression="The ending lifts."):
        self.chosen = chosen
        self.impression = impression
        self.choosing = []
        self.taking_in = []

    def choose(self, context):
        self.choosing.append(context)
        return next((w for w in context.works if w.title == self.chosen), None)

    def take_in(self, context):
        self.taking_in.append(context)
        return self.impression


def bench_loop(conn, label, revisiter, **more):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(
        conn,
        clock,
        ChooseFirst(label),
        works=Works(conn),
        crafts=Crafts(conn, TOWN),
        revisiter=revisiter,
        **more,
    )
    loop.world.state.location = "gallery"
    return loop, clock


def in_the_jukebox(conn):
    """ "Rain", made up 3 days ago, second in the jukebox, and "Hush", made up
    yesterday, first."""
    works = Works(conn)
    rain = works.tune(
        "a lullaby", "Rain", RAIN, Occasion(AFTERNOON - timedelta(days=3), "x")
    )
    hush = works.tune("a march", "Hush", "melody C4:4", Occasion(MORNING, "x"))
    works.put_up(rain.id, MUSIC, 2)
    works.put_up(hush.id, MUSIC, 1)
    return rain


def test_on_the_bench_it_puts_a_tune_on_as_it_sits_down_and_takes_it_in(conn):
    rain = in_the_jukebox(conn)
    revisiter = Revisiting("Rain")
    loop, clock = bench_loop(conn, "put on a tune from the jukebox", revisiter)
    loop.step()
    underway = loop.world.state.underway
    assert underway.move.label == "put on a tune from the jukebox"
    # It chose as it sat down, from the tunes in the jukebox in their order, and
    # the choice is saved, for a restart and for the Town page.
    [choosing] = revisiter.choosing
    assert [work.title for work in choosing.works] == ["Hush", "Rain"]
    assert on_the_bench(conn, underway) == OnTheBench(rain.id, AFTERNOON)
    assert revisiter.taking_in == []
    clock.advance(timedelta(minutes=25))
    loop.step()
    # It took the tune in as it got up, read back, with how it goes.
    [taking_in] = revisiter.taking_in
    tune, _ = read_tune(RAIN)
    assert (taking_in.work.id, taking_in.picture) == (rain.id, None)
    assert taking_in.read_back == read_back(tune)
    assert taking_in.how_it_goes == describe(tune)
    remembered = 'put "Rain" on the jukebox, made up 3 days ago: "The ending lifts."'
    assert feed(conn, "noticed") == [remembered]
    assert conn.execute(
        "SELECT 1 FROM memories WHERE text = ?", (remembered,)
    ).fetchone()
    # A note on its music, but no go at it, and nothing in the feed of the note.
    [note] = Crafts(conn, TOWN).notes("music", 5)
    assert note.text == 'Going over "Rain" again: The ending lifts.'
    [(goes,)] = conn.execute("SELECT COUNT(*) FROM making_goes").fetchall()
    assert goes == 0
    assert not any("made a note" in line for line in feed(conn, "did"))


def test_on_the_bench_it_looks_at_a_painting_as_its_picture(conn, tmp_path):
    works = Works(conn)
    made = AFTERNOON - timedelta(days=2)
    noon = works.painting(
        "a sketch", "Noon", "the sun", "circle 1 1 1", Occasion(made, "x")
    )
    works.put_up(noon.id, PAINTING, 4)
    picture_file(tmp_path, noon.id).write_bytes(b"the picture")
    revisiter = Revisiting("Noon", "The yellow is too loud.")
    loop, clock = bench_loop(
        conn, "look at the paintings", revisiter, paintings_folder=tmp_path
    )
    loop.step()
    clock.advance(timedelta(minutes=25))
    loop.step()
    [taking_in] = revisiter.taking_in
    assert taking_in.picture == Picture(b"the picture", PICTURE_TYPE)
    assert taking_in.read_back == ()
    assert feed(conn, "noticed") == [
        'looked at "Noon" from the bench, painted 2 days ago: "The yellow is too loud."'
    ]
    [note] = Crafts(conn, TOWN).notes("painting", 5)
    assert note.text == 'Looking again at "Noon": The yellow is too loud.'


def test_what_it_chose_on_the_bench_carries_over_a_restart(conn):
    rain = in_the_jukebox(conn)
    loop, clock = bench_loop(conn, "put on a tune from the jukebox", Revisiting("Rain"))
    loop.step()
    revisiter = Revisiting(None)
    again = make_loop(
        conn,
        clock,
        ChooseFirst("tidy the den"),
        works=Works(conn),
        revisiter=revisiter,
    )
    assert again.gallery.chosen == OnTheBench(rain.id, AFTERNOON)
    clock.advance(timedelta(minutes=25))
    again.step()
    [taking_in] = revisiter.taking_in
    assert taking_in.work.id == rain.id
    assert revisiter.choosing == []


def sit_on_the_bench(conn, revisiter):
    """Put a tune on from the jukebox, sitting on the bench, and get up."""
    loop, clock = bench_loop(conn, "put on a tune from the jukebox", revisiter)
    loop.step()
    clock.advance(timedelta(minutes=25))
    loop.step()


def test_choosing_none_on_the_bench_says_so(conn):
    in_the_jukebox(conn)
    sit_on_the_bench(conn, Revisiting(None))
    assert "sat by the jukebox, but none of the tunes appealed" in feed(conn, "did")
    assert feed(conn, "noticed") == []


def test_noticing_nothing_on_the_bench_says_so(conn):
    in_the_jukebox(conn)
    sit_on_the_bench(conn, Revisiting("Rain", None))
    assert 'sat with "Rain", but its mind wandered' in feed(conn, "did")
    assert feed(conn, "noticed") == []


def test_the_bench_is_on_offer_only_with_its_work_shown_there(conn):
    loop, _ = bench_loop(conn, "look over your work", Revisiting(None))
    bench = {"look at the paintings", "put on a tune from the jukebox"}
    assert bench.isdisjoint(offered(loop))
    in_the_jukebox(conn)
    assert "put on a tune from the jukebox" in offered(loop)
    assert "look at the paintings" not in offered(loop)
