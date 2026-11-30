"""Token prices and cost arithmetic.

Prices are USD per million tokens, from
https://platform.claude.com/docs/en/about-claude/pricing (checked 2026-11-30).
Check them again before quoting a cost to anyone: they change.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

PRICES_CHECKED = "2026-11-30"
PRICES_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"

BATCH_MULTIPLIER = 0.5  # Message Batches: half price on every token type
US_GEO_MULTIPLIER = 1.1  # inference_geo="us"


@dataclass(frozen=True)
class Price:
    input: float
    cache_write_5m: float
    cache_read: float
    output: float


# Claude Haiku 5.5 costs more for prompts over 100,000 tokens. A screening request is
# a few thousand tokens at most, so only the standard tier is listed.
PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(input=0.10, cache_write_5m=0.125, cache_read=0.01, output=0.50),
    "claude-sonnet-5-5": Price(input=2.00, cache_write_5m=2.50, cache_read=0.10, output=10.00),
    "claude-opus-5-5": Price(input=4.00, cache_write_5m=5.00, cache_read=0.20, output=20.00),
}


@dataclass
class Usage:
    input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    output_tokens: int = 0

    @classmethod
    def from_dict(cls, d: dict | None) -> Usage:
        d = d or {}
        return cls(**{f.name: int(d.get(f.name) or 0) for f in fields(cls)})

    def __add__(self, other: Usage) -> Usage:
        return Usage(*(getattr(self, f.name) + getattr(other, f.name) for f in fields(self)))

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens


def price_for(model: str) -> Price:
    try:
        return PRICES[model]
    except KeyError:
        known = ", ".join(PRICES)
        raise ValueError(f"no price on file for {model!r} (known: {known})") from None


def cost_usd(model: str, usage: Usage, *, batch: bool, inference_geo: str | None = None) -> float:
    p = price_for(model)
    dollars = (
        usage.input_tokens * p.input
        + usage.cache_creation_input_tokens * p.cache_write_5m
        + usage.cache_read_input_tokens * p.cache_read
        + usage.output_tokens * p.output
    ) / 1_000_000
    if batch:
        dollars *= BATCH_MULTIPLIER
    if inference_geo == "us":
        dollars *= US_GEO_MULTIPLIER
    return dollars
