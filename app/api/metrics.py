"""
Aggregation endpoints powering the metrics dashboard: per-agent
latency/cost, jobs over time, success rates, most-researched tickers.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentRun, ResearchJob
from app.db.session import get_db

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


@router.get("/summary")
async def metrics_summary(db: AsyncSession = Depends(get_db)) -> dict:
    status_counts_result = await db.execute(
        select(ResearchJob.status, func.count(ResearchJob.id)).group_by(ResearchJob.status)
    )
    jobs_by_status = {status.value: count for status, count in status_counts_result.all()}

    agent_stats_result = await db.execute(
        select(
            AgentRun.agent_type,
            func.count(AgentRun.id).label("runs"),
            func.avg(AgentRun.latency_ms).label("avg_latency_ms"),
            func.sum(AgentRun.cost_usd).label("total_cost_usd"),
        ).group_by(AgentRun.agent_type)
    )
    per_agent = [
        {
            "agent_type": row.agent_type.value,
            "runs": row.runs,
            "avg_latency_ms": round(row.avg_latency_ms) if row.avg_latency_ms else None,
            "total_cost_usd": float(row.total_cost_usd) if row.total_cost_usd else 0.0,
        }
        for row in agent_stats_result.all()
    ]

    jobs_over_time_result = await db.execute(
        select(
            func.date(ResearchJob.created_at).label("day"),
            func.count(ResearchJob.id).label("count"),
        )
        .group_by(func.date(ResearchJob.created_at))
        .order_by(func.date(ResearchJob.created_at))
    )
    jobs_over_time = [
        {"day": str(row.day), "count": row.count} for row in jobs_over_time_result.all()
    ]

    top_tickers_result = await db.execute(
        select(ResearchJob.ticker, func.count(ResearchJob.id).label("count"))
        .group_by(ResearchJob.ticker)
        .order_by(func.count(ResearchJob.id).desc())
        .limit(10)
    )
    top_tickers = [{"ticker": row.ticker, "count": row.count} for row in top_tickers_result.all()]

    total_cost_result = await db.execute(select(func.sum(AgentRun.cost_usd)))
    total_cost = total_cost_result.scalar() or 0

    return {
        "jobs_by_status": jobs_by_status,
        "total_jobs": sum(jobs_by_status.values()),
        "total_cost_usd": float(total_cost),
        "per_agent": per_agent,
        "jobs_over_time": jobs_over_time,
        "top_tickers": top_tickers,
    }
