"""费用统计：根据 usage 与单价计算成本（单价可配置，默认 DeepSeek 参考价）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class UsageTotals:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit_tokens: int = 0
    cost: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def to_dict(self) -> dict:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cache_hit_tokens": self.cache_hit_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": round(self.cost, 6),
        }


def compute_cost(usage: dict, price_input: float, price_output: float, price_cache_hit: float) -> float:
    """按 usage 计算单次调用成本（美元）。支持 prompt_cache_hit_tokens。"""
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    cache_hit = int(usage.get("prompt_cache_hit_tokens") or 0)
    cache_miss = max(0, prompt - cache_hit)
    return (
        cache_hit * price_cache_hit
        + cache_miss * price_input
        + completion * price_output
    ) / 1_000_000


class CostTracker:
    def __init__(self, price_input: float = 0.27, price_output: float = 1.10, price_cache_hit: float = 0.07):
        self.price_input = price_input
        self.price_output = price_output
        self.price_cache_hit = price_cache_hit
        self.totals = UsageTotals()

    def add(self, usage: dict | None) -> None:
        if not usage:
            return
        self.totals.calls += 1
        self.totals.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.totals.completion_tokens += int(usage.get("completion_tokens") or 0)
        self.totals.cache_hit_tokens += int(usage.get("prompt_cache_hit_tokens") or 0)
        self.totals.cost += compute_cost(usage, self.price_input, self.price_output, self.price_cache_hit)

    def summary(self) -> dict:
        return self.totals.to_dict()

