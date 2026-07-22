"""
Thin async wrapper around SEC EDGAR's free, no-key-required JSON APIs.

These are the actual tools the Filings Agent calls. SEC requires a
descriptive User-Agent with contact info on *every* request or it will
start rate-limiting/blocking — that's why every request goes through
`_headers()`. See https://www.sec.gov/os/webmaster-faq#developers.
"""

import httpx

from app.core.config import get_settings

_SEC_BASE = "https://data.sec.gov"
_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

# Module-level cache: the ticker->CIK map is ~800KB and changes rarely, so
# we fetch it once per process instead of once per request.
_ticker_cache: dict[str, dict] | None = None

# XBRL "concept" names vary company to company (Apple stopped reporting
# plain `Revenues` years ago in favor of a longer ASC-606 tag). We try each
# alias in order and use whichever one the company actually reports.
_CONCEPT_ALIASES: dict[str, list[str]] = {
    "Revenues": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ],
    "NetIncomeLoss": ["NetIncomeLoss"],
    "Assets": ["Assets"],
    "Liabilities": ["Liabilities"],
    "OperatingIncomeLoss": ["OperatingIncomeLoss"],
}


def _headers() -> dict[str, str]:
    settings = get_settings()
    return {
        "User-Agent": settings.sec_edgar_user_agent,
        "Accept-Encoding": "gzip, deflate",
    }


async def _load_ticker_map() -> dict[str, dict]:
    global _ticker_cache
    if _ticker_cache is None:
        async with httpx.AsyncClient(headers=_headers(), timeout=15) as client:
            resp = await client.get(_TICKERS_URL)
            resp.raise_for_status()
            raw = resp.json()
        # raw looks like {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}, ...}
        _ticker_cache = {row["ticker"].upper(): row for row in raw.values()}
    return _ticker_cache


async def lookup_cik(ticker: str) -> dict:
    """Resolve a ticker to its 10-digit zero-padded SEC CIK + company name."""
    ticker_map = await _load_ticker_map()
    row = ticker_map.get(ticker.strip().upper())
    if row is None:
        raise ValueError(f"Ticker '{ticker}' not found in SEC EDGAR's company list")
    return {
        "cik": str(row["cik_str"]).zfill(10),
        "company_name": row["title"],
        "ticker": ticker.strip().upper(),
    }


async def get_recent_filings(cik: str, forms: list[str] | None = None, limit: int = 5) -> list[dict]:
    """List the most recent filings of the given form types for a CIK."""
    forms = forms or ["10-K", "10-Q", "8-K"]
    url = f"{_SEC_BASE}/submissions/CIK{cik}.json"
    async with httpx.AsyncClient(headers=_headers(), timeout=15) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        data = resp.json()

    recent = data.get("filings", {}).get("recent", {})
    forms_list = recent.get("form", [])
    rows = []
    for i, form in enumerate(forms_list):
        if form not in forms:
            continue
        rows.append(
            {
                "form": form,
                "filing_date": recent["filingDate"][i],
                "report_date": recent.get("reportDate", [""] * len(forms_list))[i],
                "accession_number": recent["accessionNumber"][i],
                "primary_document": recent["primaryDocument"][i],
            }
        )
    rows.sort(key=lambda r: r["filing_date"], reverse=True)
    return rows[:limit]


async def get_company_facts(cik: str, concepts: list[str] | None = None) -> dict:
    """
    Pull a handful of key XBRL facts (revenue, net income, assets, etc.)
    from a company's structured financial data, most-recent-fiscal-year
    figures only. This is much cheaper/faster than parsing full 10-K HTML,
    and gives the agent real historical trend data to reason about.
    """
    concepts = concepts or list(_CONCEPT_ALIASES)
    url = f"{_SEC_BASE}/api/xbrl/companyfacts/CIK{cik}.json"
    async with httpx.AsyncClient(headers=_headers(), timeout=20) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        data = resp.json()

    us_gaap = data.get("facts", {}).get("us-gaap", {})
    result: dict[str, list[dict]] = {}

    for concept in concepts:
        concept_data = None
        for alias in _CONCEPT_ALIASES.get(concept, [concept]):
            if alias in us_gaap:
                concept_data = us_gaap[alias]
                break
        if concept_data is None:
            continue

        usd_values = concept_data.get("units", {}).get("USD", [])
        annual = [v for v in usd_values if v.get("form") == "10-K" and v.get("fp") == "FY"]
        annual.sort(key=lambda v: v.get("end", ""), reverse=True)
        result[concept] = [
            {"fiscal_year": v.get("fy"), "period_end": v["end"], "value_usd": v["val"]}
            for v in annual[:4]
        ]

    return result
