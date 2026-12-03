"""The workbench and the workshop's shelf of half-mended things in the loop (see
loop.workbench): putting something broken on the shelf, looking it over, and goes at
the workbench mending what is on it into its collection."""

from datetime import timedelta

from loop_town import AFTERNOON, TOWN, ChooseFirst, PracticeWriter, feed

from hearth.loop import Loop
from hearth.resident.crafts import Crafts
from hearth.resident.practice import Practice
from hearth.thinking.mending import LookedOver
from hearth.town.clock import ManualClock
from hearth.town.finds import COLLECTION_SIZE, Find, Finds
from hearth.town.mending import LEAST_GOES, MOST_GOES, SHELF_ROOM, Mending

TINKER = "tinker at the workbench"
SHELVE = "put what you found on the shelf of half-mended things"
LOOK_OVER = "look over the half-mended things"


class Mender:
    """A mender answering as it is set to, keeping what it was asked."""

    def __init__(self, looked=None, store=None, let_go=None):
        self.looked = looked if looked is not None else LookedOver()
        self.store = store
        self.let_go = let_go
        self.asked = []

    def look_over(self, now, shelf):
        self.asked.append(("look over", [thing.found.name for thing in shelf]))
        return self.looked

    def room_on_shelf(self, now, shelf, brought):
        self.asked.append(("room on the shelf", brought.name))
        return self.store

    def room_in_collection(self, now, collection, mended):
        self.asked.append(("room in the collection", mended.name))
        return self.let_go


def workshop_loop(conn, label, mender=None, writer=None):
    """A loop in the workshop that does `label` whenever it can."""
    clock = ManualClock(AFTERNOON)
    finds = Finds(conn, [])
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst(label),
        writer=writer if writer is not None else PracticeWriter(),
        finds=finds,
        crafts=Crafts(conn, TOWN),
        practice=Practice(conn),
        mender=mender,
    )
    loop.world.state.location = "workshop"
    return loop, clock, finds


def goes(loop, clock, minutes, times=1):
    """Start the activity under way and finish it, `times` over."""
    loop.step()
    for _ in range(times):
        clock.advance(timedelta(minutes=minutes))
        loop.step()


def hold_broken(finds, name="a tin box", wrong="its lid sticks"):
    """Come across something broken, held until it is put somewhere."""
    thing = Find(name, "stream", "object", f"{name} in the reeds", wrong=wrong)
    return finds.record(thing, AFTERNOON - timedelta(hours=1), made_up=True)


def names(things):
    return [thing.found.name for thing in things]


# --- A go at the workbench --------------------------------------------------------


def test_a_go_at_the_workbench_works_on_the_next_thing_told_to_its_note(conn):
    writer = PracticeWriter("Opened it up and found the comb bent.")
    loop, clock, _ = workshop_loop(conn, TINKER, writer=writer)
    goes(loop, clock, 45)
    [context] = writer.practice
    assert context.made == [
        (
            "What you worked on at the workbench: a little brass music box, which you "
            "found in the workshop: it plays three notes and stops."
        ),
        "This was your first go at mending it.",
        "It is not mended yet.",
    ]
    box, _ = Mending(conn).shelf()
    assert (box.found.name, box.had) == ("a little brass music box", 1)
    assert box.note == "Opened it up and found the comb bent."
    assert "worked on a little brass music box" in feed(conn, "did")


def test_its_last_go_mends_it_into_its_collection_a_big_moment_the_first_time(conn):
    writer = PracticeWriter("Straightened a rib.")
    loop, clock, finds = workshop_loop(conn, TINKER, writer=writer)
    _, umbrella = Mending(conn).shelf()
    Mending(conn).choose(umbrella)
    goes(loop, clock, 45, times=2)
    second = writer.practice[1].made
    assert 'Your note after your last go at it: "Straightened a rib."' in second
    assert "With this go it is mended: it goes into your collection." in second
    assert [found.name for found in finds.kept()] == ["an umbrella"]
    assert names(Mending(conn).mended()) == ["an umbrella"]
    assert "mended an umbrella" in feed(conn, "did")
    # A big moment is kept at once.
    [(kept_at,)] = conn.execute(
        "SELECT kept_at FROM memories WHERE text = 'mended an umbrella'"
    ).fetchall()
    assert kept_at is not None


def test_mended_into_a_full_collection_it_lets_go_what_it_chose(conn):
    mender = Mender(let_go=4)
    loop, clock, finds = workshop_loop(conn, TINKER, mender=mender)
    for n in range(COLLECTION_SIZE):
        at = AFTERNOON - timedelta(days=1, minutes=-n)
        finds.record(Find(f"a pebble {n}", "stream", "object", "a pebble"), at, True)
        finds.keep_held(at)
    _, umbrella = Mending(conn).shelf()
    Mending(conn).choose(umbrella)
    goes(loop, clock, 45, times=2)
    assert mender.asked == [("room in the collection", "an umbrella")]
    kept = [found.name for found in finds.kept()]
    assert "an umbrella" in kept and "a pebble 3" not in kept
    assert len(kept) == COLLECTION_SIZE
    assert "let a pebble 3 go to make room for an umbrella" in feed(conn, "noticed")


def test_with_nothing_on_the_shelf_a_go_at_the_workbench_is_as_it_always_was(conn):
    writer = PracticeWriter()
    loop, clock, _ = workshop_loop(conn, TINKER, writer=writer)
    mending = Mending(conn)
    for thing in mending.shelf():
        mending.store(thing, AFTERNOON - timedelta(days=1))
    goes(loop, clock, 45)
    [context] = writer.practice
    assert context.made == []
    assert not [text for text in feed(conn) if text.startswith("worked on")]


# --- Putting something broken on the shelf ----------------------------------------


def test_something_broken_it_holds_goes_on_the_shelf_to_be_mended(conn):
    loop, clock, finds = workshop_loop(conn, SHELVE)
    hold_broken(finds)
    assert "holding something broken" in loop.world.conditions
    goes(loop, clock, 3)
    shelf = Mending(conn).shelf()
    assert names(shelf)[-1] == "a tin box"
    assert LEAST_GOES <= shelf[-1].goes <= MOST_GOES
    assert finds.held() is None
    assert "put a tin box on the shelf of half-mended things" in feed(conn, "did")


def test_something_whole_it_holds_is_not_offered_the_shelf(conn):
    loop, _, finds = workshop_loop(conn, SHELVE)
    finds.record(Find("a pebble", "stream", "object", "a pebble"), AFTERNOON)
    assert "holding a find" in loop.world.conditions
    assert "holding something broken" not in loop.world.conditions
    offered = [move.label for move in loop.world.offered_moves()]
    assert SHELVE not in offered


def fill_the_shelf(conn, finds):
    """Things on the shelf of half-mended things until it is full."""
    mending = Mending(conn)
    while mending.has_room():
        hold_broken(finds, f"a cracked cup {len(mending.shelf())}")
        mending.take_held(AFTERNOON - timedelta(minutes=30), 3)


def test_with_the_shelf_full_by_simple_rules_it_puts_back_what_it_brought(conn):
    loop, clock, finds = workshop_loop(conn, SHELVE)
    fill_the_shelf(conn, finds)
    hold_broken(finds)
    goes(loop, clock, 3)
    assert "a tin box" not in names(Mending(conn).shelf())
    assert finds.held() is None
    assert (
        "put a tin box back where it was found: the shelf of half-mended things "
        "was full" in feed(conn, "noticed")
    )


def test_with_the_shelf_full_it_puts_what_it_chose_in_storage_to_make_room(conn):
    mender = Mender(store=1)
    loop, clock, finds = workshop_loop(conn, SHELVE, mender=mender)
    fill_the_shelf(conn, finds)
    hold_broken(finds)
    goes(loop, clock, 3)
    assert mender.asked == [("room on the shelf", "a tin box")]
    shelf = names(Mending(conn).shelf())
    assert "a little brass music box" not in shelf and shelf[-1] == "a tin box"
    assert len(shelf) == SHELF_ROOM
    assert (
        "put a little brass music box in storage, to make room for a tin box"
        in feed(conn, "did")
    )


# --- Looking over the shelf -------------------------------------------------------


def test_looking_over_the_shelf_it_chooses_what_is_next_and_gives_one_up(conn):
    mender = Mender(looked=LookedOver(next=2, give_up=1))
    loop, clock, _ = workshop_loop(conn, LOOK_OVER, mender=mender)
    goes(loop, clock, 15)
    assert mender.asked[0] == ("look over", ["a little brass music box", "an umbrella"])
    [umbrella] = Mending(conn).shelf()
    assert (umbrella.found.name, umbrella.chosen) == ("an umbrella", True)
    did = feed(conn, "did")
    assert "put a little brass music box in storage, giving up on it" in did
    assert "chose to work on an umbrella next" in did


def test_looking_over_an_empty_shelf_asks_nothing(conn):
    mender = Mender()
    loop, clock, _ = workshop_loop(conn, LOOK_OVER, mender=mender)
    mending = Mending(conn)
    for thing in mending.shelf():
        mending.store(thing, AFTERNOON - timedelta(days=1))
    goes(loop, clock, 15)
    assert mender.asked == []


def test_in_the_workshop_it_notices_what_is_on_the_shelf_and_how_far_along(conn):
    loop, _, _ = workshop_loop(conn, LOOK_OVER)
    notices = loop.world.observe().notices
    assert (
        "On the shelf of half-mended things: a little brass music box (it plays "
        "three notes and stops; not started yet); an umbrella (two of its ribs are "
        "bent; not started yet)." in notices
    )
    loop.world.state.location = "home"
    assert not [n for n in loop.world.observe().notices if "half-mended" in n]
