from __future__ import annotations

import json
import secrets
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from app.api.auth import current_user
from app.backtesting.engine import BacktestConfig
from app.backtesting.sweep import (
    EmaParameters,
    RuleParameters,
    ema_parameter_grid,
    load_parquet_series,
    rule_parameter_grid,
    run_ema_sweep,
    run_rule_based_sweep,
)
from app.models import SimulationExperimentRecord
from app.services.auth import AuthenticatedUser
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

router = APIRouter(prefix="/simulations")


class SimulationRequest(BaseModel):
    """Canonical simulation request with strategy-specific parameters.

    The ``parameters`` object is the stable contract for catalog strategies.
    ``fast_periods`` and ``slow_periods`` remain accepted for the existing EMA
    route and for the current client adapter.
    """

    timeframe: str = Field(default="intraday", pattern="^(intraday|daily)$")
    strategy_id: str = Field(min_length=1, max_length=40)
    name: str | None = Field(default=None, max_length=120)
    symbols: list[str] = Field(min_length=1, max_length=10)
    parameters: dict[str, object] = Field(default_factory=dict)
    fast_periods: list[int] = Field(default_factory=list, max_length=20)
    slow_periods: list[int] = Field(default_factory=list, max_length=20)
    quantity: Decimal = Field(default=Decimal("1"), gt=0)
    initial_cash: Decimal = Field(default=Decimal("100000"), gt=0)
    test_fraction: Decimal = Field(default=Decimal("0.3"), gt=0, lt=1)
    start_date: date | None = None
    end_date: date | None = None

    @property
    def date_range(self) -> tuple[datetime | None, datetime | None]:
        start = datetime.combine(self.start_date, time.min, tzinfo=UTC) if self.start_date else None
        end = datetime.combine(self.end_date + timedelta(days=1), time.min, tzinfo=UTC) if self.end_date else None
        return start, end


def serialize(item: object, training_item: object | None = None) -> dict[str, object]:
    """Serialize one sweep result without converting Decimal values to floats.

    Args:
        item: EMA or rule-strategy sweep result.
        training_item: Optional matching training result for held-out output.

    Returns:
        JSON-compatible result fields, including strategy-specific parameters.
    """
    result = item.backtest  # type: ignore[attr-defined]
    params = item.parameters  # type: ignore[attr-defined]
    metrics = result.metrics
    parameter_values = _serialize_parameter_values(params)
    serialized = {
        **parameter_values,
        "parameters": parameter_values,
        "test": item.test,
        "metrics": {key: str(value) for key, value in asdict(metrics).items()},
        "equity_curve": [str(value) for value in result.equity_curve],
        "trades": [{**asdict(trade), "side": trade.side.value, "quantity": str(trade.quantity), "price": str(trade.price), "timestamp": str(trade.timestamp)} for trade in result.trades],
    }
    if training_item is not None:
        training_metrics = training_item.backtest.metrics  # type: ignore[attr-defined]
        serialized["training_metrics"] = {key: str(value) for key, value in asdict(training_metrics).items()}
    return serialized


def serialize_parameters(parameters: EmaParameters | RuleParameters) -> dict[str, object]:
    """Serialize a configuration for persistence in the experiment record.

    Args:
        parameters: EMA or catalog rule-strategy configuration.

    Returns:
        JSON-compatible configuration values with Decimal fields as strings.
    """
    return _serialize_parameter_values(parameters)


def _serialize_parameter_values(parameters: EmaParameters | RuleParameters) -> dict[str, object]:
    """Return flat, JSON-compatible fields for one configuration.

    Args:
        parameters: Configuration to serialize.

    Returns:
        Flat parameter fields, retaining legacy EMA keys.
    """
    values = parameters.as_dict() if isinstance(parameters, RuleParameters) else asdict(parameters)
    return {key: str(value) if isinstance(value, Decimal) else value for key, value in values.items()}


def _rule_request_values(payload: SimulationRequest) -> dict[str, object]:
    """Normalize canonical rule parameters and compatibility aliases.

    Args:
        payload: Validated simulation request.

    Returns:
        Canonical parameter names consumed by the domain sweep dispatcher.

    Raises:
        ValueError: If a request uses conflicting canonical and alias values.
    """
    values = dict(payload.parameters)
    aliases = {
        "standard_deviations": "deviation",
        "lookback_period": "lookback",
        "atr_period": "period",
        "risk_multiplier": "risk_budget",
    }
    for alias, canonical in aliases.items():
        if alias in values:
            if canonical in values and values[canonical] != values[alias]:
                raise ValueError(f"parameters '{alias}' and '{canonical}' conflict")
            values[canonical] = values.pop(alias)
    if payload.strategy_id == "sma-crossover" and not values:
        values.update(fast_period=payload.fast_periods, slow_period=payload.slow_periods)
    if payload.strategy_id == "ema-trend" and not values:
        values.update(fast_periods=payload.fast_periods, slow_periods=payload.slow_periods)
    if payload.strategy_id != "ema-trend" and "quantity" not in values:
        values["quantity"] = payload.quantity
    return values


def _configuration_key(parameters: EmaParameters | RuleParameters) -> tuple[object, ...]:
    """Return a stable key matching training and held-out configurations.

    Args:
        parameters: EMA or rule-strategy configuration.

    Returns:
        Hashable configuration identity.
    """
    if isinstance(parameters, RuleParameters):
        return (parameters.strategy_id, *parameters.values)
    return (parameters.fast_period, parameters.slow_period, parameters.quantity)


@router.post("/ema")
async def run_simulation(payload: SimulationRequest, request: Request, user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    """Run and persist one deterministic historical simulation study.

    Args:
        payload: Strategy-specific simulation contract.
        request: FastAPI request containing settings and database state.
        user: Authenticated owner of the saved simulation.

    Returns:
        Persisted simulation metadata, request configuration, and held-out results.

    Raises:
        HTTPException: If the strategy is guarded, data is unavailable, or the
            request cannot produce a valid deterministic simulation.
    """
    if payload.strategy_id == "ml-extension":
        raise HTTPException(
            status_code=422,
            detail="The machine-learning extension is visible for planning but is not runnable until a validated out-of-sample model is configured.",
        )
    if payload.strategy_id != "ema-trend" and payload.strategy_id not in {
        "sma-crossover",
        "rsi-reversion",
        "macd-trend",
        "bollinger-reversion",
        "momentum",
        "breakout",
        "volume-confirmed",
        "atr-volatility",
        "pairs-spread",
    }:
        raise HTTPException(
            status_code=422,
            detail=f"Simulation strategy '{payload.strategy_id}' is not supported by the backtest engine.",
        )
    settings = request.app.state.settings
    if not settings.huggingface_market_data_path:
        raise HTTPException(status_code=503, detail="Configure HUGGINGFACE_MARKET_DATA_PATH first")
    try:
        start, end = payload.date_range
        series = load_parquet_series(settings.huggingface_market_data_path, payload.symbols, start=start, end=end, timeframe=payload.timeframe)
        request_values = _rule_request_values(payload)
        if payload.strategy_id == "ema-trend":
            fast_periods = request_values.get("fast_periods", payload.fast_periods)
            slow_periods = request_values.get("slow_periods", payload.slow_periods)
            if not isinstance(fast_periods, list) or not isinstance(slow_periods, list) or not fast_periods or not slow_periods:
                raise ValueError("EMA requests require non-empty fast_periods and slow_periods")
            parameters: tuple[EmaParameters, ...] | tuple[RuleParameters, ...] = ema_parameter_grid(fast_periods, slow_periods, payload.quantity)
            results = run_ema_sweep(series, parameters, BacktestConfig(initial_cash=payload.initial_cash), payload.test_fraction)
        else:
            parameters = rule_parameter_grid(payload.strategy_id, request_values)
            if payload.strategy_id == "pairs-spread" and len(series) != 2:
                raise ValueError("pairs-spread requires exactly two symbols")
            results = run_rule_based_sweep(series, parameters, BacktestConfig(initial_cash=payload.initial_cash), payload.test_fraction)
        if len(parameters) > 100:
            raise ValueError("parameter grid may contain at most 100 combinations")
    except (RuntimeError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    training_by_parameters = {
        _configuration_key(item.parameters): item
        for item in results
        if not item.test
    }
    held_out = sorted(
        (item for item in results if item.test),
        key=lambda item: training_by_parameters[_configuration_key(item.parameters)].backtest.metrics.sharpe_ratio,
        reverse=True,
    )
    payload_json = {"symbols": sorted(series), "bar_counts": {symbol: len(bars) for symbol, bars in series.items()}, "request": payload.model_dump(mode="json")}
    result_json = [
        serialize(
            item,
            training_by_parameters[_configuration_key(item.parameters)],
        )
        for item in held_out
    ]
    simulation_name = payload.name.strip() if payload.name and payload.name.strip() else f"{payload.strategy_id} study {secrets.token_hex(3).upper()}"
    with request.app.state.session_factory.begin() as session:
        record = SimulationExperimentRecord(
            user_id=user.id,
            name=simulation_name,
            strategy_id=payload.strategy_id,
            symbols_json=json.dumps(payload_json),
            parameters_json=json.dumps([serialize_parameters(item) for item in parameters]),
            results_json=json.dumps(result_json),
            dataset_path=str(settings.huggingface_market_data_path),
        )
        session.add(record)
        session.flush()
        experiment_id = record.id
    return {"id": experiment_id, "name": simulation_name, "strategy_id": payload.strategy_id, **payload_json, "results": result_json}


@router.get("")
async def list_simulations(
    request: Request,
    user: AuthenticatedUser = Depends(current_user),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[dict[str, object]]:
    """Return a bounded page of the authenticated user's simulation summaries.

    Args:
        request: FastAPI request containing the application session factory.
        user: Authenticated identity whose simulations may be returned.
        offset: Number of newest simulations to skip before returning results.
        limit: Maximum number of simulation summaries to return.

    Returns:
        Simulation summary records ordered newest first.
    """
    with request.app.state.session_factory() as session:
        rows = session.execute(
            select(
                SimulationExperimentRecord.id,
                SimulationExperimentRecord.name,
                SimulationExperimentRecord.strategy_id,
                SimulationExperimentRecord.created_at,
                SimulationExperimentRecord.dataset_path,
                SimulationExperimentRecord.symbols_json,
                SimulationExperimentRecord.parameters_json,
            )
            .where(SimulationExperimentRecord.user_id == user.id)
            .order_by(SimulationExperimentRecord.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        summaries = []
        for row in rows:
            experiment_id, name, strategy_id, created_at, dataset_path, symbols_json, parameters_json = row
            configuration = json.loads(symbols_json)
            run_request = configuration.get("request", {})
            summaries.append(
                {
                    "id": experiment_id,
                    "name": name,
                    "strategy_id": strategy_id,
                    "created_at": created_at,
                    "dataset_path": dataset_path,
                    "configuration_count": len(json.loads(parameters_json)),
                    "start_date": run_request.get("start_date"),
                    "end_date": run_request.get("end_date"),
                }
            )
        return summaries


@router.get("/{experiment_id}")
async def get_simulation(experiment_id: str, request: Request, user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        row = session.scalar(select(SimulationExperimentRecord).where(SimulationExperimentRecord.id == experiment_id, SimulationExperimentRecord.user_id == user.id))
        if row is None:
            raise HTTPException(status_code=404, detail="Simulation not found")
        return {
            "id": row.id,
            "name": row.name,
            "strategy_id": row.strategy_id,
            "created_at": row.created_at,
            "dataset_path": row.dataset_path,
            "configuration": json.loads(row.symbols_json),
            "parameters": json.loads(row.parameters_json),
            "results": json.loads(row.results_json),
        }


@router.delete("/{experiment_id}", status_code=204, response_model=None)
async def delete_simulation(experiment_id: str, request: Request, user: AuthenticatedUser = Depends(current_user)) -> None:
    with request.app.state.session_factory.begin() as session:
        row = session.scalar(select(SimulationExperimentRecord).where(SimulationExperimentRecord.id == experiment_id, SimulationExperimentRecord.user_id == user.id))
        if row is None:
            raise HTTPException(status_code=404, detail="Simulation not found")
        session.delete(row)
