"""The daily spending allowance: each call's cost, from its tokens at the rates in
models/models.toml and its web searches, adds to today's total (by local date), kept
with the saved state. At the allowance the mind stops calling until the next day; the
writing model and translating the pages may use only a share of it.
"""

import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, replace

from hearth.state import BUDGET, Spending
from hearth.town.clock import Clock, to_local

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Rates:
    """US dollars per million tokens."""

    input: float
    output: float
    cache_read: float = 0.0
    cache_write: float = 0.0


# How much of the day's allowance the writing model may use before it is no longer
# allowed. The other models may use all of it.
WRITING_SHARE = 0.75
# How much of the day's allowance translating the pages may use.
TRANSLATING_SHARE = 0.10


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0


@dataclass(frozen=True, slots=True)
class Prices:
    """What every model costs by name (`rates`), what a web search costs, and which
    model writes, which may use only WRITING_SHARE of the allowance. With `free` (a
    provider run on one's own machine), every model costs nothing, listed or not."""

    rates: Mapping[str, Rates]
    search: float = 0.0
    writing_model: str | None = None
    free: bool = False

    def knows(self, model: str) -> bool:
        return self.free or model in self.rates

    def cost(self, model: str, usage: Usage) -> float:
        """What one call cost, in US dollars."""
        if self.free:
            return 0.0
        try:
            rates = self.rates[model]
        except KeyError:
            raise ValueError(f"No rates are known for model {model!r}.") from None
        tokens = (
            usage.input_tokens * rates.input
            + usage.output_tokens * rates.output
            + usage.cache_read_tokens * rates.cache_read
            + usage.cache_write_tokens * rates.cache_write
        ) / 1_000_000
        return tokens + usage.web_searches * self.search


class Budget:
    """`prices` are needed to record calls, and to tell the writing model's share;
    a budget without them can still say what has been spent."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        clock: Clock,
        allowance_usd: float,
        prices: Prices | None = None,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.allowance_usd = allowance_usd
        self.prices = prices
        self._spending = BUDGET.load(conn)

    def spent_today(self) -> float:
        return self._today().usd

    def translating_today(self) -> float:
        """What translating the pages has cost today: part of spent_today."""
        return self._today().translating_usd

    def translating_ceiling(self) -> float:
        """The most translating the pages may cost in a day."""
        return self.allowance_usd * TRANSLATING_SHARE

    def allows_translating(self, model: str) -> bool:
        """Whether a call to translate the pages is still within both its own share
        of today's allowance and the allowance itself."""
        under_share = self.translating_today() < self.translating_ceiling()
        return under_share and self.allows(model)

    def calls_today(self) -> int:
        return self._today().calls

    def remaining(self) -> float:
        return max(0.0, self.allowance_usd - self.spent_today())

    def exhausted(self) -> bool:
        return self.spent_today() >= self.allowance_usd

    def allows(self, model: str) -> bool:
        """Whether a call to this model is still within today's allowance."""
        writing = self.prices is not None and model == self.prices.writing_model
        share = WRITING_SHARE if writing else 1.0
        return self.spent_today() < self.allowance_usd * share

    def knows(self, model: str) -> bool:
        """Whether this model's price is known."""
        return self.prices is not None and self.prices.knows(model)

    def record(self, model: str, usage: Usage, translating: bool = False) -> float:
        """Add one call's cost to today's total, and to translating's too if it
        was `translating`, save it, and return the cost."""
        if self.prices is None:
            raise ValueError("A budget without prices cannot record a call.")
        spent = self.prices.cost(model, usage)
        today = self._today()
        self._spending = replace(
            today,
            usd=today.usd + spent,
            calls=today.calls + 1,
            translating_usd=today.translating_usd + (spent if translating else 0.0),
        )
        BUDGET.save(self.conn, self._spending, self.clock.now())
        log.info(
            "API call to %s: %d tokens in (%d from cache, %d written to cache), "
            "%d out, %d web searches, $%.5f. Today: $%.4f of $%.2f over %d calls.",
            model,
            usage.input_tokens + usage.cache_read_tokens + usage.cache_write_tokens,
            usage.cache_read_tokens,
            usage.cache_write_tokens,
            usage.output_tokens,
            usage.web_searches,
            spent,
            self._spending.usd,
            self.allowance_usd,
            self._spending.calls,
        )
        return spent

    def _today(self) -> Spending:
        """What has been spent today (by local date): nothing yet if the spending
        last saved was on an earlier day."""
        today = to_local(self.clock.now()).date()
        spending = self._spending
        if spending is None or spending.day != today:
            return Spending(today)
        return spending
