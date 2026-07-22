"""
The orchestrator: runs the three specialist agents concurrently, records
each as an AgentRun, then runs the synthesis agent and saves the final
report. This is the top-level function FastAPI's background task calls.

Concurrency + database gotcha worth internalizing: a single SQLAlchemy
AsyncSession is NOT safe to use from multiple asyncio tasks at once. Since
the three specialist agents run concurrently via `asyncio.gather`, each one
opens its *own* session in `_run_agent_and_record` rather than sharing one
passed in from the caller.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from app.agents import filings_agent, fundamentals_agent, market_intel_agent, synthesis_agent
from app.agents.loop import AgentRunResult
from app.db.models import AgentRun, AgentRunStatus, AgentType, JobStatus, ResearchJob, ResearchReport
from app.db.session import AsyncSessionLocal


async def _run_agent_and_record(
    job_id: int,
    agent_type: AgentType,
    agent_call: Callable[[], Awaitable[AgentRunResult]],
) -> dict | None:
    """
    Runs one specialist agent and records the outcome as an AgentRun row.
    Returns the agent's findings dict on success, or None on failure (the
    orchestrator decides how to handle a missing piece rather than this
    function raising and aborting its sibling tasks).
    """
    async with AsyncSessionLocal() as db:
        run_row = AgentRun(job_id=job_id, agent_type=agent_type, status=AgentRunStatus.RUNNING)
        db.add(run_row)
        await db.commit()

        try:
            result = await agent_call()
        except Exception as exc:  # noqa: BLE001 — any agent failure must not crash its siblings
            run_row.status = AgentRunStatus.FAILED
            run_row.error_message = str(exc)
            run_row.completed_at = datetime.now(timezone.utc)
            await db.commit()
            return None

        run_row.model = result.model
        run_row.input_tokens = result.input_tokens
        run_row.output_tokens = result.output_tokens
        run_row.latency_ms = result.latency_ms
        run_row.cost_usd = result.cost_usd
        run_row.completed_at = datetime.now(timezone.utc)

        if result.error:
            run_row.status = AgentRunStatus.FAILED
            run_row.error_message = result.error
            await db.commit()
            return None

        run_row.status = AgentRunStatus.COMPLETED
        run_row.output = result.findings
        await db.commit()
        return result.findings


async def run_research_job(job_id: int, ticker: str) -> None:
    async with AsyncSessionLocal() as db:
        job = await db.get(ResearchJob, job_id)
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now(timezone.utc)
        await db.commit()

    try:
        # The three specialist agents don't depend on each other, so we run
        # them concurrently rather than one after another — this is the
        # actual "distributed agent orchestration" the project is about.
        filings_findings, market_findings, fundamentals_findings = await asyncio.gather(
            _run_agent_and_record(job_id, AgentType.FILINGS, lambda: filings_agent.run(ticker)),
            _run_agent_and_record(
                job_id, AgentType.MARKET_INTEL, lambda: market_intel_agent.run(ticker)
            ),
            _run_agent_and_record(
                job_id, AgentType.FUNDAMENTALS_RISK, lambda: fundamentals_agent.run(ticker)
            ),
        )

        if not any([filings_findings, market_findings, fundamentals_findings]):
            raise RuntimeError("All three research agents failed; cannot synthesize a report.")

        # Graceful degradation: if one or two agents failed, still attempt a
        # synthesis with whatever succeeded rather than failing the whole job.
        synthesis_findings = await _run_agent_and_record(
            job_id,
            AgentType.SYNTHESIS,
            lambda: synthesis_agent.run(
                ticker,
                filings_findings or {"error": "filings analysis unavailable"},
                market_findings or {"error": "market intelligence unavailable"},
                fundamentals_findings or {"error": "fundamentals analysis unavailable"},
            ),
        )

        if not synthesis_findings:
            raise RuntimeError("Synthesis agent failed to produce a report.")

        async with AsyncSessionLocal() as db:
            report = ResearchReport(
                job_id=job_id,
                ticker=ticker,
                content_markdown=synthesis_findings.get("markdown_report", ""),
                content_json=synthesis_findings,
            )
            db.add(report)

            job = await db.get(ResearchJob, job_id)
            job.status = JobStatus.COMPLETED
            job.completed_at = datetime.now(timezone.utc)
            await db.commit()

    except Exception as exc:  # noqa: BLE001 — top-level guard: always leave the job in a terminal state
        async with AsyncSessionLocal() as db:
            job = await db.get(ResearchJob, job_id)
            job.status = JobStatus.FAILED
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            await db.commit()
