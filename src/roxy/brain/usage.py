"""Usage telemetry and daily token budget guardrails for ROXY."""

from dataclasses import dataclass, field
from datetime import date

from roxy.brain.llm_client import TokenUsage

# Conservative baseline per-turn cost saved when Tier 0 or Cache avoids a cloud call
ESTIMATED_SAVED_TOKENS_PER_LOCAL_HIT = 620


@dataclass
class UsageStats:
    """Daily inference statistics across local, cached, fast, and reasoning tiers."""

    day: date = field(default_factory=date.today)
    local_hits: int = 0
    cache_hits: int = 0
    fast_calls: int = 0
    reasoning_calls: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_tokens: int = 0
    estimated_tokens_saved: int = 0


class UsageTracker:
    """Tracks token consumption and enforces optional daily cloud token budgets."""

    def __init__(self, daily_token_budget: int = 100_000) -> None:
        self.daily_token_budget = max(0, daily_token_budget)
        self._stats = UsageStats()

    def _rollover_if_new_day(self) -> None:
        today = date.today()
        if self._stats.day != today:
            self._stats = UsageStats(day=today)

    @property
    def stats(self) -> UsageStats:
        self._rollover_if_new_day()
        return self._stats

    def is_budget_exhausted(self) -> bool:
        self._rollover_if_new_day()
        if self.daily_token_budget == 0:
            return False
        return self._stats.total_tokens >= self.daily_token_budget

    def record_local_hit(self) -> None:
        self._rollover_if_new_day()
        self._stats.local_hits += 1
        self._stats.estimated_tokens_saved += ESTIMATED_SAVED_TOKENS_PER_LOCAL_HIT

    def record_cache_hit(self) -> None:
        self._rollover_if_new_day()
        self._stats.cache_hits += 1
        self._stats.estimated_tokens_saved += ESTIMATED_SAVED_TOKENS_PER_LOCAL_HIT

    def record_cloud_usage(self, tier_value: str, usage: TokenUsage) -> None:
        self._rollover_if_new_day()
        if tier_value == "reasoning":
            self._stats.reasoning_calls += 1
        else:
            self._stats.fast_calls += 1
        self._stats.total_input_tokens += usage.input_tokens
        self._stats.total_output_tokens += usage.output_tokens
        self._stats.total_tokens += usage.total_tokens

    def summary_dict(self) -> dict[str, int | str]:
        s = self.stats
        total_turns = s.local_hits + s.cache_hits + s.fast_calls + s.reasoning_calls
        zero_cost_turns = s.local_hits + s.cache_hits
        offload_pct = round((zero_cost_turns / total_turns) * 100) if total_turns else 0
        return {
            "day": s.day.isoformat(),
            "total_turns": total_turns,
            "local_hits": s.local_hits,
            "cache_hits": s.cache_hits,
            "fast_calls": s.fast_calls,
            "reasoning_calls": s.reasoning_calls,
            "zero_cost_pct": offload_pct,
            "total_tokens": s.total_tokens,
            "estimated_tokens_saved": s.estimated_tokens_saved,
            "daily_token_budget": self.daily_token_budget,
        }
