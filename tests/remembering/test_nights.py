from datetime import date, datetime, timedelta

import pytest

from hearth import storage
from hearth.remembering.nights import Night, Nights

NIGHT = datetime(2026, 11, 27, 23).astimezone()


@pytest.fixture
def nights(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Nights(conn)
    conn.close()


def test_a_night_is_kept_with_its_summary_and_notes(nights):
    kept = nights.record(
        date(2026, 11, 27), NIGHT, "The clock ticks again.", ("Oil the hinge.",)
    )
    assert nights.latest() == kept
    assert kept == Night(
        date(2026, 11, 27), NIGHT, "The clock ticks again.", ("Oil the hinge.",)
    )


def test_there_is_no_latest_night_before_the_first(nights):
    assert nights.latest() is None
    assert nights.recent(3) == []


def test_recent_nights_come_oldest_first_and_can_stop_before_a_day(nights):
    for offset in range(5):
        day = date(2026, 11, 23) + timedelta(days=offset)
        nights.record(day, NIGHT - timedelta(days=4 - offset), f"Day {offset}.", ())
    assert [n.summary for n in nights.recent(3)] == ["Day 2.", "Day 3.", "Day 4."]
    before = nights.recent(3, before=date(2026, 11, 26))
    assert [n.summary for n in before] == ["Day 0.", "Day 1.", "Day 2."]


def test_the_night_that_looked_back_on_a_day_is_found_by_its_day(nights):
    kept = nights.record(date(2026, 11, 26), NIGHT, "Rain.", ("Dry the boots.",))
    nights.record(date(2026, 11, 27), NIGHT, "Sun.", ())
    assert nights.on(date(2026, 11, 26)) == kept
    assert nights.on(date(2026, 11, 25)) is None


def test_looking_back_on_a_day_again_replaces_what_was_kept(nights):
    nights.record(date(2026, 11, 27), NIGHT, "First.", ("One.",))
    nights.record(date(2026, 11, 27), NIGHT, "Second.", ())
    [night] = nights.recent(5)
    assert (night.summary, night.notes) == ("Second.", ())
