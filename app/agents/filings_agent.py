"""
Filings Agent — decides for itself which SEC filings/facts to pull for a
ticker, then summarizes what they reveal. This is the agent worth reading
first: it's the simplest complete example of the tool-use loop in action.
"""

from app.agents.client import get_anthropic_client
from app.agents.loop import AgentRunResult, AgentTool, run_tool_agent
from app.core.config import get_settings
from app.services import sec_edgar

SYSTEM_PROMPT = """You are a financial research analyst specializing in SEC filings analysis.

Given a stock ticker, your job is to:
1. Look up the company's SEC CIK number.
2. Review its most recent 10-K/10-Q/8-K filings.
3. Pull key financial facts (revenue, net income, assets, liabilities) from its XBRL data.
4. Summarize what the filing history and financial trend actually show.

Be specific and cite real numbers/dates from the tools. Do not speculate about
anything you have not fetched. Call `get_recent_filings` AND `get_company_facts`
at least once before calling `submit_findings` — a summary based on only one
of them is incomplete.
"""

TOOLS = [
    AgentTool(
        name="lookup_cik",
        description="Resolve a stock ticker to its SEC CIK number and official company name.",
        input_schema={
            "type": "object",
            "properties": {"ticker": {"type": "string", "description": "Stock ticker, e.g. AAPL"}},
            "required": ["ticker"],
        },
        handler=lambda ticker: sec_edgar.lookup_cik(ticker),
    ),
    AgentTool(
        name="get_recent_filings",
        description="List a company's most recent SEC filings (10-K/10-Q/8-K) by CIK.",
        input_schema={
            "type": "object",
            "properties": {
                "cik": {"type": "string", "description": "10-digit zero-padded SEC CIK"},
                "forms": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Form types to include, e.g. [\"10-K\",\"10-Q\",\"8-K\"]",
                },
                "limit": {"type": "integer", "description": "Max filings to return"},
            },
            "required": ["cik"],
        },
        handler=lambda cik, forms=None, limit=5: sec_edgar.get_recent_filings(
            cik, forms=forms, limit=limit
        ),
    ),
    AgentTool(
        name="get_company_facts",
        description=(
            "Fetch key structured financial facts (Revenues, NetIncomeLoss, Assets, "
            "Liabilities, OperatingIncomeLoss) for the last several fiscal years by CIK."
        ),
        input_schema={
            "type": "object",
            "properties": {"cik": {"type": "string", "description": "10-digit zero-padded SEC CIK"}},
            "required": ["cik"],
        },
        handler=lambda cik: sec_edgar.get_company_facts(cik),
    ),
]

SUBMIT_TOOL = AgentTool(
    name="submit_findings",
    description="Submit your final structured filings analysis.",
    input_schema={
        "type": "object",
        "properties": {
            "company_name": {"type": "string"},
            "summary": {
                "type": "string",
                "description": "2-4 sentence summary of what the filings show",
            },
            "recent_filings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "form": {"type": "string"},
                        "filing_date": {"type": "string"},
                        "note": {"type": "string"},
                    },
                },
                "description": "The most notable recent filings and a one-line note on each",
            },
            "financial_trend": {
                "type": "string",
                "description": "What the multi-year revenue/income/assets trend shows",
            },
            "notable_risks_or_flags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Any red flags or notable risk language spotted",
            },
        },
        "required": ["company_name", "summary", "financial_trend"],
    },
)


async def run(ticker: str) -> AgentRunResult:
    settings = get_settings()
    return await run_tool_agent(
        client=get_anthropic_client(),
        model=settings.anthropic_model,
        system_prompt=SYSTEM_PROMPT,
        user_message=f"Research the SEC filing history and financial facts for ticker: {ticker}",
        tools=TOOLS,
        submit_tool=SUBMIT_TOOL,
    )
