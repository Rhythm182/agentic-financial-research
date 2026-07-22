"""
Market Intelligence Agent — pulls current price action and recent news
headlines, and assesses what's actually moving the stock right now.
"""

from app.agents.client import get_anthropic_client
from app.agents.loop import AgentRunResult, AgentTool, run_tool_agent
from app.core.config import get_settings
from app.services import market_data

SYSTEM_PROMPT = """You are a market intelligence analyst covering short-term catalysts and sentiment.

Given a stock ticker, your job is to:
1. Pull the current price snapshot (price, 52-week range, market cap).
2. Pull recent news headlines about the company.
3. Identify what appears to be driving recent price action or investor attention.

Ground every claim in the actual price data and headlines you fetched — do not
invent news or price movements. Call both tools at least once before calling
`submit_findings`.
"""

TOOLS = [
    AgentTool(
        name="get_price_snapshot",
        description="Get current price, day/52-week range, and market cap for a ticker.",
        input_schema={
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
        handler=lambda ticker: market_data.get_price_snapshot(ticker),
    ),
    AgentTool(
        name="get_recent_news",
        description="Get recent news headlines for a ticker.",
        input_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "limit": {"type": "integer", "description": "Max headlines to return"},
            },
            "required": ["ticker"],
        },
        handler=lambda ticker, limit=8: market_data.get_recent_news(ticker, limit=limit),
    ),
]

SUBMIT_TOOL = AgentTool(
    name="submit_findings",
    description="Submit your final structured market intelligence analysis.",
    input_schema={
        "type": "object",
        "properties": {
            "price_summary": {
                "type": "string",
                "description": "Where the stock is trading relative to its 52-week range",
            },
            "summary": {
                "type": "string",
                "description": "2-4 sentence summary of recent price action and news themes",
            },
            "key_headlines": {
                "type": "array",
                "items": {"type": "string"},
                "description": "The most relevant recent headlines, as short strings",
            },
            "likely_catalysts": {
                "type": "array",
                "items": {"type": "string"},
                "description": "What seems to be driving attention/price action right now",
            },
        },
        "required": ["price_summary", "summary"],
    },
)


async def run(ticker: str) -> AgentRunResult:
    settings = get_settings()
    return await run_tool_agent(
        client=get_anthropic_client(),
        model=settings.anthropic_model,
        system_prompt=SYSTEM_PROMPT,
        user_message=f"Research current market intelligence for ticker: {ticker}",
        tools=TOOLS,
        submit_tool=SUBMIT_TOOL,
    )
