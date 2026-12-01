"""The front door's tests' fixtures: the front door itself, run with PHP's own
test server (see tests/front_door.py)."""

import pytest
from front_door import running_front_door


@pytest.fixture
def front_door(tmp_path):
    """The front door, served by PHP's test server, with settings of its own."""
    with running_front_door(tmp_path) as port:
        yield port
