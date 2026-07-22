"""
Server-rendered HTML pages: the ticker-input/progress page, the reports
list + detail views, and the metrics dashboard. Kept deliberately separate
from app/api/*.py (which returns JSON) — same backend, two different
response formats for two different consumers.
"""

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.research import create_and_schedule_job
from app.db.models import AgentRun, ResearchJob, ResearchReport
from app.db.session import get_db

router = APIRouter(tags=["web"])

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@router.get("/", response_class=HTMLResponse)
async def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {})


@router.post("/web/research", response_class=HTMLResponse)
async def submit_research(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    form = await request.form()
    ticker = str(form.get("ticker", "")).strip()
    if not ticker:
        return HTMLResponse('<div class="card">Enter a ticker.</div>', status_code=400)

    job = await create_and_schedule_job(ticker, db, background_tasks)
    return templates.TemplateResponse(
        request,
        "_job_status.html",
        {"job_id": job.id, "ticker": job.ticker, "status": job.status.value, "error_message": None},
    )


@router.get("/web/research/{job_id}/status", response_class=HTMLResponse)
async def research_status(
    request: Request, job_id: int, db: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    job = await db.get(ResearchJob, job_id)
    return templates.TemplateResponse(
        request,
        "_job_status.html",
        {
            "job_id": job.id,
            "ticker": job.ticker,
            "status": job.status.value,
            "error_message": job.error_message,
        },
    )


@router.get("/reports", response_class=HTMLResponse)
async def reports_list(request: Request, db: AsyncSession = Depends(get_db)) -> HTMLResponse:
    # Async SQLAlchemy doesn't support implicit lazy-loading of relationships
    # (accessing job.report in the template without this would raise a
    # MissingGreenlet error) — selectinload eagerly fetches it in one extra
    # query up front instead.
    result = await db.execute(
        select(ResearchJob)
        .options(selectinload(ResearchJob.report))
        .order_by(ResearchJob.created_at.desc())
        .limit(50)
    )
    jobs = result.scalars().all()
    return templates.TemplateResponse(request, "reports_list.html", {"jobs": jobs})


@router.get("/reports/{job_id}", response_class=HTMLResponse)
async def report_detail(
    request: Request, job_id: int, db: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    job = await db.get(ResearchJob, job_id)
    if job is None:
        return HTMLResponse("Report not found", status_code=404)

    runs_result = await db.execute(select(AgentRun).where(AgentRun.job_id == job_id))
    runs = runs_result.scalars().all()

    report_result = await db.execute(
        select(ResearchReport).where(ResearchReport.job_id == job_id)
    )
    report = report_result.scalar_one_or_none()

    return templates.TemplateResponse(
        request, "report_detail.html", {"job": job, "runs": runs, "report": report}
    )


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "dashboard.html", {})
