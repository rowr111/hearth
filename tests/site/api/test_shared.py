"""What every page's data has in common (see api.shared): it is worded in the
reader's language, sent as plain ASCII, what the resident wrote comes as text,
never HTML, and its times carry the moments they were."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from api_town import (
    JUNIPER_IN_JAPANESE,
    NOW,
    RESIDENT,
    in_japanese,
    strings,
    think,
)

from hearth.remembering.nights import Nights
from hearth.resident.character import Character, ProposedLine
from hearth.resident.threads import ProposedThread, Threads
from hearth.site.api.days import days
from hearth.site.api.details import details
from hearth.site.api.frame import frame
from hearth.site.api.memories import memories
from hearth.site.api.shared.page import form_id, real_moment, town_moment
from hearth.site.api.who_it_is import who_it_is
from hearth.site.when import real_when, town_clock, town_when
from hearth.town.clock import ManualClock, TownClock, to_local


@pytest.mark.parametrize(
    ("make", "keys"),
    [
        (details, ("details.told", "details.thinking", "details.feed")),
        (
            who_it_is,
            (
                "self.on_mind",
                "self.sheet",
                "self.written_for",
                "self.added_by",
                "self.changed",
                "self.decided",
                "self.said",
                "self.thinks",
                "self.into",
                "self.practices",
                "self.spending",
                "self.nothing_open",
                "self.still_you_wrote",
                "self.no_changes",
                "self.nothing_decided",
                "self.nothing_settled",
                "self.no_views",
                "self.nothing_in_particular",
                "self.no_practice",
            ),
        ),
        (
            days,
            (
                "days.last_night",
                "days.not_looked_back",
                "days.days_before",
                "days.diary",
                "days.thoughts",
                "days.found",
                "days.closed",
                "days.board",
                "days.nothing_kept",
                "days.nothing_closed",
                "days.nothing_pinned",
            ),
        ),
        (
            memories,
            ("memories.kept", "memories.strongest", "memories.nothing_kept"),
        ),
    ],
)
def test_each_page_in_japanese_is_worded_in_japanese(world, make, keys):
    _, context = world
    wording = context.assets.wording
    english, words = wording["en"], wording["ja"]
    shown = strings(make(in_japanese(context)))
    for key in keys:
        assert words.say(key, name=JUNIPER_IN_JAPANESE) in shown, key
        assert english.say(key, name="Juniper") not in shown, key


def test_the_data_is_sent_as_plain_ascii(world):
    conn, context = world
    think(conn, NOW, "That loose spring again.")
    japanese = in_japanese(context)
    for data in (
        frame(japanese),
        details(japanese),
        who_it_is(japanese),
        days(japanese, thoughts=True),
        memories(japanese),
    ):
        assert json.dumps(data).isascii()


def test_what_it_wrote_comes_as_text_never_html(world):
    conn, context = world
    risky = "<script>x</script>"
    day = [f"I saw {risky} by the lamp today."]
    Character(conn, RESIDENT).revise(
        [ProposedLine(f"I like {risky}.", "by the lamp today")], [], day, NOW
    )
    Threads(conn).revise(
        [ProposedThread(f"find {risky}", "by the lamp today")], day, NOW
    )
    Nights(conn).record(NOW.date() - timedelta(days=1), NOW, risky, (risky,))
    # The app shows it as text, as it is: never escaped here, never read as HTML.
    assert f"I like {risky}." in strings(who_it_is(context))
    assert risky in strings(days(context))
    for make in (details, who_it_is, days, memories):
        assert "&lt;" not in json.dumps(make(context))


def test_a_town_moment_carries_the_real_moment_it_was(town):
    _, owner, _ = town
    words = owner.words
    real = ManualClock(datetime(2026, 11, 28, 3, tzinfo=UTC))
    clock = TownClock.carry_on(real, 4)
    real.advance(timedelta(hours=2))
    moment = clock.now()
    then = to_local(real.now())
    assert town_moment(words, moment, clock) == {
        "shown": town_when(words, moment),
        "datetime": then.isoformat(),
        "title": f"{real_when(words, then)} (real time)",
    }
    # The town ran four times as fast: its moment is not the real one.
    assert town_when(words, moment) != town_when(words, then)
    # Or only its time of day.
    shown = town_moment(words, moment, clock, time_only=True)["shown"]
    assert shown == town_clock(words, moment)


def test_a_real_moment_says_when_it_was_for_machines_too(town):
    _, owner, _ = town
    assert real_moment(owner.words, NOW) == {
        "shown": real_when(owner.words, NOW),
        "datetime": to_local(NOW).isoformat(),
    }


@pytest.mark.parametrize(
    ("text", "id_"),
    [
        ("7", 7),
        ("120", 120),
        ("9" * 18, int("9" * 18)),
        # Each id one way: no leading zero, sign or space, and ASCII digits alone.
        ("07", None),
        ("0", None),
        ("+7", None),
        (" 7", None),
        ("7\n", None),
        (chr(0xFF17), None),
        ("9" * 19, None),
        ("", None),
    ],
)
def test_an_id_from_a_form_is_written_one_way(text, id_):
    assert form_id(text) == id_
