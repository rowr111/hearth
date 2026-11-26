import random
from datetime import datetime, timedelta
from itertools import pairwise

import pytest

from hearth import storage
from hearth.clock import ManualClock
from hearth.config import PROJECT_ROOT
from hearth.diary import Diary
from hearth.letters import KEEPER, Letters
from hearth.loop import Loop, load_state
from hearth.mind import Decision, ScriptedMind
from hearth.moves import NEEDS
from hearth.needs import Needs
from hearth.world import World, load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


MORNING = local(2026, 11, 27, 9)
AFTERNOON = local(2026, 11, 27, 14)


@pytest.fixture
def conn(tmp_path):
    connection = storage.connect(tmp_path / "hearth.sqlite3")
    yield connection
    connection.close()


def make_loop(conn, clock, seed=1):
    return Loop(conn, TOWN, clock, ScriptedMind(random.Random(seed)))


def live(loop, clock, hours, tick=timedelta(minutes=1)):
    end = clock.now() + timedelta(hours=hours)
    while clock.now() < end:
        clock.advance(tick)
        loop.step()


def feed(conn, kind=None):
    query = "SELECT kind, text FROM feed ORDER BY id"
    rows = conn.execute(query).fetchall()
    return [row["text"] for row in rows if kind is None or row["kind"] == kind]


def needs_with(at, base=0.1, **levels):
    return Needs(levels={need: levels.get(need, base) for need in NEEDS}, updated_at=at)


# --- A day in the life ------------------------------------------------------------


def test_juniper_lives_a_full_day(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=24)

    did = feed(conn, "did")
    assert sum(text.startswith("finished ") for text in did) > 10
    assert any(text.startswith("arrived ") for text in did)
    assert "finished sleeping" in did
    assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] > 10


def test_juniper_only_ever_picks_moves_on_offer(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock, seed=7)
    live(loop, clock, hours=48)
    assert not [text for text in feed(conn, "did") if text.startswith("could not ")]


def test_feelings_go_in_the_feed_only_when_they_change(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    live(loop, clock, hours=24)
    felt = feed(conn, "felt")
    assert felt
    assert len(felt) < 24 * 60 / 4  # far fewer than one per tick
    assert all(first != second for first, second in pairwise(felt))


# --- Saving, stopping and restarting ----------------------------------------------


def test_the_state_is_saved_as_it_changes(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    loop.step()
    world, needs = load_state(conn, TOWN)
    assert world == loop.world.state
    assert needs == loop.needs


def test_a_restart_carries_on_where_it_left_off(conn):
    clock = ManualClock(MORNING)
    first = make_loop(conn, clock)
    live(first, clock, hours=3)
    first.save()

    second = make_loop(conn, clock)
    assert second.world.state == first.world.state
    assert second.needs == first.needs


def test_a_restart_catches_up_on_the_time_it_was_stopped(conn):
    clock = ManualClock(MORNING)
    first = make_loop(conn, clock)
    live(first, clock, hours=1)
    first.save()
    entries_before = len(feed(conn))

    clock.advance(timedelta(hours=5))
    second = make_loop(conn, clock)
    second.step()
    assert second.needs.updated_at == clock.now()
    assert len(feed(conn)) > entries_before
    assert second.world.state.underway is not None  # finished up and chose again


def test_ctrl_c_saves_and_stops(conn):
    clock = ManualClock(MORNING)
    loop = make_loop(conn, clock)
    ticks = []

    def sleep(seconds):
        ticks.append(seconds)
        clock.advance(timedelta(seconds=seconds))
        if len(ticks) == 3:
            raise KeyboardInterrupt

    loop.run(sleep=sleep)
    world, needs = load_state(conn, TOWN)
    assert world == loop.world.state
    assert needs.updated_at <= clock.now()


def test_nothing_saved_yet_means_a_fresh_start(conn):
    assert load_state(conn, TOWN) == (None, None)
    loop = make_loop(conn, ManualClock(MORNING))
    assert loop.world.place.key == TOWN.start


# --- The scripted mind ------------------------------------------------------------


def test_the_scripted_mind_eases_the_strongest_need_here():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, rest=0.9)
    )
    assert decision.moves == ("take a nap",)
    assert decision.because == "I feel very tired, so I'll take a nap."


def test_the_scripted_mind_does_not_overstate_weak_needs():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(world, needs_with(AFTERNOON))
    assert decision.because.startswith("Nothing is pressing, so I'll ")


def test_the_scripted_mind_walks_next_door_for_what_it_needs():
    world = World(TOWN, ManualClock(AFTERNOON))
    decision = ScriptedMind(random.Random(1)).decide(
        world, needs_with(AFTERNOON, expression=0.9)
    )
    assert decision.moves == ("go to the workshop", "tinker at the workbench")


def test_the_scripted_mind_avoids_what_it_just_did():
    world = World(TOWN, ManualClock(AFTERNOON))
    needs = needs_with(AFTERNOON, rest=0.6, quiet=0.6)
    needs.recent = ["take a nap", "take a nap"]
    decision = ScriptedMind(random.Random(1)).decide(world, needs)
    assert decision.moves != ("take a nap",)


@pytest.mark.parametrize("moves", [(), ("a", "b", "c", "d")])
def test_a_decision_has_one_to_three_moves(moves):
    with pytest.raises(ValueError):
        Decision(consider="", moves=moves, because="")


# --- Writing the diary ------------------------------------------------------------


class ChooseFirst:
    """A mind that always picks one particular move when it is on offer."""

    def __init__(self, label):
        self.label = label

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        label = self.label if self.label in offered else offered[0]
        return Decision(consider="", moves=(label,), because="")


class FakeWriter:
    def __init__(self, text="Today was a good day."):
        self.text = text
        self.contexts = []

    def write_diary(self, context):
        self.contexts.append(context)
        return self.text


def diary_loop(conn, tmp_path, writer):
    clock = ManualClock(AFTERNOON)
    diary = Diary(tmp_path / "diary")
    loop = Loop(
        conn, TOWN, clock, ChooseFirst("write in the diary"), writer=writer, diary=diary
    )
    return loop, clock, diary


def test_finishing_the_diary_writes_an_entry(conn, tmp_path):
    writer = FakeWriter()
    loop, clock, diary = diary_loop(conn, tmp_path, writer)
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()

    [entry] = diary.entries_on(AFTERNOON.date())
    assert entry.text == "Today was a good day."
    [context] = writer.contexts
    assert "finished writing in the diary" in [e.text for e in context.today]
    assert context.feelings == loop.needs.describe()


def test_when_no_words_come_the_feed_says_so(conn, tmp_path):
    loop, clock, diary = diary_loop(conn, tmp_path, FakeWriter(text=None))
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert diary.entries_on(AFTERNOON.date()) == []
    assert "sat with the diary but found no words" in feed(conn, "did")


def test_a_diary_entry_under_way_survives_a_restart(conn, tmp_path):
    loop, clock, _ = diary_loop(conn, tmp_path, FakeWriter())
    loop.step()
    loop.save()
    again = make_loop(conn, clock)
    assert again.world.state.underway.move.writes == "diary"


# --- Rereading the diary ----------------------------------------------------------


def test_an_older_diary_lets_juniper_reread_it(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(AFTERNOON - timedelta(days=3), "I found a blue feather. It was lovely.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("read the old diary"),
        diary=diary,
        rng=random.Random(1),
    )
    loop.step()
    assert loop.world.state.underway.move.label == "read the old diary"
    clock.advance(timedelta(minutes=20))
    loop.step()

    weekday = f"{(AFTERNOON - timedelta(days=3)):%A}"
    assert feed(conn, "noticed") == [
        f'reread the diary entry written on {weekday}: "I found a blue feather."'
    ]


def test_without_older_entries_rereading_is_not_on_offer(conn, tmp_path):
    diary = Diary(tmp_path / "diary")
    diary.write(AFTERNOON, "Written today.")
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        ChooseFirst("read the old diary"),
        diary=diary,
    )
    loop.step()
    assert loop.world.state.underway.move.label != "read the old diary"


# --- Mail -------------------------------------------------------------------------


def test_juniper_reads_the_keeper_s_note(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "I planted some thyme for you.")
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("check the mailbox"),
        letters=letters,
        keeper="the Keeper",
    )
    loop.needs.levels["company"] = 0.6
    loop.step()
    assert loop.world.state.underway.move.label == "check the mailbox"
    clock.advance(timedelta(minutes=5))
    loop.step()

    assert feed(conn, "noticed") == [
        'read a note from the Keeper: "I planted some thyme for you."'
    ]
    assert letters.unread() == []
    assert loop.needs.levels["company"] < 0.6
    [about] = conn.execute(
        "SELECT text FROM memories WHERE person = 'keeper'"
    ).fetchall()
    assert about["text"] == 'the Keeper wrote: "I planted some thyme for you."'


def test_with_no_mail_the_mailbox_is_not_on_offer(conn):
    loop = Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        ChooseFirst("check the mailbox"),
        letters=Letters(conn),
    )
    loop.step()
    assert loop.world.state.underway.move.label != "check the mailbox"


class Prefer:
    """A mind that picks the first of its favourite moves that is on offer."""

    def __init__(self, *labels):
        self.labels = labels

    def decide(self, world, needs):
        offered = [move.label for move in world.offered_moves()]
        label = next((label for label in self.labels if label in offered), offered[0])
        return Decision(consider="", moves=(label,), because="")


class LetterWriter(FakeWriter):
    def __init__(self, text="Thank you, Keeper."):
        super().__init__()
        self.letter_text = text
        self.letter_contexts = []

    def write_letter(self, context):
        self.letter_contexts.append(context)
        return self.letter_text


def test_juniper_reads_the_note_and_writes_back(conn):
    letters = Letters(conn)
    letters.leave(KEEPER, AFTERNOON, "How is the workshop?")
    writer = LetterWriter()
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply", "check the mailbox"),
        writer=writer,
        letters=letters,
        keeper="the Keeper",
    )
    loop.step()  # checks the mailbox
    clock.advance(timedelta(minutes=5))
    loop.step()  # reads the note, then chooses to write a reply
    assert loop.world.state.underway.move.label == "write a reply"
    clock.advance(timedelta(minutes=10))
    loop.step()

    [context] = writer.letter_contexts
    assert context.sender == "the Keeper"
    assert [letter.text for letter in context.letters] == ["How is the workshop?"]
    assert letters.unanswered() == []
    assert letters.recent(KEEPER)[-1].text == "Thank you, Keeper."
    assert "wrote back to the Keeper" in feed(conn, "did")
    texts = [
        row["text"]
        for row in conn.execute(
            "SELECT text FROM memories WHERE person = 'keeper' ORDER BY id"
        )
    ]
    assert texts[-1] == 'wrote back to the Keeper: "Thank you, Keeper."'


def test_when_no_reply_comes_the_letter_still_waits_for_one(conn):
    letters = Letters(conn)
    note = letters.leave(KEEPER, AFTERNOON, "Hello?")
    letters.mark_read([note], AFTERNOON)
    clock = ManualClock(AFTERNOON)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("write a reply"),
        writer=LetterWriter(text=None),
        letters=letters,
    )
    loop.step()
    clock.advance(timedelta(minutes=10))
    loop.step()
    assert "sat down to write back but found no words" in feed(conn, "did")
    assert [letter.text for letter in letters.unanswered()] == ["Hello?"]
