# Agentic Financial Research Platform — Project Context

_Last updated: 2026-07-02_

This document exists to bring any AI assistant (or human) fully up to speed on this project — what it is, why it's built the way it is, what exists right now, and what's planned next. Paste this whole file into a new conversation to continue where we left off.

---

## 1. What this is and why

A resume/portfolio project for a bullet point like:

> **Agentic Financial Research Platform** | Python, FastAPI, PostgreSQL, Docker, Anthropic API | May 2026 – Present
> - Generating investment research reports by orchestrating agents for SEC filings, market news, and company fundamentals
> - Processing financial data through PostgreSQL-backed pipelines and containerized services for scalable analysis workflows
> - Coordinating distributed research, risk-analysis, and market-intelligence agents through orchestration infrastructure

**Product idea:** give it a stock ticker → three specialist AI agents research it in parallel using real data → a lead agent synthesizes their findings into a structured investment research report (thesis, risks, financials, catalysts).

**Primary goal:** learning, with real code the owner understands and can speak to in interviews — not a framework-generated black box. Every step so far has been built incrementally with explanations, and the owner wants to keep working this way (see "Working style" below).

---

## 2. Architecture

```
Client
  │  POST /research {ticker}
  ▼
FastAPI (api service)
  │  creates research_job row, kicks off orchestration in background
  ▼
Orchestrator (asyncio)
  ├──► Filings Agent ───────► SEC EDGAR (10-K/10-Q/8-K, free, no key)
  ├──► Market Intel Agent ──► Finnhub news (free tier key) + yfinance prices
  └──► Fundamentals/Risk Agent ─► yfinance financials + computed ratios
         (all three run concurrently via asyncio.gather)
              │
              ▼
        Synthesis Agent  →  final Markdown/JSON report
              │
              ▼
        PostgreSQL (jobs, per-agent runs, cached raw pulls, final reports)
              │
              ▼
        Jinja2/HTMX frontend: report viewer + metrics dashboard
```

Each specialist agent is a **hand-written tool-use loop** (not a framework like LangGraph/Claude Agent SDK): system prompt defining its role → Claude API call → Claude requests a tool (e.g. `fetch_10k_section`, `get_company_news`) → we execute it in Python → feed the result back → repeat until the agent calls a `submit_findings` tool with structured output. This loop, written by hand, **is** the "orchestration infrastructure" resume line — deliberately not outsourced to a framework, for maximum learning value and interview depth.

---

## 3. Key architectural decisions (already made, don't re-litigate unless asked)

| Decision | Choice | Why |
|---|---|---|
| Agent orchestration | **Raw `anthropic` Python SDK**, hand-written tool-use loops | Max learning value; no framework hides the orchestration logic that's the whole point of the resume bullet. Explicitly rejected Claude Agent SDK and LangGraph for this reason. |
| Data sources | **SEC EDGAR** (`data.sec.gov`, free/no key) for filings, **yfinance** (free) for market data/fundamentals, **Finnhub** (free-tier API key required) for news | Free/near-zero cost, fastest to start. |
| Background jobs | Start with FastAPI `BackgroundTasks`; upgrade to `arq` + Redis later | Don't front-load queue infra before core orchestration logic is solid. Redis slots into docker-compose later for genuine "distributed" flavor. |
| Frontend | **FastAPI + Jinja2 + HTMX + Chart.js (via CDN)** | Stays entirely in Python — no Node/React toolchain. Two pages planned: `/reports` (view generated reports) and `/dashboard` (metrics for demoing: jobs over time, per-agent latency/cost, success rates, most-researched tickers). Explicitly rejected React SPA (too much scope for "minimal") and Streamlit (would mean two services). |
| Docker runtime | **Colima** (not Docker Desktop) | Lightweight, CLI-only, lower resource use. |
| DB primary keys | Plain integer autoincrement | Simpler to read/reason about while learning; not UUID. |
| ORM | **SQLAlchemy 2.0 async** (`Mapped[...]` style) + **asyncpg** driver + **Alembic** migrations | Matches FastAPI's async model; avoids blocking the event loop on DB calls. |

---

## 4. Environment (the messy but important part)

**Machine:** MacBook Air, Apple Silicon (arm64), 8 cores, 8GB RAM, macOS with SIP enabled.

**Critical incident:** Early on, disk was found at **100% full (46MB free out of 245GB)**, which blocked all installs. Root cause: ~63GB of orphaned iOS Simulator runtime disk images under `/Library/Developer/CoreSimulator/` — despite **no Xcode.app being installed on this machine**. These could NOT be removed:
- Two runtimes are SIP-protected (System Integrity Protection) — confirmed via `csrutil status` → enabled, and `sudo rm` failing with "Operation not permitted" even as root. **Do not attempt to disable SIP to reclaim this space** — decided against it as too disruptive for a side project.
- We instead reclaimed space via safe, regenerable caches: Homebrew cache, npm cache, conda package cache, VSCode/JetBrains/Playwright/Electron/node-gyp caches, ShipIt updater staging caches. This got free space from 46MB → ~8.6GB, which was enough to get Colima running with a **right-sized 15GB VM disk** (not the 60GB default, which we don't have room for).
- **Current disk state: ~7.4GB free.** This is workable but not generous — worth monitoring as Docker images/Postgres data accumulate. Flag proactively if it drops further.

**Installed/running:**
- Homebrew (`/opt/homebrew`)
- Colima + Docker CLI + docker-compose (`brew install colima docker docker-compose`), VM started with `colima start --cpu 2 --memory 2 --disk 15`
- Docker verified working (pulled + ran `hello-world` successfully)
- `~/.docker/config.json` configured with `cliPluginsExtraDirs` so `docker compose` (the plugin form) works
- Postgres 14 via Homebrew (`brew services start postgresql@14`), **not yet containerized** — runs natively on the host for now; will be added to docker-compose in a later step
- A `postgres` superuser role was created locally (`CREATE ROLE postgres WITH LOGIN SUPERUSER PASSWORD 'postgres'`) specifically so the local `DATABASE_URL` matches what we'll use in Docker later (avoids rewriting `.env` when we containerize)
- Database `finresearch` created, owned by `postgres` role
- System Python is an ancient 3.9.6 — **not used**. Project uses **Python 3.13.1** via Homebrew (`/opt/homebrew/opt/python@3.13/bin/python3.13`) in a project-local venv.

---

## 5. Where the code lives

**Repo root:** `/Users/rhythmkhandelwal/Documents/main-xyton/agentic-financial-research/`

Not yet a GitHub remote — local git repo only (`git init` done, nothing committed yet; user prefers to commit explicitly rather than have it done automatically).

```
agentic-financial-research/
├── .venv/                    # Python 3.13 virtual env (gitignored)
├── .env                      # actual secrets/config (gitignored) — currently has placeholder values, ANTHROPIC_API_KEY still empty
├── .env.example               # template, tracked in git
├── .gitignore
├── requirements.txt           # see below
├── alembic.ini
├── alembic/
│   ├── env.py                 # wired to app.core.config settings + app.db.base.Base.metadata
│   └── versions/
│       └── e7a75630759c_create_research_jobs_agent_runs_.py   # first + only migration so far
└── app/
    ├── main.py                 # FastAPI app instance + GET /health endpoint (verified working)
    ├── core/
    │   └── config.py            # pydantic-settings Settings class, get_settings() cached singleton
    ├── db/
    │   ├── base.py              # DeclarativeBase
    │   ├── models.py            # ResearchJob, AgentRun, ResearchReport (+ enums)
    │   └── session.py           # async engine, AsyncSessionLocal, get_db() FastAPI dependency
    ├── api/                     # empty — routes go here (Step 5)
    ├── agents/                  # empty — orchestrator + agents go here (Steps 3-4)
    ├── templates/                # empty — Jinja2/HTMX pages go here (Step 8)
    └── static/                   # empty
```

`requirements.txt` currently pins: `fastapi`, `uvicorn[standard]`, `pydantic` + `pydantic-settings`, `python-dotenv`, `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `anthropic`, `httpx`, `yfinance`, `jinja2`, `python-multipart`.

**Run it locally:**
```bash
cd /Users/rhythmkhandelwal/Documents/main-xyton/agentic-financial-research
source .venv/bin/activate
uvicorn app.main:app --reload
# visit http://127.0.0.1:8000/health or /docs (Swagger UI)
```

**DB connection string (local, matches what Docker will use later):**
```
postgresql+asyncpg://postgres:postgres@localhost:5432/finresearch
```

---

## 6. Database schema (implemented, migrated, verified)

Three tables, one clear flow: `ResearchJob` --1:many--> `AgentRun`, and `ResearchJob` --1:1--> `ResearchReport`.

- **`research_jobs`** — one row per "research this ticker" request. Columns: `id`, `ticker`, `status` (enum: pending/running/completed/failed), `error_message`, `created_at`, `started_at`, `completed_at`.
- **`agent_runs`** — one row per specialist-agent execution within a job. This is what will power the metrics dashboard. Columns: `id`, `job_id` (FK), `agent_type` (enum: filings/market_intel/fundamentals_risk/synthesis), `status`, `output` (JSONB — the agent's structured findings), `error_message`, `model`, `input_tokens`, `output_tokens`, `latency_ms`, `cost_usd` (Numeric), `created_at`, `completed_at`.
- **`research_reports`** — final synthesized output. `job_id` is FK **and unique** (DB-level enforcement of "one report per job", not just app logic). Columns: `id`, `job_id`, `ticker`, `content_markdown`, `content_json` (JSONB), `created_at`.

Verified two ways: raw `psql \dt` / `\d` inspection, and an actual async ORM insert → query → delete round-trip through `AsyncSessionLocal` (proves the app-level session plumbing works, not just that Postgres itself is reachable).

A caching table for raw external API pulls (SEC EDGAR/Finnhub/yfinance responses, to respect rate limits and avoid redundant calls) is planned but **deliberately deferred** to the "Polish" step later — will be a second, separate migration, which is itself a good learning moment (incremental schema evolution).

---

## 7. Roadmap / current status

Tracked as a todo list; status as of this document:

1. ✅ **Environment setup** — Colima/Docker, Python 3.13 venv, project scaffold, git init
2. ✅ **Database layer** — Postgres running, SQLAlchemy async models, Alembic migration, verified end-to-end
3. ⏳ **Next up: Build the first agent** — the Filings Agent, alone, as a standalone tool-use loop against SEC EDGAR. This is the "learn how Claude tool-calling actually works" step. **Blocked on:** user needs to add their `ANTHROPIC_API_KEY` to `.env` (get one at console.anthropic.com/settings/keys). Was about to ask about this when the conversation paused.
4. **Remaining agents + orchestrator** — Market Intel Agent (Finnhub news + yfinance prices) and Fundamentals/Risk Agent (yfinance financials + computed ratios), then `asyncio.gather` to run all three concurrently, then the Synthesis Agent that composes the final report.
5. **FastAPI endpoints** — `POST /research` (kick off a job), `GET /research/{id}` (status/result), background execution via `BackgroundTasks` initially, persisting to Postgres.
6. **Dockerize** — Dockerfile for the app + docker-compose.yml (api + db services), one-command bring-up. *(Watch disk space here — only ~7.4GB free.)*
7. **Frontend** — `/reports` (list + detail view, rendered Markdown) and `/dashboard` (Chart.js metrics: jobs over time, per-agent latency/token-cost, success/failure rates, most-researched tickers, cache hit rate) — both server-rendered via Jinja2/HTMX, no separate frontend build.
8. **Polish** — caching layer (the deferred cache table), per-agent cost/latency logging refinement, and a stretch goal: a risk-scoring feature that flags red-flag language in filings (ties directly into the "risk-analysis agents" resume bullet).

**Still needed before Step 3 can proceed:**
- `ANTHROPIC_API_KEY` in `.env`
- `FINNHUB_API_KEY` in `.env` (free signup at finnhub.io/register) — needed later for the Market Intel Agent, not blocking the Filings Agent specifically

---

## 8. Working style / preferences (important for continuity)

- User is **new to most of this stack** (FastAPI, Docker, agent orchestration) — explanations should accompany code, not just dump finished files. Go step by step.
- User wants to **see and read the code**, understand what it does and why, not just get a working black box.
- User explicitly wants a **minimal frontend** for two purposes: viewing generated reports, and viewing DB metrics for demo/analysis purposes.
- Git commits are **only made when explicitly requested** — nothing has been auto-committed; everything from `alembic.ini` onward is currently untracked/unstaged.
- Be proactive about flagging risks (e.g. disk space) but don't take destructive/irreversible system actions (deleting SIP-protected files, disabling SIP, force-pushing, etc.) without explicit confirmation.
