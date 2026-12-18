from datetime import timedelta

from fakes import FakeScreener
from loop_town import AFTERNOON, MORNING, TOWN, ChooseFirst, DeskWriter, feed, make_loop

from hearth.making.paintings import MOST_A_DAY as MOST_PAINTED_A_DAY
from hearth.making.paintings import painted, read_painting
from hearth.making.works import FRAMES, PAINTING, Occasion, Works
from hearth.resident.crafts import Crafts
from hearth.resident.interests import Interests
from hearth.resident.practice import Practice
from hearth.thinking.crafts.painting import Painted
from hearth.thinking.crafts.workshop import LookedBack
from hearth.thinking.screening import Verdict
from hearth.town.clock import ManualClock

# --- Painting at the easel --------------------------------------------------------


SUN = "background #e9eef2\n# the sun\ncircle 760 220 80 fill #f2c14e"


class EaselPainter:
    """Paints `paintings` in turn, then nothing, looking at each with `looked`, if
    any; it can paint while `able`."""

    def __init__(self, *paintings, looked=None, able=True):
        self.paintings = list(paintings)
        self.looked = looked
        self.able = able
        self.contexts = []
        self.looks = []

    def can_paint(self):
        return self.able

    def paint(self, context):
        self.contexts.append(context)
        return self.paintings.pop(0) if self.paintings else None

    def look(self, context):
        self.looks.append(context)
        return self.looked


def easel_loop(conn, tmp_path, painter, screener=None, **more):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(
        conn,
        clock,
        ChooseFirst("paint something"),
        writer=DeskWriter(),
        works=Works(conn),
        crafts=Crafts(conn, TOWN),
        practice=Practice(conn),
        painter=painter,
        picture_screener=screener if screener is not None else FakeScreener(),
        paintings_folder=tmp_path / "paintings",
        **more,
    )
    loop.world.state.location = "workshop"
    # It stands at the easel, whatever it was doing when a loop before this stopped.
    loop.world.state.underway = None
    return loop, clock


def paint_at_the_easel(loop, clock):
    """Start painting at the easel, and finish."""
    loop.step()
    clock.advance(timedelta(minutes=45))
    loop.step()


def test_at_the_easel_it_paints_looks_mends_and_keeps_its_painting(conn, tmp_path):
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        looked=LookedBack(
            "Too plain.", "Noon Sun", {1: ""}, "circle 200 200 50 fill #fff"
        ),
    )
    screener = FakeScreener()
    loop, clock = easel_loop(conn, tmp_path, painter, screener)
    paint_at_the_easel(loop, clock)
    [work] = Works(conn).paintings(5)
    assert (work.form, work.title, work.subject, work.place) == (
        "a sketch",
        "Noon Sun",
        "the sun",
        "workshop",
    )
    assert work.body == (
        "background #e9eef2\ncircle 760 220 80 fill #f2c14e\n"
        "circle 200 200 50 fill #ffffff"
    )
    # Its picture, as mended, is what was checked, and what is kept.
    picture = (tmp_path / "paintings" / f"{work.id}.webp").read_bytes()
    assert picture == painted(read_painting(work.body)[0])
    assert screener.pictures == [(picture, "Noon Sun")]
    # It looked at the picture as first painted.
    [look] = painter.looks
    assert look.picture == painted(read_painting(SUN)[0])
    assert 'painted a sketch, "Noon Sun", of the sun' in feed(conn, "did")
    assert conn.execute(
        "SELECT 1 FROM memories "
        "WHERE text = 'painted a sketch, \"Noon Sun\", of the sun'"
    ).fetchone()
    [context] = painter.contexts
    assert context.at_work.doing == "painting at the easel"
    assert (context.last, context.earlier, context.resting) == (None, [], frozenset())
    # The note on the go at painting is told what it painted, and what it made of
    # it.
    [note] = loop.crafting.writer.practice
    assert note.craft == "painting"
    assert note.made == [
        'What you just painted, a sketch of the sun called "Noon Sun".',
        "What you made of it, looking at it: Too plain.",
    ]


def test_a_painting_it_leaves_as_it_was_is_kept_so(conn, tmp_path):
    painter = EaselPainter(Painted("a sketch", "Noon", "the sun", SUN))
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    [work] = Works(conn).paintings(5)
    assert (work.title, work.body) == ("Noon", SUN)


def test_a_painting_about_what_it_is_into_is_kept_as_about_it(conn, tmp_path):
    interests = Interests(conn, names=["Juniper", "the Keeper"])
    interests.seed(["the sun"], MORNING)
    painter = EaselPainter(Painted("a sketch", "Noon", "the sun", SUN, "The Sun"))
    loop, clock = easel_loop(conn, tmp_path, painter, interests=interests)
    paint_at_the_easel(loop, clock)
    [context] = painter.contexts
    assert context.at_work.interests == ["the sun"]
    [(sun,)] = conn.execute("SELECT id FROM interests WHERE name = 'the sun'")
    [(interest,)] = conn.execute("SELECT interest FROM works")
    assert interest == sun


def test_a_long_subject_is_cut_to_fit_and_the_painting_kept(conn, tmp_path):
    subject = "the heron standing very still at the edge of the pond, " * 3
    painter = EaselPainter(Painted("a sketch", "Heron", subject, SUN))
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    [work] = Works(conn).paintings(5)
    assert work.subject == "the heron standing very still at the edge of the pond, the"


def test_it_is_shown_its_last_painting_and_what_rests(conn, tmp_path):
    works = Works(conn)
    for minute in range(2):
        works.painting(
            "a sketch",
            f"Pond {minute}",
            "the pond",
            SUN,
            Occasion(MORNING + timedelta(minutes=minute), "workshop"),
        )
    painter = EaselPainter(Painted("a sketch", "Night", "a pond at night", SUN))
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    [context] = painter.contexts
    assert context.last.title == "Pond 1"
    assert [work.title for work in context.earlier] == ["Pond 0"]
    assert context.resting == {"pond"}
    # It painted what rests anyway: that is not kept.
    assert len(works.paintings(5)) == 2
    assert "stood at the easel but only the same old things came" in feed(conn, "did")
    assert not (tmp_path / "paintings").exists()


def test_a_painting_that_does_not_pass_its_check_is_not_kept(conn, tmp_path):
    painter = EaselPainter(Painted("a sketch", "Noon", "the sun", SUN))
    screener = FakeScreener(Verdict(False, "looks odd"))
    loop, clock = easel_loop(conn, tmp_path, painter, screener)
    paint_at_the_easel(loop, clock)
    assert Works(conn).paintings(5) == []
    assert "painted at the easel, but did not keep what it painted" in feed(conn, "did")
    assert not (tmp_path / "paintings").exists()
    # The go still counts toward the day's, as it cost.
    assert goes_at_the_easel(conn) == 1
    # Nor is one that could not be checked.
    screener.verdict = None
    loop2, clock2 = easel_loop(conn, tmp_path, painter, screener)
    clock2.advance(timedelta(days=1))
    painter.paintings.append(Painted("a sketch", "Noon", "the sun", SUN))
    paint_at_the_easel(loop2, clock2)
    assert Works(conn).paintings(5) == []
    assert goes_at_the_easel(conn) == 2


def test_when_nothing_comes_at_the_easel_the_feed_says_so(conn, tmp_path):
    loop, clock = easel_loop(conn, tmp_path, EaselPainter())
    paint_at_the_easel(loop, clock)
    assert "stood at the easel but nothing came" in feed(conn, "did")
    loop2, clock2 = easel_loop(
        conn,
        tmp_path,
        EaselPainter(Painted("a sketch", "Nothing", "nothing", "star 1 2")),
    )
    clock2.advance(timedelta(days=1))
    paint_at_the_easel(loop2, clock2)
    assert Works(conn).paintings(5) == []
    # Each go counted all the same.
    assert goes_at_the_easel(conn) == 2


def goes_at_the_easel(conn):
    [(count,)] = conn.execute(
        "SELECT COUNT(*) FROM making_goes WHERE kind = 'painting'"
    )
    return count


def test_the_easel_is_not_offered_once_it_has_had_its_goes_today(conn, tmp_path):
    works = Works(conn)
    for number in range(MOST_PAINTED_A_DAY):
        works.went(PAINTING, MORNING + timedelta(minutes=number))
    loop, _ = easel_loop(conn, tmp_path, EaselPainter())
    offered = [move.label for move in loop.world.offered_moves()]
    assert "paint something" not in offered
    assert "tinker at the workbench" in offered


def test_the_easel_is_not_offered_without_it_in_it_to_paint(conn, tmp_path):
    loop, _ = easel_loop(conn, tmp_path, EaselPainter(able=False))
    assert "paint something" not in [m.label for m in loop.world.offered_moves()]
    loop, _ = easel_loop(conn, tmp_path, EaselPainter())
    assert "paint something" in [m.label for m in loop.world.offered_moves()]


def hung(conn):
    return {frame: work.title for frame, work in Works(conn).shown(PAINTING).items()}


def test_it_hangs_what_it_chose_to_in_the_first_frame_free(conn, tmp_path):
    works = Works(conn)
    first = works.painting(
        "a sketch", "Old", "the moon", SUN, Occasion(MORNING, "workshop")
    )
    works.put_up(first.id, PAINTING, 1)
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        looked=LookedBack("Bright.", "Noon", show=True),
    )
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    # It was shown what hung, as it looked.
    assert {f: w.title for f, w in painter.looks[0].hanging.items()} == {1: "Old"}
    assert hung(conn) == {1: "Old", 2: "Noon"}
    assert 'hung "Noon" in the gallery' in feed(conn, "did")


def test_its_walls_full_it_takes_down_the_one_it_named(conn, tmp_path):
    works = Works(conn)
    for frame in range(1, FRAMES + 1):
        work = works.painting(
            "a sketch",
            f"Old {frame}",
            f"thing {frame}",
            SUN,
            Occasion(MORNING - timedelta(days=1), "workshop"),
        )
        works.put_up(work.id, PAINTING, frame)
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        looked=LookedBack("Bright.", "Noon", show=True, take_down=4),
    )
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    assert hung(conn)[4] == "Noon"
    assert [work.title for work in works.put_away(PAINTING)] == ["Old 4"]
    assert 'took "Old 4" down to art storage, and hung "Noon" in its place' in feed(
        conn, "did"
    )


def test_what_it_does_not_hang_or_has_no_room_for_goes_to_storage(conn, tmp_path):
    works = Works(conn)
    for frame in range(1, FRAMES + 1):
        work = works.painting(
            "a sketch",
            f"Old {frame}",
            f"thing {frame}",
            SUN,
            Occasion(MORNING - timedelta(days=1), "workshop"),
        )
        works.put_up(work.id, PAINTING, frame)
    painter = EaselPainter(
        Painted("a sketch", "Noon", "the sun", SUN),
        Painted("a sketch", "Dusk", "the dusk", SUN),
        looked=LookedBack("Bright.", "Noon", show=True, take_down=FRAMES + 3),
    )
    loop, clock = easel_loop(conn, tmp_path, painter)
    paint_at_the_easel(loop, clock)
    painter.looked = LookedBack("Quiet.", "Dusk", show=False)
    loop2, clock2 = easel_loop(conn, tmp_path, painter)
    clock2.advance(timedelta(days=1))
    paint_at_the_easel(loop2, clock2)
    assert "Noon" not in hung(conn).values() and "Dusk" not in hung(conn).values()
    assert [work.title for work in works.put_away(PAINTING)] == ["Dusk", "Noon"]
    assert not [line for line in feed(conn, "did") if line.startswith("hung")]
