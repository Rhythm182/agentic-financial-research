"""
Approximate per-token pricing so we can log a `cost_usd` estimate on every
AgentRun. These are illustrative list prices (USD per million tokens) and
will drift as Anthropic updates pricing — good enough for a demo dashboard,
not a billing system.
"""

MODEL_PRICING_PER_MILLION_TOKENS: dict[str, dict[str, float]] = {
    "claude-sonnet-4-5-20250929": {"input": 3.00, "output": 15.00},
    "claude-haiku-4-5-20251001": {"input": 1.00, "output": 5.00},
}

_DEFAULT_PRICING = {"input": 3.00, "output": 15.00}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    pricing = MODEL_PRICING_PER_MILLION_TOKENS.get(model, _DEFAULT_PRICING)
    cost = (input_tokens / 1_000_000) * pricing["input"]
    cost += (output_tokens / 1_000_000) * pricing["output"]
    return round(cost, 6)
