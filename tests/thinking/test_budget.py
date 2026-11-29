from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.thinking.budget import WRITING_SHARE, Budget, Prices, Rates, Usage
from hearth.town.clock import ManualClock

# A small model and a big one, with prices of their own, so these tests do not change
# when the real ones in models/models.toml do.
SMALL = "small-model"
BIG = "big-model"
PRICES = Prices(
    {
        SMALL: Rates(input=0.10, output=0.50, cache_read=0.01, cache_write=0.20),
        BIG: Rates(input=4.00, output=20.00, cache_read=0.20, cache_write=8.00),
    },
    search=0.01,
    writing_model=BIG,
)
MORNING = datetime(2026, 11, 27, 9).astimezone()


def budget_of(conn, allowance, clock=None, prices=PRICES):
    return Budget(conn, clock or ManualClock(MORNING), allowance, prices)


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (Usage(input_tokens=1_000_000, output_tokens=0), 0.10),
        (Usage(input_tokens=0, output_tokens=1_000_000), 0.50),
        (Usage(input_tokens=0, output_tokens=0, cache_read_tokens=1_000_000), 0.01),
        (Usage(input_tokens=0, output_tokens=0, cache_write_tokens=1_000_000), 0.20),
        (Usage(input_tokens=1200, output_tokens=300), 0.00027),
        (Usage(input_tokens=1200, output_tokens=300, web_searches=3), 0.03027),
    ],
)
def test_the_cost_of_a_call(usage, expected):
    assert PRICES.cost(SMALL, usage) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (Usage(input_tokens=1_000_000, output_tokens=0), 4.00),
        (Usage(input_tokens=0, output_tokens=1_000_000), 20.00),
        (Usage(input_tokens=0, output_tokens=0, cache_read_tokens=1_000_000), 0.20),
        (Usage(input_tokens=0, output_tokens=0, cache_write_tokens=1_000_000), 8.00),
    ],
)
def test_each_model_costs_its_own(usage, expected):
    assert PRICES.cost(BIG, usage) == pytest.approx(expected)


def test_an_unknown_model_has_no_rates():
    assert PRICES.knows(SMALL)
    assert not PRICES.knows("mystery-1")
    with pytest.raises(ValueError, match="No rates"):
        PRICES.cost("mystery-1", Usage(1, 1))


def test_with_a_free_provider_every_model_costs_nothing_but_is_counted(conn):
    free = Prices({}, writing_model="local-big", free=True)
    assert free.knows("anything-at-all")
    assert free.cost("anything-at-all", Usage(1_000_000, 1_000_000)) == 0.0
    budget = budget_of(conn, 1.0, prices=free)
    budget.record("anything-at-all", Usage(1_000_000, 1_000_000))
    assert (budget.spent_today(), budget.calls_today()) == (0.0, 1)


def test_spending_adds_up_and_is_saved(conn):
    clock = ManualClock(MORNING)
    budget = budget_of(conn, 1.0, clock)
    budget.record(SMALL, Usage(input_tokens=1_000_000, output_tokens=0))
    budget.record(SMALL, Usage(input_tokens=1_000_000, output_tokens=0))
    assert budget.spent_today() == pytest.approx(0.20)
    assert budget.calls_today() == 2
    assert budget.remaining() == pytest.approx(0.80)

    reopened = budget_of(conn, 1.0, clock)
    assert reopened.spent_today() == pytest.approx(0.20)
    assert reopened.calls_today() == 2


def test_a_budget_without_prices_says_what_was_spent_but_records_nothing(conn):
    budget_of(conn, 1.0).record(SMALL, Usage(input_tokens=1_000_000, output_tokens=0))
    reading = Budget(conn, ManualClock(MORNING), 1.0)
    assert reading.spent_today() == pytest.approx(0.10)
    assert not reading.knows(SMALL)
    with pytest.raises(ValueError, match="without prices"):
        reading.record(SMALL, Usage(1, 1))


def test_a_new_day_starts_fresh(conn):
    clock = ManualClock(MORNING)
    budget = budget_of(conn, 1.0, clock)
    budget.record(SMALL, Usage(input_tokens=1_000_000, output_tokens=0))
    clock.advance(timedelta(days=1))
    assert budget.spent_today() == 0.0
    budget.record(SMALL, Usage(input_tokens=0, output_tokens=1_000_000))
    assert budget.spent_today() == pytest.approx(0.50)
    assert budget.calls_today() == 1


def test_the_allowance_runs_out(conn):
    budget = budget_of(conn, 0.15)
    assert not budget.exhausted()
    budget.record(SMALL, Usage(input_tokens=1_000_000, output_tokens=0))
    assert not budget.exhausted()
    budget.record(SMALL, Usage(input_tokens=1_000_000, output_tokens=0))
    assert budget.exhausted()
    assert budget.remaining() == 0.0


def test_a_zero_allowance_is_spent_from_the_start(conn):
    assert budget_of(conn, 0).exhausted()


def test_the_writing_model_may_only_use_the_first_three_quarters_of_it(conn):
    assert WRITING_SHARE == 0.75
    budget = budget_of(conn, 1.0)
    assert budget.allows(BIG)
    assert budget.allows(SMALL)

    budget.record(SMALL, Usage(input_tokens=7_000_000, output_tokens=0))  # $0.70
    assert budget.allows(BIG)
    budget.record(SMALL, Usage(input_tokens=1_000_000, output_tokens=0))  # $0.80
    assert not budget.allows(BIG)
    assert budget.allows(SMALL)

    budget.record(SMALL, Usage(input_tokens=2_000_000, output_tokens=0))  # $1.00
    assert not budget.allows(SMALL)
    assert budget.exhausted()


def test_the_share_goes_to_whichever_model_writes(conn):
    writing_small = Prices(PRICES.rates, writing_model=SMALL)
    budget = budget_of(conn, 1.0, prices=writing_small)
    budget.record(BIG, Usage(input_tokens=200_000, output_tokens=0))  # $0.80
    assert not budget.allows(SMALL)
    assert budget.allows(BIG)


def test_nothing_is_allowed_on_a_zero_allowance(conn):
    budget = budget_of(conn, 0)
    assert not budget.allows(BIG)
    assert not budget.allows(SMALL)


def test_recording_a_cost_after_someone_else_wrote_meanwhile_still_saves(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    other = storage.connect(path)
    try:
        budget = budget_of(conn, 3.0)
        conn.execute("SELECT name FROM state").fetchall()  # a read, left open
        with other:  # meanwhile, as the note page might
            storage.save_state(other, "elsewhere", {"wrote": True}, MORNING)
        budget.record(SMALL, Usage(input_tokens=1200, output_tokens=300))
        assert Budget(other, ManualClock(MORNING), 3.0).calls_today() == 1
    finally:
        conn.close()
        other.close()


# --- Translating the pages --------------------------------------------------------


def test_translating_keeps_a_total_of_its_own_within_the_day_s(conn):
    budget = budget_of(conn, 1.00)
    spent = budget.record(
        SMALL, Usage(input_tokens=0, output_tokens=100_000), translating=True
    )
    budget.record(SMALL, Usage(input_tokens=0, output_tokens=100_000))
    assert budget.translating_today() == pytest.approx(spent)
    assert budget.spent_today() == pytest.approx(2 * spent)
    # It is kept with the day's spending, so it survives a restart.
    again = budget_of(conn, 1.00)
    assert again.translating_today() == pytest.approx(spent)


def test_translating_may_use_only_its_share_of_the_allowance(conn):
    budget = budget_of(conn, 1.00)
    assert budget.translating_ceiling() == pytest.approx(0.10)
    assert budget.allows_translating(SMALL)
    # $0.10 of translating: its share is used, though the allowance is not.
    budget.record(SMALL, Usage(input_tokens=0, output_tokens=200_000), translating=True)
    assert not budget.allows_translating(SMALL)
    assert budget.allows(SMALL)


def test_translating_stops_with_the_allowance_too(conn):
    budget = budget_of(conn, 1.00)
    budget.record(SMALL, Usage(input_tokens=0, output_tokens=2_000_000))
    assert budget.translating_today() == 0.0
    assert not budget.allows_translating(SMALL)


def test_translating_starts_again_each_day(conn):
    clock = ManualClock(MORNING)
    budget = budget_of(conn, 1.00, clock)
    budget.record(SMALL, Usage(input_tokens=0, output_tokens=200_000), translating=True)
    clock.advance(timedelta(days=1))
    assert budget.translating_today() == 0.0
    assert budget.allows_translating(SMALL)
