"""
Fundamentals/Risk Agent — pulls valuation ratios and balance-sheet health
metrics, and flags anything that looks like a financial risk.
"""

from app.agents.client import get_anthropic_client
from app.agents.loop import AgentRunResult, AgentTool, run_tool_agent
from app.core.config import get_settings
from app.services import market_data

SYSTEM_PROMPT = """You are a fundamentals and risk analyst.

Given a stock ticker, your job is to:
1. Pull key valuation ratios and balance-sheet metrics (P/E, debt/equity,
   margins, cash flow, growth rates).
2. Assess whether the company looks fundamentally healthy or risky based on
   those numbers.
3. Flag specific red flags where the data supports it (e.g. high debt/equity,
   negative free cash flow, shrinking margins) — do not invent risks the
   data doesn't support, and say so explicitly if nothing stands out.

Call `get_key_financials` at least once before calling `submit_findings`.
"""

TOOLS = [
    AgentTool(
        name="get_key_financials",
        description=(
            "Get valuation ratios (P/E, P/B, debt/equity, margins, ROE/ROA, "
            "free cash flow, growth rates) for a ticker."
        ),
        input_schema={
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
        handler=lambda ticker: market_data.get_key_financials(ticker),
    ),
]

SUBMIT_TOOL = AgentTool(
    name="submit_findings",
    description="Submit your final structured fundamentals/risk analysis.",
    input_schema={
        "type": "object",
        "properties": {
            "summary": {
                "type": "string",
                "description": "2-4 sentence summary of overall fundamental health",
            },
            "valuation_note": {
                "type": "string",
                "description": "What the valuation ratios suggest (cheap/expensive/in-line, and vs what)",
            },
            "risk_flags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Specific, data-backed risk flags. Empty list if none stand out.",
            },
            "overall_risk_level": {
                "type": "string",
                "enum": ["low", "moderate", "elevated", "high"],
            },
        },
        "required": ["summary", "valuation_note", "overall_risk_level"],
    },
)


async def run(ticker: str) -> AgentRunResult:
    settings = get_settings()
    return await run_tool_agent(
        client=get_anthropic_client(),
        model=settings.anthropic_model,
        system_prompt=SYSTEM_PROMPT,
        user_message=f"Research fundamentals and risk factors for ticker: {ticker}",
        tools=TOOLS,
        submit_tool=SUBMIT_TOOL,
    )
