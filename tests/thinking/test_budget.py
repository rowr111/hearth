from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from hearth import storage
from hearth.thinking.budget import SEARCH_PRICE, Budget, Usage, cost
from hearth.town.clock import ManualClock

HAIKU = "claude-haiku-5-5"
OPUS = "claude-opus-5-5"
MORNING = datetime(2026, 11, 27, 9).astimezone()


@pytest.fixture
def conn(tmp_path):
    connection = storage.connect(tmp_path / "hearth.sqlite3")
    yield connection
    connection.close()


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (Usage(input_tokens=1_000_000, output_tokens=0), 0.10),
        (Usage(input_tokens=0, output_tokens=1_000_000), 0.50),
        (Usage(input_tokens=0, output_tokens=0, cache_read_tokens=1_000_000), 0.01),
        (Usage(input_tokens=0, output_tokens=0, cache_write_tokens=1_000_000), 0.20),
        (Usage(input_tokens=1200, output_tokens=300), 0.00027),
    ],
)
def test_the_cost_of_a_call(usage, expected):
    assert cost(HAIKU, usage) == pytest.approx(expected)


def test_an_unknown_model_has_no_rates():
    with pytest.raises(ValueError, match="No rates"):
        cost("claude-mystery-1", Usage(1, 1))


def test_spending_adds_up_and_is_saved(conn):
    clock = ManualClock(MORNING)
    budget = Budget(conn, clock, allowance_usd=1.0)
    budget.record(HAIKU, Usage(input_tokens=1_000_000, output_tokens=0))
    budget.record(HAIKU, Usage(input_tokens=1_000_000, output_tokens=0))
    assert budget.spent_today() == pytest.approx(0.20)
    assert budget.calls_today() == 2
    assert budget.remaining() == pytest.approx(0.80)

    reopened = Budget(conn, clock, allowance_usd=1.0)
    assert reopened.spent_today() == pytest.approx(0.20)
    assert reopened.calls_today() == 2


def test_a_new_day_starts_fresh(conn):
    clock = ManualClock(MORNING)
    budget = Budget(conn, clock, allowance_usd=1.0)
    budget.record(HAIKU, Usage(input_tokens=1_000_000, output_tokens=0))
    clock.advance(timedelta(days=1))
    assert budget.spent_today() == 0.0
    budget.record(HAIKU, Usage(input_tokens=0, output_tokens=1_000_000))
    assert budget.spent_today() == pytest.approx(0.50)
    assert budget.calls_today() == 1


def test_the_allowance_runs_out(conn):
    budget = Budget(conn, ManualClock(MORNING), allowance_usd=0.15)
    assert not budget.exhausted()
    budget.record(HAIKU, Usage(input_tokens=1_000_000, output_tokens=0))
    assert not budget.exhausted()
    budget.record(HAIKU, Usage(input_tokens=1_000_000, output_tokens=0))
    assert budget.exhausted()
    assert budget.remaining() == 0.0


def test_a_zero_allowance_is_spent_from_the_start(conn):
    assert Budget(conn, ManualClock(MORNING), allowance_usd=0).exhausted()


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (Usage(input_tokens=1_000_000, output_tokens=0), 4.00),
        (Usage(input_tokens=0, output_tokens=1_000_000), 20.00),
        (Usage(input_tokens=0, output_tokens=0, cache_read_tokens=1_000_000), 0.20),
        (Usage(input_tokens=0, output_tokens=0, cache_write_tokens=1_000_000), 8.00),
    ],
)
def test_the_cost_of_an_opus_call(usage, expected):
    assert cost(OPUS, usage) == pytest.approx(expected)


@pytest.mark.parametrize("model", ["claude-opus-5", "claude-opus-4-8"])
def test_the_models_a_refused_call_falls_back_to_are_priced(model):
    million_each = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost(model, million_each) == pytest.approx(5.00 + 25.00)


def test_opus_may_only_use_the_first_three_quarters_of_the_allowance(conn):
    budget = Budget(conn, ManualClock(MORNING), allowance_usd=1.0)
    assert budget.allows(OPUS)
    assert budget.allows(HAIKU)

    budget.record(HAIKU, Usage(input_tokens=7_000_000, output_tokens=0))  # $0.70
    assert budget.allows(OPUS)
    budget.record(HAIKU, Usage(input_tokens=1_000_000, output_tokens=0))  # $0.80
    assert not budget.allows(OPUS)
    assert budget.allows(HAIKU)

    budget.record(HAIKU, Usage(input_tokens=2_000_000, output_tokens=0))  # $1.00
    assert not budget.allows(HAIKU)
    assert budget.exhausted()


def test_nothing_is_allowed_on_a_zero_allowance(conn):
    budget = Budget(conn, ManualClock(MORNING), allowance_usd=0)
    assert not budget.allows(OPUS)
    assert not budget.allows(HAIKU)


def test_usage_is_read_from_an_api_response():
    api = SimpleNamespace(
        input_tokens=1200,
        output_tokens=300,
        cache_read_input_tokens=900,
        cache_creation_input_tokens=None,
    )
    assert Usage.from_api(api) == Usage(1200, 300, 900, 0)
    assert Usage.from_api(SimpleNamespace(input_tokens=5, output_tokens=7)) == Usage(
        5, 7
    )


def test_web_searches_are_read_from_a_response_and_cost_a_cent_each():
    api = SimpleNamespace(
        input_tokens=1200,
        output_tokens=300,
        server_tool_use=SimpleNamespace(web_search_requests=3, web_fetch_requests=1),
    )
    usage = Usage.from_api(api)
    assert usage.web_searches == 3
    assert SEARCH_PRICE == 0.01
    assert cost(HAIKU, usage) == pytest.approx(0.00027 + 3 * SEARCH_PRICE)


def test_recording_a_cost_after_someone_else_wrote_meanwhile_still_saves(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    other = storage.connect(path)
    try:
        budget = Budget(conn, ManualClock(MORNING), 3.0)
        conn.execute("SELECT name FROM state").fetchall()  # a read, left open
        with other:  # meanwhile, as the note page might
            storage.save_state(other, "elsewhere", {"wrote": True}, MORNING)
        budget.record(HAIKU, Usage(input_tokens=1200, output_tokens=300))
        assert Budget(other, ManualClock(MORNING), 3.0).calls_today() == 1
    finally:
        conn.close()
        other.close()


# --- Translating the pages --------------------------------------------------------


def test_translating_keeps_a_total_of_its_own_within_the_day_s(conn):
    budget = Budget(conn, ManualClock(MORNING), allowance_usd=1.00)
    spent = budget.record(
        HAIKU, Usage(input_tokens=0, output_tokens=100_000), translating=True
    )
    budget.record(HAIKU, Usage(input_tokens=0, output_tokens=100_000))
    assert budget.translating_today() == pytest.approx(spent)
    assert budget.spent_today() == pytest.approx(2 * spent)
    # It is kept with the day's spending, so it survives a restart.
    again = Budget(conn, ManualClock(MORNING), allowance_usd=1.00)
    assert again.translating_today() == pytest.approx(spent)


def test_translating_may_use_only_its_share_of_the_allowance(conn):
    budget = Budget(conn, ManualClock(MORNING), allowance_usd=1.00)
    assert budget.translating_ceiling() == pytest.approx(0.10)
    assert budget.allows_translating(HAIKU)
    # $0.10 of translating: its share is used, though the allowance is not.
    budget.record(HAIKU, Usage(input_tokens=0, output_tokens=200_000), translating=True)
    assert not budget.allows_translating(HAIKU)
    assert budget.allows(HAIKU)


def test_translating_stops_with_the_allowance_too(conn):
    budget = Budget(conn, ManualClock(MORNING), allowance_usd=1.00)
    budget.record(HAIKU, Usage(input_tokens=0, output_tokens=2_000_000))
    assert budget.translating_today() == 0.0
    assert not budget.allows_translating(HAIKU)


def test_translating_starts_again_each_day(conn):
    clock = ManualClock(MORNING)
    budget = Budget(conn, clock, allowance_usd=1.00)
    budget.record(HAIKU, Usage(input_tokens=0, output_tokens=200_000), translating=True)
    clock.advance(timedelta(days=1))
    assert budget.translating_today() == 0.0
    assert budget.allows_translating(HAIKU)
