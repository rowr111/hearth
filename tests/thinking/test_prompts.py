from dataclasses import replace
from datetime import date, datetime, timedelta

from hearth.remembering.memory import FeedEntry
from hearth.remembering.nights import Night
from hearth.resident.crafts import PracticeNote
from hearth.thinking import prompts

MORNING = datetime(2026, 11, 27, 9).astimezone()


def test_a_section_is_a_heading_over_its_items_or_nothing():
    assert prompts.bulleted("Lately:", ["rain", "moss"]) == [
        "",
        "Lately:",
        "- rain",
        "- moss",
    ]
    assert prompts.bulleted("Lately:", []) == []


def test_its_day_so_far_is_its_newest_lines_without_what_it_only_started():
    today = [FeedEntry(1, MORNING, "did", "started a walk")] + [
        FeedEntry(n, MORNING, "did", f"went on {n}")
        for n in range(prompts.FEED_LINES + 5)
    ]
    told = prompts.today_so_far(today)
    assert len(told) == prompts.FEED_LINES
    assert told[0] == "09:00 went on 5"
    assert not [line for line in told if "started" in line]


def test_the_last_few_days_and_the_notes_left_come_from_its_nights():
    nights = [
        Night(date(2000, 1, 1), MORNING, "A quiet day.", ("Try the reeds.",)),
        Night(date(2000, 1, 2), MORNING, "", ("Oil the hinge.",)),
    ]
    assert prompts.days_in_brief(nights) == ["day 1 of year 1: A quiet day."]
    assert prompts.last_notes(nights) == ("Oil the hinge.",)
    assert prompts.last_notes([]) == ()


def test_what_it_is_into_and_its_crafts_are_each_a_line():
    assert prompts.into_line(["rain", "moss"]) == "What you are into: rain and moss."
    assert prompts.crafts_line({"tinkering": "learning", "music": "skilled"}) == (
        "Your crafts: tinkering (learning), music (skilled)."
    )


def test_its_day_is_told_with_its_notes_on_the_craft():
    today = [
        FeedEntry(1, MORNING - timedelta(hours=2), "did", "started a walk"),
        FeedEntry(2, MORNING - timedelta(hours=1), "noticed", "rain on the roof"),
    ]
    note = PracticeNote(MORNING - timedelta(days=1), "music", "Slower is better.")
    at_work = prompts.AtWork(
        MORNING,
        "music",
        "You feel content.",
        doing="making up a tune at the old keyboard",
        today=today,
        known=["the workshop is cozy"],
        interests=["rain"],
        threads=["mending the pocket watch"],
        practice_notes=[note],
    )
    lines = at_work.lines()
    assert lines[1] == "You are making up a tune at the old keyboard."
    # What it only started is left out.
    assert "Today so far:" in lines
    assert not [line for line in lines if "started" in line]
    assert [line for line in lines if "rain on the roof" in line]
    assert "You feel content." in lines
    assert "- the workshop is cozy" in lines
    assert "What you are into: rain." in lines
    assert "- mending the pocket watch" in lines
    assert "Your latest notes on music:" in lines
    assert lines[-1].endswith(": Slower is better.")


def test_where_it_is_is_told_without_its_key():
    around = prompts.Surroundings(
        "place_one",
        "the meadow",
        "Long grass.",
        ("a stile",),
        "morning",
        "9:00 am",
        "Outside it is sunny.",
        "lying in the grass",
    )
    assert around.lines() == [
        "Where it is: the meadow. Long grass.",
        "Around it: a stile.",
        "The time: morning, 9:00 am.",
        "The weather: Outside it is sunny.",
    ]
    bare = replace(around, things=(), weather="")
    assert bare.lines() == [
        "Where it is: the meadow. Long grass.",
        "The time: morning, 9:00 am.",
    ]
