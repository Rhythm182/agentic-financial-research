# Agentic Financial Research Platform

A multi-agent investment research tool: give it a stock ticker, and three specialist AI agents research it concurrently — SEC filings, market intelligence, and fundamentals/risk — before a synthesis agent writes a single investment research report from their findings.

Built to learn (and demonstrate) hand-rolled agent orchestration: the tool-use loops, concurrent dispatch, and failure handling here are custom code, not a framework like LangChain/LangGraph or the Claude Agent SDK.

> **Not investment advice.** This is a research/engineering demo. Nothing it outputs should inform actual investment decisions.

## What it does

1. You submit a ticker (e.g. `AAPL`).
2. Three agents run **concurrently**, each with its own tools it decides how to use:
   - **Filings Agent** — looks up the company's SEC CIK, pulls recent 10-K/10-Q/8-K filings and XBRL financial facts from SEC EDGAR (free, no API key).
   - **Market Intelligence Agent** — pulls current price action and recent news headlines (via `yfinance`).
   - **Fundamentals/Risk Agent** — pulls valuation ratios and balance-sheet health metrics, flags data-backed risk factors.
3. A **Synthesis Agent** combines all three sets of findings into one Markdown investment research report.
4. Everything is persisted to Postgres — every agent call is logged with its latency, token usage, and estimated cost, which powers a metrics dashboard.

## Architecture

```
Client
  │  POST /research {ticker}
  ▼
FastAPI ── creates a ResearchJob row, runs the orchestrator as a background task
  │
  ▼
Orchestrator (asyncio.gather)
  ├──► Filings Agent ───────► SEC EDGAR (10-K/10-Q/8-K + XBRL facts)
  ├──► Market Intel Agent ──► yfinance (price + news)
  └──► Fundamentals Agent ──► yfinance (ratios + balance sheet)
         │  (all three run concurrently; a failed agent doesn't sink the others)
         ▼
  Synthesis Agent → final Markdown report
         │
         ▼
  PostgreSQL (jobs, per-agent runs, reports)
         │
         ▼
  Jinja2/HTMX frontend: research trigger, report viewer, metrics dashboard
```

Each specialist agent is a **hand-written Anthropic tool-use loop**, not a framework call: the agent gets a system prompt and a set of tools, decides for itself which tools to call and in what order, and calls a `submit_findings` tool when it has enough information. See [`app/agents/loop.py`](app/agents/loop.py) for the ~150-line generic loop every agent runs on top of.

## Why these choices

| Decision | Reasoning |
|---|---|
| Raw `anthropic` SDK, no agent framework | The orchestration logic — tool-use loops, concurrent dispatch, partial-failure handling — is the point of this project. A framework would hide exactly the part worth building by hand. |
| SEC EDGAR + `yfinance` for data | Both are free with no signup friction (EDGAR needs no key at all), which keeps the project reproducible for anyone who clones it. |
| FastAPI `BackgroundTasks`, not a task queue (yet) | Research jobs take 10s of seconds (4 Claude calls + data fetching); a queue (arq/Celery + Redis) is the natural next step but wasn't necessary to prove the orchestration pattern first. |
| Jinja2 + HTMX + Chart.js, no separate frontend | Keeps the whole project in Python — no Node build pipeline — while still getting live polling (HTMX) and charts (Chart.js) for demos. |
| Async SQLAlchemy 2.0 + asyncpg | Matches FastAPI's async model; a sync DB driver would block the event loop on every query. |

## Tech stack

Python · FastAPI · PostgreSQL (SQLAlchemy 2.0 async + Alembic) · Anthropic API · Docker/docker-compose · Jinja2 · HTMX · Chart.js

## Running it locally

### Option A — Python venv + local Postgres

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env: set ANTHROPIC_API_KEY, DATABASE_URL, SEC_EDGAR_USER_AGENT

alembic upgrade head
uvicorn app.main:app --reload
```

Visit `http://127.0.0.1:8000` to submit a ticker, `/reports` for report history, `/dashboard` for the metrics dashboard, or `/docs` for the auto-generated API docs.

### Option B — Docker Compose

```bash
cp .env.example .env
# edit .env: set ANTHROPIC_API_KEY, SEC_EDGAR_USER_AGENT
docker compose up --build
```

This brings up Postgres and the API together, running migrations automatically on startup.

## Database schema

Three tables, one flow: `ResearchJob` (1) → (many) `AgentRun`, and `ResearchJob` (1) → (1) `ResearchReport`.

- **`research_jobs`** — one row per "research this ticker" request; tracks status through `pending → running → completed/failed`.
- **`agent_runs`** — one row per specialist-agent execution within a job: model used, input/output tokens, latency, estimated cost, and its structured JSON findings. This table is what feeds the metrics dashboard.
- **`research_reports`** — the final synthesized report (Markdown + structured JSON), one per completed job.

## Resume bullet mapping

| Bullet | Where in the code |
|---|---|
| "Orchestrating agents for SEC filings, market news, and company fundamentals" | [`app/agents/filings_agent.py`](app/agents/filings_agent.py), [`market_intel_agent.py`](app/agents/market_intel_agent.py), [`fundamentals_agent.py`](app/agents/fundamentals_agent.py) |
| "Processing financial data through PostgreSQL-backed pipelines and containerized services" | [`app/db/models.py`](app/db/models.py), [`docker-compose.yml`](docker-compose.yml) |
| "Coordinating distributed research, risk-analysis, and market-intelligence agents through orchestration infrastructure" | [`app/agents/loop.py`](app/agents/loop.py) (the shared tool-use loop), [`app/agents/orchestrator.py`](app/agents/orchestrator.py) (concurrent dispatch + graceful degradation) |

## Roadmap

- [ ] Move background job execution from FastAPI `BackgroundTasks` to a real worker queue (`arq` + Redis)
- [ ] Cache raw external API pulls (SEC/yfinance) to respect rate limits and cut redundant calls
- [ ] Parse full filing text (not just XBRL facts) for deeper filings analysis
- [ ] Deploy the app itself (currently local/Docker-only)
