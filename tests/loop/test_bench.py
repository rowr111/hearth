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

from hearth.making.paintings import PICTURE_TYPE, picture_file
from hearth.making.tunes import read_tune
from hearth.making.works import MUSIC, PAINTING, Occasion, Works
from hearth.resident.crafts import Crafts
from hearth.state import OnTheBench, on_the_bench
from hearth.thinking.crafts.composing import read_back
from hearth.thinking.providers.request import Picture
from hearth.town.clock import ManualClock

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
    assert taking_in.how_it_goes == tune.describe()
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
    assert again.bench.chosen == OnTheBench(rain.id, AFTERNOON)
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
