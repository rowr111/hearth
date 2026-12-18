"""The front door's tests' fixtures: the front door itself, run with PHP's own
test server (see tests/front_door.py)."""

import pytest
from front_door import running_php


@pytest.fixture(scope="session")
def php_server(tmp_path_factory):
    """PHP's test server, one for each test worker."""
    with running_php(tmp_path_factory.mktemp("php")) as server:
        yield server


@pytest.fixture
def front_door(php_server, tmp_path):
    """The front door, with settings and data of its own in tmp_path: its port."""
    return php_server.serve(tmp_path)
