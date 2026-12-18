"""The day's spending the thinking tests share."""

import pytest
from fakes import NOW, PRICES

from hearth.thinking.budget import Budget
from hearth.town.clock import ManualClock

ALLOWANCE = 3.0


@pytest.fixture
def budget(request, conn):
    """Today's spending, none of it spent yet: $3.00 a day at Claude's prices, or the
    allowance of the test's `allowance` marker."""
    marker = request.node.get_closest_marker("allowance")
    allowance = marker.args[0] if marker is not None else ALLOWANCE
    return Budget(conn, ManualClock(NOW), allowance, PRICES)
