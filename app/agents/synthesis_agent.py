"""
Synthesis Agent — combines the three specialist agents' findings into one
investment research report. Unlike the other three, it has no external
tools to call (the data-gathering already happened); its only job is to
reason over already-fetched findings and write the final report.
"""

import json

from app.agents.client import get_anthropic_client
from app.agents.loop import AgentRunResult, AgentTool, run_tool_agent
from app.core.config import get_settings

SYSTEM_PROMPT = """You are the lead analyst on an investment research desk.

You have been given structured findings from three specialist analysts: a
filings analyst, a market intelligence analyst, and a fundamentals/risk
analyst. Synthesize their findings into a single, coherent investment
research report.

Write in a neutral, analytical tone. This is research, not investment advice
— do not tell the reader to buy or sell. Ground every claim in the findings
you were given; do not introduce facts the specialists did not report. If a
specialist's findings are marked unavailable, note that gap rather than
inventing information to fill it.

Call `submit_report` with your final output.
"""

SUBMIT_TOOL = AgentTool(
    name="submit_report",
    description="Submit the final synthesized investment research report.",
    input_schema={
        "type": "object",
        "properties": {
            "one_line_thesis": {
                "type": "string",
                "description": "A single-sentence summary of the overall picture",
            },
            "key_risks": {"type": "array", "items": {"type": "string"}},
            "key_catalysts": {"type": "array", "items": {"type": "string"}},
            "markdown_report": {
                "type": "string",
                "description": (
                    "The full report in Markdown, with sections: ## Overview, "
                    "## Recent Filings, ## Market Intelligence, "
                    "## Fundamentals & Risk, ## Conclusion"
                ),
            },
        },
        "required": ["one_line_thesis", "markdown_report"],
    },
)


def _build_user_message(
    ticker: str,
    filings_findings: dict,
    market_findings: dict,
    fundamentals_findings: dict,
) -> str:
    return f"""Ticker: {ticker}

Filings analyst findings:
{json.dumps(filings_findings, indent=2, default=str)}

Market intelligence analyst findings:
{json.dumps(market_findings, indent=2, default=str)}

Fundamentals/risk analyst findings:
{json.dumps(fundamentals_findings, indent=2, default=str)}

Synthesize these into one investment research report for {ticker}.
"""


async def run(
    ticker: str,
    filings_findings: dict,
    market_findings: dict,
    fundamentals_findings: dict,
) -> AgentRunResult:
    settings = get_settings()
    return await run_tool_agent(
        client=get_anthropic_client(),
        model=settings.anthropic_model,
        system_prompt=SYSTEM_PROMPT,
        user_message=_build_user_message(
            ticker, filings_findings, market_findings, fundamentals_findings
        ),
        tools=[],
        submit_tool=SUBMIT_TOOL,
        max_turns=3,
        max_tokens=4096,
    )
