"""Token and cost tracking for the LLM calls of a run. The cost is a TENTATIVE estimate.

Tokens come from the provider's own usage numbers. The price is not built in: prices change,
differ per model and cannot be read from the API, so a wrong table would give wrong figures.
Put the price you pay in .env, in US dollars per million tokens:

    PARITY_LLM_PRICE_IN=...     (input tokens)
    PARITY_LLM_PRICE_OUT=...    (output tokens)

A model on this machine (provider ollama) costs nothing. With no price set, the logs show tokens
only and say how to set it. Subscriptions, cached input discounts and thinking tokens billed
differently are not modelled: treat the figure as an estimate for comparing runs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .errors import ConfigError

PRICE_IN = "PARITY_LLM_PRICE_IN"
PRICE_OUT = "PARITY_LLM_PRICE_OUT"
NO_PRICE_HINT = f"no price set: put {PRICE_IN} and {PRICE_OUT} (US dollars per million tokens) in .env to see a cost"


@dataclass(frozen=True)
class Price:
    input_per_million: float
    output_per_million: float
    basis: str


def _number(env: Mapping[str, str], name: str) -> float | None:
    text = env.get(name, "").strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        raise ConfigError(f"{name} must be a number (US dollars per million tokens), got '{text}'") from None
    if value < 0 or value != value or value == float("inf"):
        raise ConfigError(f"{name} must be zero or more, got '{text}'")
    return value


def resolve_price(kind: str, env: Mapping[str, str]) -> Price | None:
    """The price in use, or None when none is known. `kind` is LlmSettings.kind (claude, ollama, ...)."""
    price_in, price_out = _number(env, PRICE_IN), _number(env, PRICE_OUT)
    if (price_in is None) != (price_out is None):
        raise ConfigError(f"set both {PRICE_IN} and {PRICE_OUT}, or neither")
    if price_in is not None and price_out is not None:
        return Price(price_in, price_out, f"{PRICE_IN}/{PRICE_OUT} from .env")
    if kind == "ollama":
        return Price(0.0, 0.0, "model on this machine: no charge")
    return None


def tokens(usage: Mapping[str, Any]) -> tuple[int, int, int]:
    """(calls, input tokens, output tokens) from a usage dict."""
    return int(usage.get("calls", 0)), int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))


def cost_usd(usage: Mapping[str, Any], price: Price | None) -> float:
    if price is None:
        return 0.0
    _, tokens_in, tokens_out = tokens(usage)
    return (tokens_in * price.input_per_million + tokens_out * price.output_per_million) / 1_000_000


def describe(usage: Mapping[str, Any], price: Price | None) -> str:
    """One line for the log: calls, tokens, and the tentative cost or how to get one."""
    calls, tokens_in, tokens_out = tokens(usage)
    text = f"{calls} calls, {tokens_in:,} tokens in, {tokens_out:,} out"
    if price is None:
        return f"{text}; {NO_PRICE_HINT}"
    return f"{text}; estimated cost ${cost_usd(usage, price):.4f} (tentative: {price.basis})"


def add_usage(total: dict[str, float], usage: Mapping[str, Any], cost: float) -> None:
    """Add one run's usage into a running total (calls, tokens, cost)."""
    calls, tokens_in, tokens_out = tokens(usage)
    total["calls"] = total.get("calls", 0) + calls
    total["input_tokens"] = total.get("input_tokens", 0) + tokens_in
    total["output_tokens"] = total.get("output_tokens", 0) + tokens_out
    total["cost_usd"] = round(total.get("cost_usd", 0.0) + cost, 6)
