"""
JSON API for creating and inspecting research jobs.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.orchestrator import run_research_job
from app.db.models import AgentRun, JobStatus, ResearchJob, ResearchReport
from app.db.session import get_db

router = APIRouter(prefix="/research", tags=["research"])


async def create_and_schedule_job(
    ticker: str, db: AsyncSession, background_tasks: BackgroundTasks
) -> ResearchJob:
    """
    Shared by both the JSON API route below and the HTMX form route in
    app/web/routes.py, so job-creation logic lives in exactly one place.
    """
    ticker = ticker.strip().upper()
    job = ResearchJob(ticker=ticker, status=JobStatus.PENDING)
    db.add(job)
    await db.commit()
    await db.refresh(job)

    # BackgroundTasks runs this *after* the response is sent, in the same
    # process — good enough for a demo. A production system would hand this
    # off to a separate worker queue (arq/Celery) instead, so a process
    # restart mid-job doesn't silently lose work.
    background_tasks.add_task(run_research_job, job.id, ticker)
    return job


class CreateResearchJobRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=10)


class CreateResearchJobResponse(BaseModel):
    job_id: int
    ticker: str
    status: JobStatus


@router.post("", response_model=CreateResearchJobResponse, status_code=202)
async def create_research_job(
    payload: CreateResearchJobRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> CreateResearchJobResponse:
    job = await create_and_schedule_job(payload.ticker, db, background_tasks)
    return CreateResearchJobResponse(job_id=job.id, ticker=job.ticker, status=job.status)


class ResearchJobSummary(BaseModel):
    job_id: int
    ticker: str
    status: JobStatus
    created_at: str
    completed_at: str | None


@router.get("", response_model=list[ResearchJobSummary])
async def list_research_jobs(
    limit: int = 50, db: AsyncSession = Depends(get_db)
) -> list[ResearchJobSummary]:
    result = await db.execute(
        select(ResearchJob).order_by(ResearchJob.created_at.desc()).limit(limit)
    )
    jobs = result.scalars().all()
    return [
        ResearchJobSummary(
            job_id=j.id,
            ticker=j.ticker,
            status=j.status,
            created_at=j.created_at.isoformat(),
            completed_at=j.completed_at.isoformat() if j.completed_at else None,
        )
        for j in jobs
    ]


class AgentRunOut(BaseModel):
    agent_type: str
    status: str
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    error_message: str | None


class ResearchJobDetail(BaseModel):
    job_id: int
    ticker: str
    status: JobStatus
    error_message: str | None
    created_at: str
    started_at: str | None
    completed_at: str | None
    agent_runs: list[AgentRunOut]
    report_markdown: str | None
    report_json: dict | None


@router.get("/{job_id}", response_model=ResearchJobDetail)
async def get_research_job(job_id: int, db: AsyncSession = Depends(get_db)) -> ResearchJobDetail:
    job = await db.get(ResearchJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found")

    runs_result = await db.execute(select(AgentRun).where(AgentRun.job_id == job_id))
    runs = runs_result.scalars().all()

    report_result = await db.execute(
        select(ResearchReport).where(ResearchReport.job_id == job_id)
    )
    report = report_result.scalar_one_or_none()

    return ResearchJobDetail(
        job_id=job.id,
        ticker=job.ticker,
        status=job.status,
        error_message=job.error_message,
        created_at=job.created_at.isoformat(),
        started_at=job.started_at.isoformat() if job.started_at else None,
        completed_at=job.completed_at.isoformat() if job.completed_at else None,
        agent_runs=[
            AgentRunOut(
                agent_type=r.agent_type.value,
                status=r.status.value,
                latency_ms=r.latency_ms,
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                cost_usd=float(r.cost_usd) if r.cost_usd is not None else None,
                error_message=r.error_message,
            )
            for r in runs
        ],
        report_markdown=report.content_markdown if report else None,
        report_json=report.content_json if report else None,
    )
