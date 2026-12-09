import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi import Request
from sqlalchemy.dialects.sqlite import dialect as sqlite_dialect

from app.api.simulations import list_simulations
from app.api import simulations
from app.services.auth import AuthenticatedUser


async def _list_simulations_with_mocked_session(
    *, offset: int = 0, limit: int = 50
) -> tuple[list[dict[str, object]], MagicMock]:
    """Call the history route with a session that records its SQL statement.

    Args:
        offset: Number of rows to skip in the requested history page.
        limit: Maximum number of rows in the requested history page.

    Returns:
        The route response and the mocked session used to execute its query.
    """
    session = MagicMock()
    session.execute.return_value.all.return_value = [
        (
            "simulation-1",
            "EMA study",
            "ema-trend",
            datetime(2024, 1, 1, tzinfo=UTC),
            "historical.parquet",
            '{"request": {"start_date": "2024-01-01", "end_date": "2024-01-31"}}',
            '[{"fast_period": 2, "slow_period": 5, "quantity": "1"}]',
            "SUCCEEDED",
            100,
            None,
        )
    ]
    session_factory = MagicMock()
    session_factory.return_value.__enter__.return_value = session
    application = SimpleNamespace(state=SimpleNamespace(session_factory=session_factory))
    request = Request({"type": "http", "app": application})
    response = await list_simulations(
        request,
        AuthenticatedUser("user-1", "owner@example.com", "ADMIN"),
        offset=offset,
        limit=limit,
    )
    return response, session


def test_simulation_history_uses_summary_columns_and_bounded_pagination() -> None:
    """Verify history pages avoid the large result payload and honor bounds."""
    response, session = asyncio.run(_list_simulations_with_mocked_session(offset=2, limit=3))

    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(dialect=sqlite_dialect(), compile_kwargs={"literal_binds": True}))

    assert "results_json" not in sql
    assert "LIMIT 3 OFFSET 2" in sql
    assert response[0]["configuration_count"] == 1
    assert response[0]["start_date"] == "2024-01-01"
    assert response[0]["end_date"] == "2024-01-31"


def test_simulation_history_keeps_backward_compatible_summary_shape() -> None:
    """Verify the default page preserves the existing summary response fields."""
    response, session = asyncio.run(_list_simulations_with_mocked_session())

    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(dialect=sqlite_dialect(), compile_kwargs={"literal_binds": True}))

    assert "LIMIT 50 OFFSET 0" in sql
    assert set(response[0]) == {
        "id",
        "name",
        "strategy_id",
        "created_at",
        "dataset_path",
        "configuration_count",
        "start_date",
        "end_date",
        "status",
        "progress",
        "error",
    }


def test_async_simulation_job_api_exposes_post_and_poll_routes() -> None:
    """The async contract includes a job polling route alongside submission.

    The frontend contract uses ``POST /simulations/ema`` to obtain a job ID and
    ``GET /simulations/jobs/{job_id}`` to read QUEUED/RUNNING/SUCCEEDED/FAILED
    state. This test intentionally fails until the backend route is present.
    """
    routes = {(route.path, frozenset(route.methods or ())) for route in simulations.router.routes}

    assert ("/simulations/ema", frozenset({"POST"})) in routes
    assert ("/simulations/jobs/{job_id}", frozenset({"GET"})) in routes
