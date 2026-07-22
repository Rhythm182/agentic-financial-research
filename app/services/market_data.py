"""
Thin async wrapper around yfinance (free, no API key required).

yfinance itself is a *synchronous* library built on `requests` — calling it
directly from an `async def` route/agent would block the whole event loop
for the duration of each network call. `asyncio.to_thread` runs the blocking
call in a worker thread instead, so other requests/agents keep making
progress while we wait on Yahoo Finance.
"""

import asyncio
import time
from typing import TypeVar

import yfinance as yf

T = TypeVar("T")


def _with_retries(func, *args, retries: int = 2, delay_seconds: float = 2.0, **kwargs):
    """
    yfinance calls Yahoo's undocumented endpoints directly, which has two
    failure modes worth handling instead of letting the whole agent tool
    call blow up on: a cold-start session/crumb negotiation failure on the
    very first request in a process, and ordinary transient rate-limiting
    (HTTP 429) under load. Both usually succeed on a short retry.
    """
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return func(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 — deliberately broad: retry any transient failure
            last_exc = exc
            if attempt < retries:
                time.sleep(delay_seconds)
    raise last_exc


def _get_price_snapshot_sync(ticker: str) -> dict:
    info = yf.Ticker(ticker).fast_info
    return {
        "ticker": ticker.upper(),
        "last_price": info.get("lastPrice"),
        "previous_close": info.get("previousClose"),
        "day_high": info.get("dayHigh"),
        "day_low": info.get("dayLow"),
        "year_high": info.get("yearHigh"),
        "year_low": info.get("yearLow"),
        "market_cap": info.get("marketCap"),
        "last_volume": info.get("lastVolume"),
    }


async def get_price_snapshot(ticker: str) -> dict:
    return await asyncio.to_thread(_with_retries, _get_price_snapshot_sync, ticker)


def _get_recent_news_sync(ticker: str, limit: int) -> list[dict]:
    news = yf.Ticker(ticker).news or []
    rows = []
    for item in news[:limit]:
        # yfinance's news payload shape has changed across versions (some
        # nest fields under "content", older ones are flat) — handle both
        # rather than being brittle to a minor version bump.
        content = item.get("content", item)
        provider = content.get("provider")
        canonical_url = content.get("canonicalUrl")
        rows.append(
            {
                "title": content.get("title") or item.get("title"),
                "publisher": (
                    provider.get("displayName")
                    if isinstance(provider, dict)
                    else item.get("publisher")
                ),
                "published": content.get("pubDate") or item.get("providerPublishTime"),
                "link": (
                    canonical_url.get("url")
                    if isinstance(canonical_url, dict)
                    else item.get("link")
                ),
            }
        )
    return rows


async def get_recent_news(ticker: str, limit: int = 8) -> list[dict]:
    return await asyncio.to_thread(_with_retries, _get_recent_news_sync, ticker, limit)


_FINANCIALS_KEYS = [
    "trailingPE",
    "forwardPE",
    "priceToBook",
    "debtToEquity",
    "currentRatio",
    "quickRatio",
    "profitMargins",
    "operatingMargins",
    "returnOnEquity",
    "returnOnAssets",
    "freeCashflow",
    "totalCash",
    "totalDebt",
    "revenueGrowth",
    "earningsGrowth",
    "beta",
]


def _get_key_financials_sync(ticker: str) -> dict:
    info = yf.Ticker(ticker).info
    return {key: info.get(key) for key in _FINANCIALS_KEYS}


async def get_key_financials(ticker: str) -> dict:
    return await asyncio.to_thread(_with_retries, _get_key_financials_sync, ticker)
