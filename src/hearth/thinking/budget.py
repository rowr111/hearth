"""The daily spending allowance, tracked from API usage.

Each call's cost is worked out from the tokens it used, at the model's published
rates, and any web searches it made, and added to today's total (by local date). The
rates are listed in models/models.toml, not here (see models). The total is saved
with the resident's state, so it survives a restart. Once it reaches the allowance,
the mind stops calling the API until the next day. The big model may only use the
first part of the day's allowance, so the rest is always there for routine moves.
Translating the pages (see translator) keeps a total of its own too, and may use only
a small share of the allowance, so it never crowds out the resident's own thinking.
"""

import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from hearth.storage import load_state_value, save_state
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
    """What every model costs, by its name (`rates`), what one web search costs, and
    which model is the writing one, which may use only WRITING_SHARE of the
    allowance (see models). With a `free` provider (one run on one's own machine),
    every model costs nothing, listed or not."""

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
        saved = load_state_value(conn, "budget") or {}
        day = saved.get("day")
        self._day = date.fromisoformat(day) if day else None
        self._spent = float(saved.get("spent_usd", 0.0))
        self._calls = int(saved.get("calls", 0))
        self._translating = float(saved.get("translating_usd", 0.0))

    def spent_today(self) -> float:
        return self._spent if self._day == self._today() else 0.0

    def translating_today(self) -> float:
        """What translating the pages has cost today: part of spent_today."""
        return self._translating if self._day == self._today() else 0.0

    def translating_ceiling(self) -> float:
        """The most translating the pages may cost in a day."""
        return self.allowance_usd * TRANSLATING_SHARE

    def allows_translating(self, model: str) -> bool:
        """Whether a call to translate the pages is still within both its own share
        of today's allowance and the allowance itself."""
        under_share = self.translating_today() < self.translating_ceiling()
        return under_share and self.allows(model)

    def calls_today(self) -> int:
        return self._calls if self._day == self._today() else 0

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
        if self._day != today:
            self._day, self._spent, self._calls = today, 0.0, 0
            self._translating = 0.0
        self._spent += spent
        self._calls += 1
        if translating:
            self._translating += spent
        self._save()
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
            self._spent,
            self.allowance_usd,
            self._calls,
        )
        return spent

    def _today(self) -> date:
        return to_local(self.clock.now()).date()

    def _save(self) -> None:
        value = {
            "day": self._day.isoformat() if self._day else None,
            "spent_usd": self._spent,
            "calls": self._calls,
            "translating_usd": self._translating,
        }
        # A call's cost, when the call went through, is the first thing saved after
        # waiting on the model, and the read left open from before the call may now
        # be stale: someone else (the note page) may have written meanwhile, and
        # SQLite refuses to turn a stale read into a write ("database is locked").
        # Ending that read first lets this write start fresh and wait its turn like
        # any other. (When the call did not go through, the loop ends the read.)
        self.conn.commit()
        with self.conn:
            save_state(self.conn, "budget", value, self.clock.now())
