"""What the tests of the resident's measurements and beliefs share (see
resident.growth and resident.beliefs): a moment, two activities, one of them a
craft, and a way to measure goes at one."""

from datetime import UTC, datetime, timedelta

from hearth.resident.growth import Snapshot
from hearth.town.moves import Activity

START = datetime(2026, 11, 27, 9, tzinfo=UTC)

TINKER = Activity(
    "tinker at the workbench",
    "tinkering at the workbench",
    45,
    frozenset(),
    {"expression": 0.4},
    skill="tinkering",
)
SWEEP = Activity("sweep the floor", "sweeping the floor", 20, frozenset(), {})


def measure(growth, activity, change, times=1, at=START):
    """Record `times` goes that each left mood `change` above doing nothing."""
    for number in range(times):
        started = at + timedelta(minutes=number)
        before = Snapshot(activity.label, started, 0.5, {"expression": 0.6})
        growth.record(started, activity, before, 0.5 + change, {"expression": 0.2}, 0.5)
