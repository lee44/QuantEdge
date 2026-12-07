"""Persist and execute user-scoped TradingAgents research jobs."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models import ResearchJobRecord
from app.services.tradingagents_research import ResearchProvider, ResearchUnavailable, run_research

ACTIVE_STATUSES = ("QUEUED", "RUNNING")


def _utc_iso(value: datetime) -> str:
    """Serialize a database timestamp with an explicit UTC offset.

    Args:
        value: UTC timestamp, possibly returned naive by SQLite.

    Returns:
        ISO timestamp with UTC offset.
    """
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


def job_view(record: ResearchJobRecord, include_report: bool = False) -> dict[str, Any]:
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
        "status": record.status,
        "error": record.error,
        "created_at": _utc_iso(record.created_at),
        "updated_at": _utc_iso(record.updated_at),
    }
    if include_report and record.status == "SUCCEEDED" and record.report_json:
        result["report"] = json.loads(record.report_json)
    return result


def create_job(factory: sessionmaker[Session], user_id: str, symbol: str,
               analysis_date: date, provider: ResearchProvider) -> tuple[ResearchJobRecord, bool]:
    """Create a job or reuse an active equivalent to avoid duplicate provider calls.

    Args:
        factory: Database session factory.
        user_id: Authenticated owner ID.
        symbol: Validated ticker.
        analysis_date: Requested research date.
        provider: Selected model provider.

    Returns:
        Job record and whether it was newly created.
    """
    active_query = (
        select(ResearchJobRecord)
        .where(ResearchJobRecord.user_id == user_id,
               ResearchJobRecord.symbol == symbol,
               ResearchJobRecord.analysis_date == analysis_date.isoformat(),
               ResearchJobRecord.provider == provider,
               ResearchJobRecord.status.in_(ACTIVE_STATUSES))
        .order_by(ResearchJobRecord.created_at.desc())
    )
    try:
        with factory.begin() as session:
            existing = session.scalar(active_query)
            if existing is not None:
                return existing, False
            record = ResearchJobRecord(user_id=user_id, symbol=symbol,
                                       analysis_date=analysis_date.isoformat(), provider=provider,
                                       status="QUEUED")
            session.add(record)
            session.flush()
            return record, True
    except IntegrityError:
        # The partial unique index closes the gap between lookup and insert.
        with factory() as session:
            existing = session.scalar(active_query)
            if existing is None:
                raise
            return existing, False


def execute_job(factory: sessionmaker[Session], job_id: str, arguments: tuple[Any, ...]) -> None:
    """Run research after the HTTP response and persist its terminal state.

    Args:
        factory: Database session factory.
        job_id: Persisted job identifier.
        arguments: Validated arguments for the synchronous research adapter.
    """
    with factory.begin() as session:
        record = session.get(ResearchJobRecord, job_id)
        if record is None or record.status != "QUEUED":
            return
        record.status = "RUNNING"
        record.updated_at = datetime.now(UTC)
    try:
        report = run_research(*arguments)
    except ResearchUnavailable as exc:
        report = None
        error = str(exc)
    except Exception:
        # Provider diagnostics can contain secrets, so expose only a fixed error.
        report = None
        error = "Research failed unexpectedly; check backend logs"
    with factory.begin() as session:
        record = session.get(ResearchJobRecord, job_id)
        if record is None:
            return
        record.status = "SUCCEEDED" if report is not None else "FAILED"
        record.report_json = json.dumps(report) if report is not None else None
        record.error = None if report is not None else error
        record.updated_at = datetime.now(UTC)


def expire_stale_jobs(factory: sessionmaker[Session], user_id: str) -> None:
    """Mark abandoned jobs failed after the subprocess timeout has passed.

    Args:
        factory: Database session factory.
        user_id: Authenticated owner whose jobs are checked.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=12)
    with factory.begin() as session:
        records = session.scalars(
            select(ResearchJobRecord).where(ResearchJobRecord.user_id == user_id,
                                            ResearchJobRecord.status.in_(ACTIVE_STATUSES))
        )
        for record in records:
            updated_at = record.updated_at
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=UTC)
            if updated_at < cutoff:
                record.status = "FAILED"
                record.error = "Research was interrupted; start a new report"
                record.updated_at = datetime.now(UTC)
