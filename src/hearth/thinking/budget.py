"""The daily spending allowance, tracked from API usage.

Each call's cost is worked out from the tokens it used, at the model's published rates,
and any web searches it made, and added to today's total (by local date). The total is saved with the resident's
state, so it survives a restart. Once it reaches the allowance, the mind stops calling
the API until the next day. The big model may only use the first part of the day's
allowance, so the rest is always there for routine moves. Translating the pages (see
translator) keeps a total of its own too, and may use only a small share of the
allowance, so it never crowds out the resident's own thinking.
"""

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

from hearth.storage import load_state_value, save_state
from hearth.town.clock import Clock, to_local

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Rates:
    """US dollars per million tokens."""

    input: float
    output: float
    cache_read: float
    cache_write: float


# Rates for prompts of up to 100K tokens, which every prompt here is far below. Cache
# writes are priced for the one-hour cache lifetime the mind asks for.
RATES: dict[str, Rates] = {
    "claude-haiku-5-5": Rates(
        input=0.10, output=0.50, cache_read=0.01, cache_write=0.20
    ),
    "claude-opus-5-5": Rates(
        input=4.00, output=20.00, cache_read=0.20, cache_write=8.00
    ),
    # Anthropic's default fallbacks when the big model refuses (see calls).
    "claude-opus-5": Rates(
        input=5.00, output=25.00, cache_read=0.50, cache_write=10.00
    ),
    "claude-opus-4-8": Rates(
        input=5.00, output=25.00, cache_read=0.50, cache_write=10.00
    ),
}

# What each web search costs on top of the tokens, in US dollars ($10 per 1,000).
SEARCH_PRICE = 0.01

# How much of the day's allowance each model may use before it is no longer allowed.
# A model not listed may use all of it.
SHARE_OF_ALLOWANCE: dict[str, float] = {
    "claude-opus-5-5": 0.75,
}
# How much of the day's allowance translating the pages may use.
TRANSLATING_SHARE = 0.10


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0

    @classmethod
    def from_api(cls, usage: Any) -> Usage:
        """The token counts, and web searches, from an API response's `usage`."""
        server_tools = getattr(usage, "server_tool_use", None)
        return cls(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", None) or 0,
            cache_write_tokens=getattr(usage, "cache_creation_input_tokens", None) or 0,
            web_searches=getattr(server_tools, "web_search_requests", None) or 0,
        )


def cost(model: str, usage: Usage) -> float:
    """What one call cost, in US dollars."""
    try:
        rates = RATES[model]
    except KeyError:
        raise ValueError(f"No rates are known for model {model!r}.") from None
    tokens = (
        usage.input_tokens * rates.input
        + usage.output_tokens * rates.output
        + usage.cache_read_tokens * rates.cache_read
        + usage.cache_write_tokens * rates.cache_write
    ) / 1_000_000
    return tokens + usage.web_searches * SEARCH_PRICE


class Budget:
    def __init__(
        self, conn: sqlite3.Connection, clock: Clock, allowance_usd: float
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.allowance_usd = allowance_usd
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
        share = SHARE_OF_ALLOWANCE.get(model, 1.0)
        return self.spent_today() < self.allowance_usd * share

    def record(self, model: str, usage: Usage, translating: bool = False) -> float:
        """Add one call's cost to today's total, and to translating's too if it
        was `translating`, save it, and return the cost."""
        spent = cost(model, usage)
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
