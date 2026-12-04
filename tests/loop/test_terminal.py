from datetime import timedelta

from loop_town import (
    AFTERNOON,
    TOWN,
    Prefer,
    feed,
    live,
    offered,
)

from hearth.loop import Loop
from hearth.remembering.lookups import BREATHER, Lookups, Source
from hearth.resident.threads import ProposedThread, Threads
from hearth.thinking.looking import LookedUp
from hearth.town.clock import ManualClock, reflection_day

# --- Looking things up ------------------------------------------------------------


MOSS = "why does moss grow thickest on the shady side?"
MOSS_PAGE = Source("Moss - Wikipedia", "https://en.wikipedia.org/wiki/Moss")


class FakeLooker:
    def __init__(self, found):
        self.found = found
        self.contexts = []

    def look_up(self, context):
        self.contexts.append(context)
        return self.found


def lookup_loop(conn, clock, looker, **more):
    threads = Threads(conn, names=["Juniper", "the Keeper"])
    loop = Loop(
        conn,
        TOWN,
        clock,
        Prefer("look something up at the old terminal", "sort the jars of parts"),
        threads=threads,
        keeper="the Keeper",
        looker=looker,
        lookups=Lookups(conn),
        **more,
    )
    loop.world.state.location = "workshop"
    return loop, threads


def wonder_about_moss(threads, at):
    proposed = ProposedThread(MOSS, "green moss on the north side", kind="question")
    [thread] = threads.revise([proposed], ["green moss on the north side"], at).opened
    return thread


def test_the_old_terminal_is_on_offer_only_with_something_to_look_up(conn):
    clock = ManualClock(AFTERNOON)
    loop, threads = lookup_loop(conn, clock, FakeLooker(None))
    assert "look something up at the old terminal" not in offered(loop)
    wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    assert "look something up at the old terminal" in offered(loop)
    notice = f'At the old terminal you could look up "{MOSS}".'
    assert notice in loop.world.observe().notices


def test_with_no_way_to_look_things_up_the_old_terminal_is_not_offered(conn):
    clock = ManualClock(AFTERNOON)
    loop, threads = lookup_loop(conn, clock, None)
    wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    assert "look something up at the old terminal" not in offered(loop)
    assert not any("old terminal" in notice for notice in loop.world.observe().notices)


def test_what_it_looks_up_goes_in_the_feed_and_is_remembered_with_its_question(
    conn,
):
    clock = ManualClock(AFTERNOON)
    found = LookedUp("Moss keeps damp in the shade.", (MOSS_PAGE,), 2, 1)
    looker = FakeLooker(found)
    loop, threads = lookup_loop(conn, clock, looker)
    thread = wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    live(loop, clock, hours=1)
    [context] = looker.contexts
    assert (context.topic.kind, context.topic.text, context.before) == (
        "question",
        MOSS,
        [],
    )
    line = f'looked up "{MOSS}": "Moss keeps damp in the shade." (en.wikipedia.org)'
    assert line in feed(conn, "noticed")
    [sitting] = Lookups(conn).on(reflection_day(AFTERNOON))
    assert (sitting.text, sitting.sources, sitting.searches, sitting.pages) == (
        "Moss keeps damp in the shade.",
        (MOSS_PAGE,),
        2,
        1,
    )
    [memory_id] = threads.memories_of(thread.id)
    [text] = conn.execute(
        "SELECT text FROM memories WHERE id = ?", (memory_id,)
    ).fetchone()
    assert text == f'looked up "{MOSS}" at the old terminal: "{found.text}"'
    assert "something to look up" not in loop.world.conditions


def test_a_sitting_counts_even_when_the_old_terminal_will_not_wake(conn):
    clock = ManualClock(AFTERNOON)
    loop, threads = lookup_loop(conn, clock, FakeLooker(None))
    wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    live(loop, clock, hours=1)
    assert "sat at the old terminal, but it only hummed and showed nothing" in feed(
        conn, "did"
    )
    [sitting] = Lookups(conn).on(reflection_day(AFTERNOON))
    assert sitting.text is None
    assert "something to look up" not in loop.world.conditions
    clock.advance(BREATHER)
    assert "something to look up" in loop.world.conditions


def test_thinking_better_of_a_topic_leaves_it_out_of_the_feed_and_memory(conn):
    clock = ManualClock(AFTERNOON)
    declined = LookedUp("", (), 0, 0, declined=True)
    loop, threads = lookup_loop(conn, clock, FakeLooker(declined))
    thread = wonder_about_moss(threads, AFTERNOON - timedelta(days=1))
    live(loop, clock, hours=1)
    assert "sat down at the old terminal, then thought better of it" in feed(
        conn, "did"
    )
    assert not [text for text in feed(conn) if "moss" in text]
    assert threads.memories_of(thread.id) == []
    [sitting] = Lookups(conn).on(reflection_day(AFTERNOON))
    assert sitting.outcome == "declined"
    clock.advance(BREATHER)
    assert "something to look up" not in loop.world.conditions  # it waits
