from datetime import timedelta

from loop_town import AFTERNOON, MORNING, TOWN, FakeWriter, Prefer, feed, make_loop

from hearth.loop.keyboard import TUNES_OFFERED
from hearth.making.tunes import IN_JUKEBOX, read_tune
from hearth.making.tunes import MOST_A_DAY as MOST_PLAYED_A_DAY
from hearth.making.works import MUSIC, Occasion, Works
from hearth.resident.crafts import Crafts
from hearth.resident.interests import Interests
from hearth.resident.practice import Practice
from hearth.thinking.crafts.composing import Composed
from hearth.thinking.crafts.workshop import LookedBack
from hearth.town.clock import ManualClock

# --- Making up a tune at the keyboard ---------------------------------------------


RAIN = "sound bell\ntempo 92\nmelody E5:1 G5:1 A5:2\nmelody C5:2 D5:1 E5:1 C5:4"


class KeyboardComposer:
    """Composes `tunes` in turn, then nothing, going back over each with
    `listened`, if any; it can play while `able`."""

    def __init__(self, *tunes, listened=None, able=True):
        self.tunes = list(tunes)
        self.listened = listened
        self.able = able
        self.contexts = []
        self.listens = []

    def can_play(self):
        return self.able

    def compose(self, context):
        self.contexts.append(context)
        return self.tunes.pop(0) if self.tunes else None

    def listen(self, context):
        self.listens.append(context)
        return self.listened


def keyboard_loop(conn, composer, **more):
    clock = ManualClock(AFTERNOON)
    loop = make_loop(
        conn,
        clock,
        Prefer("make up a tune"),
        writer=FakeWriter(),
        works=Works(conn),
        crafts=Crafts(conn, TOWN),
        practice=Practice(conn),
        composer=composer,
        **more,
    )
    loop.world.state.location = "workshop"
    # It sits at the keyboard, whatever it was doing when a loop before this stopped.
    loop.world.state.underway = None
    return loop, clock


def play_at_the_keyboard(loop, clock):
    """Start making up a tune at the keyboard, and finish."""
    loop.step()
    clock.advance(timedelta(minutes=45))
    loop.step()


def goes_at_the_keyboard(conn):
    [(count,)] = conn.execute("SELECT COUNT(*) FROM making_goes WHERE kind = 'music'")
    return count


def test_at_the_keyboard_it_composes_listens_mends_and_keeps_its_tune(conn):
    composer = KeyboardComposer(
        Composed("a lullaby", "Rain", RAIN),
        listened=LookedBack("Too short.", "Rain on the Roof", {1: ""}, "melody G4:4"),
    )
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [work] = Works(conn).tunes(5)
    assert (work.kind, work.form, work.title, work.place) == (
        MUSIC,
        "a lullaby",
        "Rain on the Roof",
        "workshop",
    )
    assert work.body == "sound bell\ntempo 92\nmelody C5:2 D5:1 E5:1 C5:4\nmelody G4:4"
    # It went back over the tune as first written, with its description.
    [listen] = composer.listens
    tune, _ = read_tune(RAIN)
    assert (listen.tune, listen.description) == (tune, tune.describe())
    assert 'made up a lullaby, "Rain on the Roof"' in feed(conn, "did")
    assert conn.execute(
        "SELECT 1 FROM memories WHERE text = 'made up a lullaby, \"Rain on the Roof\"'"
    ).fetchone()
    [context] = composer.contexts
    assert context.at_work.doing == "making up a tune at the old keyboard"
    assert (context.last, context.earlier) == (None, [])
    # The note on the go at music is told what it made up, and what it made of it.
    [note] = loop.crafting.writer.note_contexts
    assert note.craft == "music"
    assert note.made == [
        'What you just made up, a lullaby called "Rain on the Roof".',
        "What you made of it, going back over it: Too short.",
    ]


def test_a_tune_it_leaves_as_it_was_is_kept_so(conn):
    composer = KeyboardComposer(Composed("a lullaby", "Rain", RAIN))
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [work] = Works(conn).tunes(5)
    assert (work.title, work.body) == ("Rain", RAIN)


def test_a_tune_about_what_it_is_into_is_kept_as_about_it(conn):
    interests = Interests(conn, names=["Juniper", "the Keeper"])
    interests.seed(["rain"], MORNING)
    composer = KeyboardComposer(Composed("a lullaby", "Rain", RAIN, about="rain"))
    loop, clock = keyboard_loop(conn, composer, interests=interests)
    play_at_the_keyboard(loop, clock)
    [context] = composer.contexts
    assert context.at_work.interests == ["rain"]
    [(rain,)] = conn.execute("SELECT id FROM interests WHERE name = 'rain'")
    [(interest,)] = conn.execute("SELECT interest FROM works")
    assert interest == rain


def test_lines_it_could_not_read_are_told_back_and_left_out(conn):
    composer = KeyboardComposer(Composed("a march", "Steps", RAIN + "\nmelody C9:1"))
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [listen] = composer.listens
    assert [(line.line, line.why) for line in listen.unread] == [
        ("melody C9:1", "C9 is above C7")
    ]
    assert Works(conn).tunes(1)[0].body == RAIN


def test_it_is_shown_its_last_tune_and_the_ones_before(conn):
    works = Works(conn)
    for minute in range(3):
        works.tune(
            "a lullaby",
            f"Tune {minute}",
            RAIN,
            Occasion(MORNING + timedelta(minutes=minute), "workshop"),
        )
    composer = KeyboardComposer(Composed("a march", "Steps", RAIN))
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [context] = composer.contexts
    assert context.last.title == "Tune 2"
    assert [work.title for work in context.earlier] == ["Tune 1", "Tune 0"]


def tunes_before(conn, count):
    works = Works(conn)
    return [
        works.tune(
            "a lullaby",
            f"Tune {minute}",
            RAIN,
            Occasion(MORNING + timedelta(minutes=minute), "workshop"),
        )
        for minute in range(count)
    ]


def test_it_is_offered_a_few_of_its_tunes_to_rework_newest_first(conn):
    made = tunes_before(conn, TUNES_OFFERED + 2)
    composer = KeyboardComposer(Composed("a march", "Steps", RAIN))
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [context] = composer.contexts
    offered = list(context.to_rework)
    assert len(offered) == TUNES_OFFERED
    assert all(work in made for work in offered)
    assert offered == sorted(offered, key=lambda work: work.made_at, reverse=True)


def test_a_tune_it_reworks_is_kept_as_a_new_version_of_it(conn):
    [rain] = tunes_before(conn, 1)
    composer = KeyboardComposer(
        Composed("a lullaby", "Tune 0", RAIN + "\nmelody G4:4", rework=1),
        listened=LookedBack("Fuller now.", ""),
    )
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [work] = Works(conn).tunes(5)
    assert (work.title, work.before, work.reworked) == ("Tune 0", rain.id, 1)
    assert Works(conn).versions(work) == [rain]
    # It went back over it knowing what it reworked.
    [listen] = composer.listens
    assert listen.reworks == rain
    assert 'reworked a lullaby, "Tune 0"' in feed(conn, "did")
    [note] = loop.crafting.writer.note_contexts
    assert note.made == [
        'What you just reworked, a lullaby called "Tune 0", from your tune "Tune 0".',
        "What you made of it, going back over it: Fuller now.",
    ]


def test_it_never_reworks_the_same_tune_on_two_goes_running(conn):
    rain, moss = tunes_before(conn, 2)
    Works(conn).tune(
        "a lullaby",
        "Tune 0",
        RAIN,
        Occasion(MORNING + timedelta(hours=1), "workshop"),
        rain,
    )
    composer = KeyboardComposer(Composed("a march", "Steps", RAIN))
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [context] = composer.contexts
    assert context.to_rework == [moss]


def test_a_tune_it_was_not_offered_is_kept_as_a_new_one(conn):
    composer = KeyboardComposer(Composed("a march", "Steps", RAIN, rework=2))
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [work] = Works(conn).tunes(5)
    assert (work.title, work.before, work.reworked) == ("Steps", None, 0)
    [listen] = composer.listens
    assert listen.reworks is None


def in_the_jukebox(conn):
    return {place: work.title for place, work in Works(conn).shown(MUSIC).items()}


def test_it_puts_what_it_chose_to_in_the_first_place_free_in_the_jukebox(conn):
    [old] = tunes_before(conn, 1)
    Works(conn).put_up(old.id, MUSIC, 1)
    composer = KeyboardComposer(
        Composed("a march", "Steps", RAIN),
        listened=LookedBack("Bright.", "", show=True),
    )
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    # It was shown what was in the jukebox, as it went back over it.
    [listen] = composer.listens
    assert {p: w.title for p, w in listen.jukebox.items()} == {1: "Tune 0"}
    assert in_the_jukebox(conn) == {1: "Tune 0", 2: "Steps"}
    assert 'put "Steps" in the jukebox' in feed(conn, "did")


def test_its_jukebox_full_it_takes_out_the_one_it_named(conn):
    works = Works(conn)
    for place, work in enumerate(tunes_before(conn, IN_JUKEBOX), start=1):
        works.put_up(work.id, MUSIC, place)
    composer = KeyboardComposer(
        Composed("a march", "Steps", RAIN),
        listened=LookedBack("Bright.", "", show=True, take_down=7),
    )
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    assert in_the_jukebox(conn)[7] == "Steps"
    assert [work.title for work in works.put_away(MUSIC)] == ["Tune 6"]
    assert (
        'took "Tune 6" out of the jukebox, to the record crate, and put "Steps" '
        "in its place"
    ) in feed(conn, "did")


def test_what_it_leaves_out_or_has_no_room_for_goes_in_the_record_crate(conn):
    works = Works(conn)
    for place, work in enumerate(tunes_before(conn, IN_JUKEBOX), start=1):
        works.put_up(work.id, MUSIC, place)
    composer = KeyboardComposer(
        Composed("a march", "Steps", RAIN),
        Composed("a waltz", "Turns", RAIN),
        listened=LookedBack("Bright.", "", show=True, take_down=IN_JUKEBOX + 3),
    )
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    composer.listened = LookedBack("Quiet.", "", show=False)
    loop2, clock2 = keyboard_loop(conn, composer)
    clock2.advance(timedelta(days=1))
    play_at_the_keyboard(loop2, clock2)
    assert [work.title for work in works.put_away(MUSIC)] == ["Turns", "Steps"]
    assert not [line for line in feed(conn, "did") if line.startswith("put")]


def test_a_reworking_of_a_tune_in_the_jukebox_takes_its_place(conn):
    [rain] = tunes_before(conn, 1)
    Works(conn).put_up(rain.id, MUSIC, 3)
    composer = KeyboardComposer(
        Composed("a lullaby", "Tune 0", RAIN + "\nmelody G4:4", rework=1),
        listened=LookedBack("Fuller now.", "", show=True),
    )
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    [work] = Works(conn).tunes(5)
    assert Works(conn).shown(MUSIC) == {3: work}
    assert not [line for line in feed(conn, "did") if line.startswith("put")]


def test_a_tune_titled_as_one_played_lately_is_not_kept(conn):
    Works(conn).tune("a lullaby", "Rain", RAIN, Occasion(MORNING, "workshop"))
    composer = KeyboardComposer(
        Composed("a march", "Rain!", RAIN), listened=LookedBack("Lovely.", "")
    )
    loop, clock = keyboard_loop(conn, composer)
    play_at_the_keyboard(loop, clock)
    assert [work.title for work in Works(conn).tunes(5)] == ["Rain"]
    assert "made up a tune at the keyboard, but did not keep it" in feed(conn, "did")
    # Nor is the note on the go told of it.
    [note] = loop.crafting.writer.note_contexts
    assert note.made == []
    # The go still counts toward the day's, as it cost.
    assert goes_at_the_keyboard(conn) == 1


def test_when_nothing_comes_at_the_keyboard_the_feed_says_so(conn):
    loop, clock = keyboard_loop(conn, KeyboardComposer())
    play_at_the_keyboard(loop, clock)
    assert "sat at the keyboard but nothing came" in feed(conn, "did")
    # Nor from a tune without a melody it could read.
    composer = KeyboardComposer(Composed("a march", "High", "melody C9:1"))
    loop2, clock2 = keyboard_loop(conn, composer)
    clock2.advance(timedelta(days=1))
    play_at_the_keyboard(loop2, clock2)
    assert Works(conn).tunes(5) == []
    assert composer.listens == []
    # Each go counted all the same.
    assert goes_at_the_keyboard(conn) == 2


def test_the_keyboard_is_not_offered_once_it_has_had_its_goes_today(conn):
    works = Works(conn)
    for number in range(MOST_PLAYED_A_DAY):
        works.went(MUSIC, MORNING + timedelta(minutes=number))
    loop, _ = keyboard_loop(conn, KeyboardComposer())
    offered = [move.label for move in loop.world.offered_moves()]
    assert "make up a tune" not in offered
    assert "tinker at the workbench" in offered


def test_the_keyboard_is_not_offered_without_it_in_it_to_play(conn):
    loop, _ = keyboard_loop(conn, KeyboardComposer(able=False))
    assert "make up a tune" not in [m.label for m in loop.world.offered_moves()]
    loop, _ = keyboard_loop(conn, KeyboardComposer())
    assert "make up a tune" in [m.label for m in loop.world.offered_moves()]
    # Nor without a composer at all.
    loop, _ = keyboard_loop(conn, None)
    assert "make up a tune" not in [m.label for m in loop.world.offered_moves()]
