"""
Core schema for the research platform.

Three tables, one clear flow:

  ResearchJob  --1-to-many-->  AgentRun
      |
      1-to-1
      v
  ResearchReport

A ResearchJob is created the moment someone asks to research a ticker.
Each specialist agent (filings / market-intel / fundamentals-risk /
synthesis) that runs as part of that job gets its own AgentRun row — this
is what lets the metrics dashboard later show per-agent latency, token
usage, and cost. Once the synthesis agent finishes, we write a single
ResearchReport row holding the final output.
"""

import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentType(str, enum.Enum):
    FILINGS = "filings"
    MARKET_INTEL = "market_intel"
    FUNDAMENTALS_RISK = "fundamentals_risk"
    SYNTHESIS = "synthesis"


class AgentRunStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ResearchJob(Base):
    """One row per 'research this ticker' request."""

    __tablename__ = "research_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(10), index=True)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status"), default=JobStatus.PENDING, index=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # `cascade="all, delete-orphan"` means: if a ResearchJob row is deleted,
    # delete its AgentRun children too — a job's agent runs don't make
    # sense without the parent job.
    agent_runs: Mapped[list["AgentRun"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    report: Mapped["ResearchReport | None"] = relationship(
        back_populates="job", cascade="all, delete-orphan", uselist=False
    )

    def __repr__(self) -> str:
        return f"<ResearchJob id={self.id} ticker={self.ticker} status={self.status}>"


class AgentRun(Base):
    """One row per specialist-agent execution within a ResearchJob."""

    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("research_jobs.id"), index=True)

    agent_type: Mapped[AgentType] = mapped_column(Enum(AgentType, name="agent_type"))
    status: Mapped[AgentRunStatus] = mapped_column(
        Enum(AgentRunStatus, name="agent_run_status"), default=AgentRunStatus.PENDING
    )

    # Structured output the agent produced (its `submit_findings` tool call
    # payload) — kept as JSONB so Postgres can index/query into it later
    # without us needing a rigid column-per-field schema.
    output: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Observability fields — this is what powers the "per-agent
    # latency/cost" panels on the metrics dashboard.
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(nullable=True)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped["ResearchJob"] = relationship(back_populates="agent_runs")

    def __repr__(self) -> str:
        return f"<AgentRun id={self.id} job_id={self.job_id} agent_type={self.agent_type}>"


class ResearchReport(Base):
    """The final synthesized report for a completed ResearchJob."""

    __tablename__ = "research_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("research_jobs.id"), unique=True, index=True
    )
    ticker: Mapped[str] = mapped_column(String(10), index=True)

    content_markdown: Mapped[str] = mapped_column(Text)
    content_json: Mapped[dict] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    job: Mapped["ResearchJob"] = relationship(back_populates="report")

    def __repr__(self) -> str:
        return f"<ResearchReport id={self.id} ticker={self.ticker}>"
