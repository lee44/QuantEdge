"""Persist and execute user-scoped TradingAgents research jobs."""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models import PortfolioResearchJobRecord, ResearchJobRecord
from app.services.tradingagents_research import ResearchProvider, ResearchUnavailable, run_research

ACTIVE_STATUSES = ("QUEUED", "RUNNING")
JobRecord = ResearchJobRecord | PortfolioResearchJobRecord
JobModel = type[ResearchJobRecord] | type[PortfolioResearchJobRecord]
logger = logging.getLogger(__name__)


def _utc_iso(value: datetime) -> str:
    """Serialize a database timestamp with an explicit UTC offset.

    Args:
        value: UTC timestamp, possibly returned naive by SQLite.

    Returns:
        ISO timestamp with UTC offset.
    """
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


def job_view(record: JobRecord, include_report: bool = False) -> dict[str, Any]:
    """Serialize one job without exposing another account's state.

    Args:
        record: Research job owned by a checked user.
        include_report: Include the completed report payload.

    Returns:
        API-safe job metadata and optional report.
    """
    result: dict[str, Any] = {
        "id": record.id,
        "symbol": record.symbol,
        "analysis_date": record.analysis_date,
        "provider": record.provider,
        "scope": "portfolio" if isinstance(record, PortfolioResearchJobRecord) else "markets",
        "status": record.status,
        "error": record.error,
        "created_at": _utc_iso(record.created_at),
        "updated_at": _utc_iso(record.updated_at),
    }
    if include_report and record.status == "SUCCEEDED" and record.report_json:
        result["report"] = json.loads(record.report_json)
    return result


def create_job(factory: sessionmaker[Session], user_id: str, symbol: str,
               analysis_date: date, provider: ResearchProvider,
               model: JobModel = ResearchJobRecord) -> tuple[JobRecord, bool]:
    """Create a job or reuse an active equivalent to avoid duplicate provider calls.

    Args:
        factory: Database session factory.
        user_id: Authenticated owner ID.
        symbol: Validated ticker.
        analysis_date: Requested research date.
        provider: Selected model provider.
        model: Research table for the requested report scope.

    Returns:
        Job record and whether it was newly created.
    """
    active_query = (
        select(model)
        .where(model.user_id == user_id,
               model.symbol == symbol,
               model.analysis_date == analysis_date.isoformat(),
               model.provider == provider,
               model.status.in_(ACTIVE_STATUSES))
        .order_by(model.created_at.desc())
    )
    try:
        with factory.begin() as session:
            existing = cast(JobRecord | None, session.scalar(active_query))
            if existing is not None:
                return existing, False
            record = cast(JobRecord, model(user_id=user_id, symbol=symbol,
                                           analysis_date=analysis_date.isoformat(), provider=provider,
                                           status="QUEUED"))
            session.add(record)
            session.flush()
            return record, True
    except IntegrityError:
        # The partial unique index closes the gap between lookup and insert.
        with factory() as session:
            existing = cast(JobRecord | None, session.scalar(active_query))
            if existing is None:
                raise
            return existing, False


def execute_job(factory: sessionmaker[Session], job_id: str, arguments: tuple[Any, ...],
                model: JobModel = ResearchJobRecord) -> None:
    """Run research after the HTTP response and persist its terminal state.

    Args:
        factory: Database session factory.
        job_id: Persisted job identifier.
        arguments: Validated arguments for the synchronous research adapter.
        model: Research table containing the job.
    """
    with factory.begin() as session:
        record = cast(JobRecord | None, session.get(model, job_id))
        if record is None or record.status != "QUEUED":
            return
        record.status = "RUNNING"
        record.updated_at = datetime.now(UTC)
    try:
        report = run_research(*arguments)
    except ResearchUnavailable as exc:
        report = None
        error = str(exc)
    except Exception as exc:
        # Provider diagnostics can contain secrets, so expose only a fixed error.
        logger.error("Research job %s failed unexpectedly (%s)", job_id, type(exc).__name__)
        report = None
        error = "Research failed unexpectedly; check backend logs"
    with factory.begin() as session:
        record = cast(JobRecord | None, session.get(model, job_id))
        if record is None:
            return
        record.status = "SUCCEEDED" if report is not None else "FAILED"
        record.report_json = json.dumps(report) if report is not None else None
        record.error = None if report is not None else error
        record.updated_at = datetime.now(UTC)


def expire_stale_jobs(factory: sessionmaker[Session], user_id: str,
                      model: JobModel = ResearchJobRecord) -> None:
    """Mark abandoned jobs failed after the subprocess timeout has passed.

    Args:
        factory: Database session factory.
        user_id: Authenticated owner whose jobs are checked.
        model: Research table containing the jobs.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=12)
    with factory.begin() as session:
        records = cast(list[JobRecord], session.scalars(
            select(model).where(model.user_id == user_id,
                                model.status.in_(ACTIVE_STATUSES))
        ).all())
        for record in records:
            updated_at = record.updated_at
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=UTC)
            if updated_at < cutoff:
                record.status = "FAILED"
                record.error = "Research was interrupted; start a new report"
                record.updated_at = datetime.now(UTC)
