import sqlite3
from datetime import date, datetime, timedelta

import pytest
from loop_town import (
    AFTERNOON,
    TOWN,
    ChooseFirst,
    FakeReflector,
    FakeWriter,
    Prefer,
    WaitsThenFails,
    asked,
    feed,
    growth_loop,
    interests_loop,
    kept_texts,
    live,
    local,
    locked_on,
    threads_loop,
)

from hearth import storage
from hearth.loop import Loop
from hearth.loop.night import TRY_REFLECTING_AGAIN_AFTER
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.making.works import Works
from hearth.remembering.diary import Diary
from hearth.remembering.memory import KEEP_AFTER_DAYS, PERSON_STRENGTH, Memory
from hearth.remembering.nights import Nights
from hearth.resident.beliefs import Beliefs, ProposedBelief
from hearth.resident.character import Character, ProposedLine
from hearth.resident.growth import Growth, Snapshot
from hearth.resident.identity import CharacterLine, Identity
from hearth.resident.interests import HOBBY_NIGHTS, TIRED_CAP, ProposedInterest
from hearth.resident.settled import ProposedStatement, Settled
from hearth.resident.threads import ProposedThread
from hearth.resident.views import ProposedView, Views
from hearth.storage import load_state_value
from hearth.thinking.reflection import ReflectionUnavailable
from hearth.town.clock import YEAR_DAYS, ManualClock, TownClock, day_of, reflection_day
from hearth.town.moves import Activity

# --- Reflection -------------------------------------------------------------------


def test_falling_asleep_starts_the_night_s_reflection_once(conn):
    night = datetime(2026, 11, 27, 23).astimezone()
    clock = ManualClock(night)
    reflector = FakeReflector()
    loop = growth_loop(conn, clock, Prefer("sleep"), reflector)
    loop.step()
    assert loop.world.state.underway.move.label == "sleep"
    assert [c.day for c in reflector.contexts] == [night.date()]
    clock.advance(timedelta(hours=1))
    loop.step()
    assert len(reflector.contexts) == 1


class UnreachableAtFirst(FakeReflector):
    """A reflector whose model cannot be reached the first time it is asked."""

    def __init__(self):
        super().__init__()
        self.unreachable = True

    def reflect(self, context):
        if self.unreachable:
            self.unreachable = False
            self.contexts.append(context)
            raise ReflectionUnavailable
        return super().reflect(context)


def test_a_night_the_model_cannot_be_reached_is_looked_back_on_later(conn):
    night = local(2026, 11, 27, 23)
    clock = ManualClock(night)
    reflector = UnreachableAtFirst()
    loop = growth_loop(conn, clock, Prefer("sleep"), reflector)
    loop.step()  # falls asleep, and the model cannot be reached
    assert load_state_value(conn, "reflection") is None  # not marked as done
    clock.advance(TRY_REFLECTING_AGAIN_AFTER - timedelta(minutes=1))
    loop.step()
    assert len(reflector.contexts) == 1  # not tried again every tick
    clock.advance(timedelta(minutes=1))
    loop.step()
    assert [c.day for c in reflector.contexts] == [night.date(), night.date()]
    assert load_state_value(conn, "reflection") == {"day": "2026-11-27"}


def test_falling_asleep_just_after_4_am_looks_back_on_the_day_before_once(conn):
    late = local(2026, 11, 28, 4, 30)  # the day turned half an hour ago
    reflector = FakeReflector()
    loop = growth_loop(conn, ManualClock(late), Prefer("sleep"), reflector)
    loop.step()
    assert loop.world.state.underway.move.label == "sleep"
    assert [c.day for c in reflector.contexts] == [date(2026, 11, 27)]


def test_a_failed_reflection_call_while_a_note_arrives_does_not_stop_it(conn, tmp_path):
    night = datetime(2026, 11, 27, 23).astimezone()
    Memory(conn).remember(night - timedelta(hours=2), "home", "the lamp flickered", 0.6)
    with conn:  # recalled on enough days to be kept tonight, after the reflection
        conn.execute("UPDATE memories SET recall_days = ?", (KEEP_AFTER_DAYS,))
    reflector = WaitsThenFails(conn, tmp_path / "hearth.sqlite3")
    loop = growth_loop(conn, ManualClock(night), Prefer("sleep"), reflector)
    loop.step()  # falls asleep and reflects, and the call fails
    assert conn.execute("SELECT kept_at FROM memories").fetchone()[0] is not None
    assert Letters(conn).unread()


def test_without_sleep_reflection_comes_at_4_am(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    reflector = FakeReflector()
    loop = growth_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()  # catches up on the day before
    assert [str(c.day) for c in reflector.contexts] == ["2026-11-26"]

    clock.advance(timedelta(hours=13, minutes=59))  # 03:59 the next morning
    loop.step()
    assert len(reflector.contexts) == 1
    clock.advance(timedelta(minutes=1))  # 04:00
    loop.step()
    assert [str(c.day) for c in reflector.contexts] == ["2026-11-26", "2026-11-27"]


def test_the_last_reflected_day_survives_a_restart(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    reflector = FakeReflector()
    growth_loop(conn, clock, Prefer("tidy the den"), reflector).step()
    again = growth_loop(conn, clock, Prefer("tidy the den"), reflector)
    again.step()
    assert len(reflector.contexts) == 1


def test_a_new_belief_shows_in_the_feed(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    growth = Growth(conn)
    nap = next(a for a in TOWN.places["home"].activities if a.label == "take a nap")
    for number in range(3):
        started = AFTERNOON - timedelta(days=1, minutes=number)
        growth.record(started, nap, Snapshot(nap.label, started, 0.4, {}), 0.6, {}, 0.4)
    reflector = FakeReflector([ProposedBelief("Naps restore me.", nap.label, "lifts")])
    loop = Loop(
        conn, TOWN, clock, Prefer("tidy the den"), growth=growth, reflector=reflector
    )
    loop.step()
    assert 'came to believe: "Naps restore me."' in feed(conn, "noticed")


def test_reflection_is_offered_the_day_s_moments_and_keeps_what_it_chooses(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    memory = Memory(conn)
    yesterday = datetime(2026, 11, 26, 15).astimezone()
    memory.remember(yesterday, "garden", "found a blue feather", 0.6)
    memory.remember(yesterday - timedelta(days=1), "garden", "an older day", 0.6)
    reflector = FakeReflector(keep_first=True)
    growth_loop(conn, clock, Prefer("tidy the den"), reflector).step()

    [context] = reflector.contexts
    assert [m.text for m in context.memories] == ["found a blue feather"]
    row = conn.execute(
        "SELECT text, kept_at FROM memories WHERE at = ?",
        (storage.db_time(yesterday),),
    ).fetchone()
    assert row["text"] == "I'll remember this one."
    assert row["kept_at"] is not None


def test_a_line_its_day_bears_out_is_learned_and_can_be_let_go_of(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    yesterday = datetime(2026, 11, 26, 15).astimezone()
    Memory(conn).remember(
        yesterday, "garden", "found a blue feather by the stream", 0.6
    )
    reflector = FakeReflector(
        lines=[
            ProposedLine("I notice small bright things.", "found a blue feather"),
            ProposedLine("I am secretly a dragon.", "breathed fire all day"),
        ]
    )
    character = Character(conn, Identity("Juniper", "raccoon"))
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        character=character,
    )
    loop.step()
    assert 'learned about itself: "I notice small bright things."' in feed(
        conn, "noticed"
    )
    assert character.texts() == ["I notice small bright things."]

    reflector.lines, reflector.let_go_all = [], True
    clock.advance(timedelta(days=1))
    loop.step()
    assert [line.text for line in reflector.contexts[-1].lines] == [
        "I notice small bright things."
    ]
    assert 'changed its mind about itself: "I notice small bright things."' in feed(
        conn, "noticed"
    )
    assert character.texts() == []


def test_reflection_is_shown_the_owner_s_lines_and_may_let_an_unlocked_one_go(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    yesterday = datetime(2026, 11, 26, 15).astimezone()
    Memory(conn).remember(
        yesterday, "garden", "found a blue feather by the stream", 0.6
    )
    character = Character(conn, Identity("Juniper", "raccoon"))
    character.seed(
        (
            CharacterLine("Juniper decides its own day.", locked=True),
            CharacterLine("Juniper fears the stream."),
        ),
        yesterday - timedelta(days=1),
    )
    reflector = FakeReflector()
    reflector.let_go_all, reflector.let_go_evidence = True, "found a blue feather"
    Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        character=character,
    ).step()
    [context] = reflector.contexts
    # The locked line opens its prompt; the other it is shown by number.
    assert context.locked == ["Juniper decides its own day."]
    assert [line.text for line in context.lines] == ["Juniper fears the stream."]
    assert 'changed its mind about itself: "Juniper fears the stream."' in feed(
        conn, "noticed"
    )
    assert character.texts() == ["Juniper decides its own day."]


def test_each_night_s_summary_and_notes_are_kept_and_carried_forward(conn, tmp_path):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    reflector = FakeReflector()
    reflector.summary = "I found the old clock."
    reflector.notes = ["Try the clock spring.", "Write to the Keeper."]
    nights = Nights(conn)
    writer = FakeWriter()
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("write in the diary"),
        writer=writer,
        diary=Diary(tmp_path / "diary"),
        growth=Growth(conn),
        reflector=reflector,
        nights=nights,
    )
    loop.step()  # looks back on the 26th, then sits down to write
    night = nights.latest()
    assert (str(night.day), night.summary) == ("2026-11-26", "I found the old clock.")
    noticed = feed(conn, "noticed")
    assert 'left itself a note: "Try the clock spring."' in noticed
    clock.advance(timedelta(minutes=10))
    loop.step()
    [diary_context] = writer.contexts
    assert diary_context.earlier_nights == [night]

    reflector.summary, reflector.notes = "Quiet.", ["Write to the Keeper."]
    clock.advance(timedelta(days=1))
    loop.step()
    assert reflector.contexts[-1].earlier_nights == [night]
    assert nights.latest().notes == ("Write to the Keeper.",)
    carried = 'left itself a note: "Write to the Keeper."'
    assert feed(conn, "noticed").count(carried) == 1  # carried over, not new


def test_the_night_and_the_diary_are_given_the_same_day_a_year_before(conn, tmp_path):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    nights = Nights(conn)
    year = timedelta(days=YEAR_DAYS)
    then = clock.now() - year
    # A year before the 27th, and none a year before the 26th.
    kept = nights.record(date(2026, 11, 27) - year, then, "I met the heron.", ())
    reflector, writer = FakeReflector(), FakeWriter()
    loop = Loop(
        conn,
        TOWN,
        clock,
        ChooseFirst("write in the diary"),
        writer=writer,
        diary=Diary(tmp_path / "diary"),
        growth=Growth(conn),
        reflector=reflector,
        nights=nights,
    )
    loop.step()  # looks back on the 26th, then sits down to write
    assert reflector.contexts[-1].year_ago is None
    clock.advance(timedelta(minutes=10))
    loop.step()
    [diary_context] = writer.contexts
    assert diary_context.year_ago == kept
    clock.advance(timedelta(days=1))
    loop.step()  # looks back on the 27th
    assert reflector.contexts[-1].year_ago == kept


def test_a_memory_recalled_on_different_days_is_kept_at_night(conn):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    memory = Memory(conn)
    memory.remember(AFTERNOON - timedelta(days=3), "home", "a warm evening", 0.6)
    conn.execute("UPDATE memories SET recall_days = ?", (KEEP_AFTER_DAYS,))
    conn.commit()
    growth_loop(conn, clock, Prefer("tidy the den"), FakeReflector()).step()
    [kept_at] = conn.execute("SELECT kept_at FROM memories").fetchone()
    assert kept_at is not None


def test_a_new_town_does_not_look_back_on_a_day_before_it_began(conn):
    real = ManualClock(datetime(2026, 11, 28, 3).astimezone())
    town = TownClock.carry_on(real, 4)
    reflector = FakeReflector()
    loop = growth_loop(conn, town, Prefer("tidy the den"), reflector)
    loop.step()
    assert reflector.contexts == []
    real.advance(timedelta(hours=6))  # into day 2
    live(loop, real, hours=0.1)
    assert [day_of(context.day) for context in reflector.contexts] == [1]


def test_faded_memories_are_half_remembered_at_night(conn):
    clock = ManualClock(AFTERNOON)
    memory = Memory(conn)
    long_ago = AFTERNOON - timedelta(days=200)
    memory.remember(long_ago, "garden", "a robin sang", 0.6)  # the garden's first
    memory.remember(long_ago, "garden", "saw a heron standing in the reeds", 0.6)
    for (memory_id,) in conn.execute("SELECT id FROM memories").fetchall():
        memory.keep(memory_id, long_ago)
    reflector = FakeReflector()
    loop = growth_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    [context] = reflector.contexts
    assert [m.text for m in context.faded] == ["saw a heron standing in the reeds"]


def test_a_night_that_fails_partway_is_undone_and_looked_back_on_again(
    conn, monkeypatch
):
    clock = ManualClock(datetime(2026, 11, 27, 14).astimezone())
    growth = Growth(conn)
    nap = next(a for a in TOWN.places["home"].activities if a.label == "take a nap")
    for number in range(3):
        started = AFTERNOON - timedelta(days=1, minutes=number)
        growth.record(started, nap, Snapshot(nap.label, started, 0.4, {}), 0.6, {}, 0.4)
    reflector = FakeReflector([ProposedBelief("Naps restore me.", nap.label, "lifts")])
    reflector.summary = "I found the old clock."
    nights = Nights(conn)
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("tidy the den"),
        growth=growth,
        reflector=reflector,
        nights=nights,
    )
    # Its beliefs are replaced before the night's record fails to go in.
    locked_on(monkeypatch, Nights, "record")
    with pytest.raises(sqlite3.OperationalError):
        loop.step()
    assert Beliefs(conn).held() == []
    assert nights.latest() is None
    clock.advance(timedelta(minutes=1))
    loop.step()  # looks back on the 26th again, at the cost of one more call
    assert len(reflector.contexts) == 2
    assert [belief.text for belief in Beliefs(conn).held()] == ["Naps restore me."]
    assert feed(conn, "noticed").count('came to believe: "Naps restore me."') == 1
    assert nights.latest().summary == "I found the old clock."


# --- Threads ----------------------------------------------------------------------


def test_reflection_knows_friends_by_their_usernames(conn):
    mossy = People(conn).add("Mossy", AFTERNOON - timedelta(days=2))
    clock = ManualClock(AFTERNOON)
    reflector = FakeReflector()
    loop, _ = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()

    [context] = reflector.contexts
    assert context.people == {"keeper": "the Keeper", mossy.id: "Mossy"}


def test_reflection_opens_threads_and_the_feed_says_so(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(yesterday, "workshop", "took the pocket watch apart", 0.6)
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread("mending the pocket watch", "the pocket watch apart"),
        ProposedThread(
            "tell the Keeper about the watch",
            "took the pocket watch",
            kind="promise",
            person="keeper",
        ),
    ]
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()

    [context] = reflector.contexts
    assert context.people == {"keeper": "the Keeper"}
    assert context.crafts == ["music", "painting", "tinkering", "writing"]
    noticed = feed(conn, "noticed")
    assert 'took on a project: "mending the pocket watch"' in noticed
    assert 'made a promise: "tell the Keeper about the watch"' in noticed
    assert len(threads.open_threads()) == 2


def test_a_kept_promise_is_remembered_about_whom_it_was_to(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    memory = Memory(conn)
    memory.remember(
        yesterday - timedelta(days=1), "home", "read a note about stars", 0.6
    )
    memory.remember(yesterday, "home", "wrote back about the stars", 0.6)
    reflector = FakeReflector()
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    threads.revise(
        [
            ProposedThread(
                "write back about the stars",
                "a note about stars",
                kind="promise",
                person="keeper",
            )
        ],
        ["read a note about stars"],
        yesterday - timedelta(days=1),
    )
    [promise] = threads.open_threads()
    reflector.threads = [
        ProposedThread(promise.text, "wrote back about the stars", "done", promise.id)
    ]
    loop.step()
    assert 'kept a promise: "write back about the stars"' in feed(conn, "noticed")
    [person] = conn.execute(
        "SELECT person FROM memories WHERE text LIKE 'kept a promise%'"
    ).fetchone()
    assert person == "keeper"
    assert threads.open_threads() == []


def test_its_own_crafts_are_among_the_crafts_a_project_can_be_in(conn):
    clock = ManualClock(AFTERNOON)
    loop, crafts, reflector = asked(conn, clock)
    crafts.answer(crafts.waiting().id, True, clock.now())
    clock.advance(timedelta(days=1))
    loop.step()
    context = reflector.contexts[-1]
    assert context.crafts == [
        "music",
        "painting",
        "tinkering",
        "whittling",
        "writing",
    ]
    assert [craft.name for craft in context.own_crafts] == ["whittling"]


def test_a_promise_is_remembered_from_when_it_is_made(conn):
    clock = ManualClock(AFTERNOON)
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1), "workshop", "took the pocket watch apart", 0.6
    )
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread("mending the pocket watch", "the pocket watch apart"),
        ProposedThread(
            "tell the Keeper about the watch",
            "took the pocket watch",
            kind="promise",
            person="keeper",
        ),
    ]
    loop, _ = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    [(person, strength)] = conn.execute(
        "SELECT person, strength FROM memories WHERE text LIKE 'made a promise%'"
    ).fetchall()
    assert person == KEEPER
    assert strength >= PERSON_STRENGTH
    assert not conn.execute(
        "SELECT 1 FROM memories WHERE text LIKE 'took on a project%'"
    ).fetchall()


def test_finishing_a_project_is_kept_at_once(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(
        yesterday, "workshop", "fitted the last gear of the watch", 0.6
    )
    reflector = FakeReflector()
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    threads.revise(
        [ProposedThread("mending the pocket watch", "the last gear")],
        ["fitted the last gear of the watch"],
        yesterday - timedelta(days=1),
    )
    [project] = threads.open_threads()
    reflector.threads = [
        ProposedThread(project.text, "the last gear of the watch", "done", project.id)
    ]
    loop.step()
    assert 'finished: "mending the pocket watch"' in kept_texts(conn)


def test_moving_a_thread_on_brings_back_the_memories_it_was_opened_with(conn):
    clock = ManualClock(AFTERNOON)
    yesterday = AFTERNOON - timedelta(days=1)
    Memory(conn).remember(yesterday, "workshop", "took the pocket watch apart", 0.6)
    reflector = FakeReflector()
    reflector.threads = [
        ProposedThread("mending the pocket watch", "the pocket watch apart")
    ]
    loop, threads = threads_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    [project] = threads.open_threads()
    [(apart,)] = conn.execute(
        "SELECT id FROM memories WHERE text = 'took the pocket watch apart'"
    ).fetchall()
    assert threads.memories_of(project.id) == [apart]

    # A day later, it looks back on the day it fitted the mainspring.
    Memory(conn).remember(
        AFTERNOON + timedelta(hours=2), "workshop", "fitted the mainspring", 0.6
    )
    clock.advance(timedelta(days=1))
    reflector.threads = [
        ProposedThread(project.text, "fitted the mainspring", "open", project.id)
    ]
    loop.step()
    [(days,)] = conn.execute(
        "SELECT recall_days FROM memories WHERE id = ?", (apart,)
    ).fetchall()
    assert days == 1


# --- Interests --------------------------------------------------------------------


def test_reflection_feeds_interests_and_the_feed_says_what_changed(conn):
    clock = ManualClock(AFTERNOON)
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1), "home", "watched a moth circle the lamp", 0.6
    )
    reflector = FakeReflector()
    reflector.interests = [ProposedInterest("moths", "a moth circle the lamp")]
    loop, interests = interests_loop(conn, clock, Prefer("tidy the den"), reflector)
    loop.step()
    assert 'caught a spark of interest in "moths"' in feed(conn, "noticed")
    [moths] = interests.active(local(2026, 11, 27, 14).date())
    assert (moths.name, moths.stage) == ("moths", "spark")

    reflector.interests, reflector.let_go_interests = [], True
    clock.advance(timedelta(days=1))
    loop.step()
    assert [i.name for i in reflector.contexts[-1].interests] == ["moths"]
    assert 'lost interest in "moths"' in feed(conn, "noticed")
    assert interests.active(local(2026, 11, 28, 14).date()) == []


def measure(growth, label, at, lift, rest=0.2):
    """Record a go at `label` finishing at `at`, `lift` above doing nothing, with the
    rest need at `rest` after it."""
    activity = Activity(label, label, 30, frozenset(), {})
    before = Snapshot(label, at - timedelta(minutes=30), 0.5, {"rest": rest})
    growth.record(at, activity, before, 0.5 + lift, {"rest": rest}, 0.5)


def test_a_feed_an_activity_made_carries_how_that_activity_left_its_mood(conn):
    clock = ManualClock(AFTERNOON)
    Memory(conn).remember(
        AFTERNOON - timedelta(days=1), "home", "watched a moth circle the lamp", 0.6
    )
    reflector = FakeReflector()
    reflector.interests = [
        ProposedInterest("moths", "a moth circle the lamp", None, "curl up by the lamp")
    ]
    loop, _ = interests_loop(conn, clock, Prefer("tidy the den"), reflector)
    yesterday = AFTERNOON - timedelta(days=1)
    measure(loop.life.growth, "curl up by the lamp", yesterday, 0.04)
    measure(
        loop.life.growth, "curl up by the lamp", yesterday + timedelta(hours=1), 0.02
    )
    loop.step()
    [context] = reflector.contexts
    assert context.done == ["curl up by the lamp"]
    [row] = conn.execute("SELECT activity, lift FROM interest_feeds").fetchall()
    assert row["activity"] == "curl up by the lamp"
    assert row["lift"] == pytest.approx(0.03)


def test_after_days_of_being_tired_the_weakest_interests_fade(conn):
    clock = ManualClock(AFTERNOON)
    loop, interests = interests_loop(
        conn, clock, Prefer("tidy the den"), FakeReflector()
    )
    names = ["the moon", "moths", "kites", "rain", "old clocks"]
    interests.seed(names, AFTERNOON - timedelta(days=2))
    for back in (1, 2, 3):
        measure(
            loop.life.growth, "tidy the den", AFTERNOON - timedelta(days=back), 0, 0.8
        )
    loop.step()
    fading = [t for t in feed(conn, "noticed") if t.endswith("too tired to keep it up")]
    assert len(fading) == len(names) - TIRED_CAP


def test_one_tired_day_is_not_enough_to_let_interests_fade(conn):
    clock = ManualClock(AFTERNOON)
    loop, interests = interests_loop(
        conn, clock, Prefer("tidy the den"), FakeReflector()
    )
    interests.seed(
        ["the moon", "moths", "kites", "rain"], AFTERNOON - timedelta(days=2)
    )
    measure(loop.life.growth, "tidy the den", AFTERNOON - timedelta(days=1), 0, 0.8)
    loop.step()
    assert not [t for t in feed(conn, "noticed") if t.endswith("keep it up")]


def test_a_spark_nothing_fed_again_goes_out_at_night(conn):
    clock = ManualClock(AFTERNOON)
    loop, interests = interests_loop(
        conn, clock, Prefer("tidy the den"), FakeReflector()
    )
    long_ago = reflection_day(AFTERNOON) - timedelta(days=5)
    interests.revise(
        [ProposedInterest("kites", "a red kite")],
        [],
        ["I saw a red kite over the garden."],
        long_ago,
        AFTERNOON - timedelta(days=5),
    )
    loop.step()
    assert 'the spark of "kites" went out' in feed(conn, "noticed")


def test_interests_nothing_feeds_fade_away_at_night(conn):
    clock = ManualClock(AFTERNOON)
    reflector = FakeReflector()
    loop, interests = interests_loop(conn, clock, Prefer("tidy the den"), reflector)
    interests.seed(["the moon"], AFTERNOON - timedelta(days=40))
    loop.step()
    assert 'lost interest in "the moon"' in feed(conn, "noticed")


def test_a_hobby_with_enough_of_its_work_gone_out_is_mastered_at_night(conn):
    clock = ManualClock(AFTERNOON)
    works = Works(conn)
    loop, interests = interests_loop(
        conn, clock, Prefer("tidy the den"), FakeReflector(), works=works
    )
    today = reflection_day(AFTERNOON)
    said = ["I saw a pale moth by the lamp."]
    for back in range(HOBBY_NIGHTS + 1, 0, -1):
        day = today - timedelta(days=back)
        held = {i.name: i.id for i in interests.active(day)}
        proposed = ProposedInterest("moths", "a pale moth", held.get("moths"))
        interests.revise([proposed], [], said, day, AFTERNOON - timedelta(days=back))
    [moths] = interests.active(today)
    assert moths.stage == "hobby"
    for back, title in enumerate(["Moth", "Lamp", "Wings"], start=1):
        made = AFTERNOON - timedelta(days=back)
        works.piece("a poem", title, "Soft wings.", made, "home", interest=moths.id)
    loop.step()
    assert 'mastered "moths"' in feed(conn, "noticed")
    assert 'mastered "moths"' in kept_texts(conn)
    [mastered] = interests.active(today)
    assert (mastered.stage, mastered.mastered) == ("mastered", True)


# --- What it settles about itself -------------------------------------------------


def settling_loop(conn, reflector, settled):
    """A loop whose reflection, on its first step, looks back on yesterday, when it
    wrote back to the Keeper and pinned a wish."""
    yesterday = AFTERNOON - timedelta(days=1)
    letters, board = Letters(conn), Board(conn)
    note = letters.leave(KEEPER, yesterday, "What is your favorite color?")
    letters.mark_read([note], yesterday)
    letters.reply(
        [note], yesterday + timedelta(hours=1), "My favorite color is blue, like a jay."
    )
    board.pin(yesterday + timedelta(hours=2), "wish", "I wish for a blue lantern.")
    return Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("tidy the den"),
        growth=Growth(conn),
        reflector=reflector,
        letters=letters,
        board=board,
        keeper="the Keeper",
        settled=settled,
    )


def test_reflection_settles_what_it_said_about_itself_in_its_own_words(conn):
    settled = Settled(conn)
    reflector = FakeReflector()
    reflector.settled = [
        ProposedStatement(
            "favorite color", "My favorite color is blue.", "My favorite color is blue"
        ),
        ProposedStatement("colors", "I like every color.", "What is your favorite"),
    ]
    settling_loop(conn, reflector, settled).step()
    [context] = reflector.contexts
    assert [piece.what for piece in context.written] == [
        "your reply to the Keeper",
        "the wish you pinned",
    ]
    assert [s.text for s in settled.held()] == ["My favorite color is blue."]
    assert 'settled something about itself: "My favorite color is blue."' in feed(
        conn, "noticed"
    )


def test_saying_something_new_about_the_same_thing_is_noticed(conn):
    settled = Settled(conn)
    settled.revise(
        [ProposedStatement("favorite color", "Mine is green.", "my favorite is green")],
        ["Oh, my favorite is green."],
        AFTERNOON - timedelta(days=5),
    )
    reflector = FakeReflector()
    reflector.settled = [
        ProposedStatement(
            "favorite color", "My favorite color is blue.", "My favorite color is blue"
        )
    ]
    settling_loop(conn, reflector, settled).step()
    [context] = reflector.contexts
    assert [s.text for s in context.settled] == ["Mine is green."]
    assert (
        'changed what it says about favorite color: "My favorite color is blue."'
        in feed(conn, "noticed")
    )


# --- Views ------------------------------------------------------------------------


def viewing_loop(conn, tmp_path, reflector, views):
    """A loop whose reflection, on its first step, looks back on yesterday, when its
    diary was about the stream."""
    yesterday = AFTERNOON - timedelta(days=1)
    diary = Diary(tmp_path / "diary")
    diary.write(yesterday, "The stream was loud and cold today. I liked it.")
    return Loop(
        conn,
        TOWN,
        ManualClock(AFTERNOON),
        Prefer("tidy the den"),
        diary=diary,
        growth=Growth(conn),
        reflector=reflector,
        views=views,
    )


def test_a_place_on_its_mind_two_days_in_a_week_is_shown_and_can_get_a_view(
    conn, tmp_path
):
    views = Views(conn)
    yesterday = reflection_day(AFTERNOON - timedelta(days=1))
    views.note_on_mind(yesterday - timedelta(days=3), {"place:stream": "I sat by it."})
    reflector = FakeReflector()
    reflector.views = [
        ProposedView("place:stream", "The stream wakes me up.", "loud and cold")
    ]
    viewing_loop(conn, tmp_path, reflector, views).step()
    [context] = reflector.contexts
    [item] = context.on_mind
    assert (item.name, item.view) == ("the path by the stream", None)
    assert [said for _, said in item.said] == [
        "The stream was loud and cold today.",
        "I sat by it.",
    ]
    [view] = views.current()
    assert view.text == "The stream wakes me up."
    assert 'came to think of the path by the stream: "The stream wakes me up."' in feed(
        conn, "noticed"
    )


def test_one_day_on_its_mind_is_not_enough_for_a_view(conn, tmp_path):
    reflector = FakeReflector()
    viewing_loop(conn, tmp_path, reflector, Views(conn)).step()
    [context] = reflector.contexts
    assert not context.on_mind


def test_a_view_left_unthought_for_weeks_is_let_go(conn, tmp_path):
    views = Views(conn)
    long_ago = reflection_day(AFTERNOON) - timedelta(days=40)
    views.revise(
        [ProposedView("place:garden", "The garden is mine.", "the garden is mine")],
        {"place:garden": ["I think the garden is mine."]},
        {"place:garden": "the garden"},
        long_ago,
        AFTERNOON - timedelta(days=40),
    )
    viewing_loop(conn, tmp_path, FakeReflector(), views).step()
    assert views.current() == []
    assert "let go of what it thought of the garden" in feed(conn, "noticed")
