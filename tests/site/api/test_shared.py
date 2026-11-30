"""What every page's data has in common (see api.shared): it is worded in the
reader's language, sent as plain ASCII, and what the resident wrote comes as text,
never HTML."""

import json
from datetime import timedelta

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
from hearth.site.api.who_it_is import who_it_is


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
    english, words = context.wording["en"], context.wording["ja"]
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
