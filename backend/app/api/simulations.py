from __future__ import annotations

import json
import secrets
import httpx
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
    run_walk_forward_sweep,
)
from app.backtesting.metrics import calculate_metrics
from app.models import SimulationExperimentRecord, SimulationReviewRecord
from app.domain import Bar
from app.services.alpaca_market import _get as alpaca_data_get
from app.services.auth import AuthenticatedUser
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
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
    slippage_bps: Decimal = Field(default=Decimal("5"), ge=0, le=1000)
    commission: Decimal = Field(default=Decimal("0"), ge=0)
    liquidate_at_end: bool = True
    validation_mode: str = Field(default="holdout", pattern="^(holdout|walk_forward)$")
    benchmark_symbol: str | None = None
    costs: dict[str, object] = Field(default_factory=dict)
    validation: dict[str, object] = Field(default_factory=dict)
    start_date: date | None = None
    end_date: date | None = None
    optimize: bool = False
    optimization_objective: str = Field(default="sharpe_ratio", pattern="^(sharpe_ratio|total_return|profit_factor)$")
    optimization_min_trades: int = Field(default=1, ge=0, le=100000)
    optimization_max_drawdown: Decimal | None = Field(default=None, le=0)
    data_source: str = Field(default="parquet", pattern="^(parquet|alpaca)$")

    @property
    def date_range(self) -> tuple[datetime | None, datetime | None]:
        start = datetime.combine(self.start_date, time.min, tzinfo=UTC) if self.start_date else None
        end = datetime.combine(self.end_date + timedelta(days=1), time.min, tzinfo=UTC) if self.end_date else None
        return start, end


class SimulationExplanationRequest(BaseModel):
    """Request an LLM explanation for one simulation variation.

    Args:
        strategy_id: Strategy catalog identifier.
        parameters: Selected variation parameters.
        metrics: Held-out performance metrics.
        training_metrics: Optional training performance metrics.

    Returns:
        Validated explanation request data.
    """

    strategy_id: str = Field(min_length=1, max_length=40)
    parameters: dict[str, object] = Field(default_factory=dict)
    metrics: dict[str, str] = Field(default_factory=dict)
    training_metrics: dict[str, str] | None = None


class SimulationReviewRequest(BaseModel):
    """Payload for persisting one generated strategy review."""

    variation_key: str = Field(min_length=1, max_length=120)
    review_markdown: str = Field(min_length=1, max_length=50000)
    provider: str = Field(min_length=1, max_length=20)
    model: str = Field(min_length=1, max_length=200)


def serialize(
    item: object,
    training_item: object | None = None,
    benchmark_metrics: dict[str, str] | None = None,
    benchmark_curve: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    """Serialize one sweep result without converting Decimal values to floats.

    Args:
        item: EMA or rule-strategy sweep result.
        training_item: Optional matching training result for held-out output.
        benchmark_metrics: Optional buy-and-hold metrics for the same window.
        benchmark_curve: Optional timestamped benchmark close prices for charting.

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
        "realized_trades": [{key: str(value) if isinstance(value, Decimal) else value for key, value in asdict(trade).items()} for trade in result.realized_trades],
        "metadata": {key: str(value) if isinstance(value, Decimal) else value for key, value in result.metadata.items()},
    }
    if training_item is not None:
        # Keep selection metrics tied to the held-out partition, while exposing
        # the complete requested-period activity for the results viewer.
        activity_trades = sorted(
            (*training_item.backtest.trades, *result.trades),
            key=lambda trade: trade.timestamp,
        )  # type: ignore[attr-defined]
        serialized["activity_trades"] = [
            {**asdict(trade), "side": trade.side.value, "quantity": str(trade.quantity), "price": str(trade.price), "timestamp": str(trade.timestamp)}
            for trade in activity_trades
        ]
    if training_item is not None:
        training_metrics = training_item.backtest.metrics  # type: ignore[attr-defined]
        serialized["training_metrics"] = {key: str(value) for key, value in asdict(training_metrics).items()}
    if benchmark_metrics is not None:
        serialized["benchmark_metrics"] = benchmark_metrics
    if benchmark_curve is not None:
        serialized["benchmark_curve"] = benchmark_curve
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


def _validate_strategy(payload: SimulationRequest) -> None:
    """Reject guarded or unknown simulation strategies before creating a job.

    Args:
        payload: Validated simulation request.

    Raises:
        HTTPException: If the selected strategy is unavailable.
    """
    supported = {"ema-trend", "sma-crossover", "rsi-reversion", "macd-trend", "bollinger-reversion", "momentum", "breakout", "volume-confirmed", "atr-volatility", "pairs-spread"}
    if payload.strategy_id == "ml-extension":
        raise HTTPException(status_code=422, detail="The machine-learning extension is visible for planning but is not runnable until a validated out-of-sample model is configured.")
    if payload.strategy_id not in supported:
        raise HTTPException(status_code=422, detail=f"Simulation strategy '{payload.strategy_id}' is not supported by the backtest engine.")


def _optimization_values(payload: SimulationRequest) -> dict[str, object]:
    """Build a bounded, strategy-specific search space for optimization.

    Args:
        payload: Validated simulation request.

    Returns:
        Candidate parameter values suitable for the existing sweep functions.

    Raises:
        ValueError: If the requested search would exceed the safe configuration cap.
    """
    if payload.strategy_id == "ema-trend":
        return {"fast_periods": [3, 5, 8, 10, 15, 20], "slow_periods": [20, 30, 50, 75, 100]}
    if payload.strategy_id == "sma-crossover":
        return {"fast_period": [3, 5, 8, 10, 15, 20], "slow_period": [20, 30, 50, 75, 100], "quantity": payload.quantity}
    defaults = {
        "rsi-reversion": {"period": [7, 14, 21], "oversold": [25, 30, 35], "overbought": [65, 70, 75]},
        "macd-trend": {"fast_period": [8, 12, 16], "slow_period": [20, 26, 32], "signal_period": [5, 9, 13]},
        "bollinger-reversion": {"period": [10, 20, 30], "deviation": [1, 2, 3]},
        "momentum": {"lookback": [10, 20, 40], "threshold": ["0.005", "0.01", "0.02"]},
        "breakout": {"lookback": [10, 20, 40]},
        "volume-confirmed": {"lookback": [10, 20, 40], "volume_multiplier": ["1.2", "1.5", "2"]},
        "atr-volatility": {"period": [7, 14, 21], "risk_budget": ["0.5", "1", "2"]},
        "pairs-spread": {"lookback": [10, 20, 40], "entry_zscore": ["1.5", "2", "2.5"], "exit_zscore": ["0.25", "0.5", "0.75"]},
    }
    values = dict(defaults.get(payload.strategy_id, {}))
    if not values:
        raise ValueError("no optimization search space is defined for this strategy")
    values["quantity"] = payload.quantity
    return values


def _load_alpaca_series(symbols: list[str], start: datetime | None, end: datetime | None, timeframe: str, api_key: str, secret_key: str) -> dict[str, tuple[Bar, ...]]:
    """Fetch bounded historical bars from Alpaca and normalize them for backtests.

    Args:
        symbols: Requested equity symbols.
        start: Inclusive UTC start time.
        end: Exclusive UTC end time.
        timeframe: Requested intraday or daily bars.
        api_key: Server-side Alpaca market-data key.
        secret_key: Server-side Alpaca market-data secret.

    Returns:
        Chronological Alpaca bars keyed by uppercase symbol.
    """
    if not start or not end:
        raise ValueError("Start and end dates are required when using Alpaca historical data")
    from urllib.parse import urlencode
    result: dict[str, tuple[Bar, ...]] = {}
    for symbol in dict.fromkeys(item.upper().strip() for item in symbols):
        query: dict[str, str] = {"timeframe": "1Min" if timeframe == "intraday" else "1Day", "start": start.isoformat(), "end": end.isoformat(), "feed": "iex", "limit": "10000"}
        rows: list[dict[str, object]] = []
        token = ""
        while True:
            if token:
                query["page_token"] = token
            data = alpaca_data_get(f"/v2/stocks/{symbol}/bars?{urlencode(query)}", api_key, secret_key)
            bars = data.get("bars")
            if not isinstance(bars, list):
                raise ValueError(f"Alpaca returned invalid historical bars for {symbol}")
            rows.extend(row for row in bars if isinstance(row, dict))
            token = str(data.get("next_page_token") or "")
            if not token:
                break
        normalized = tuple(Bar(symbol, datetime.fromisoformat(str(row["t"]).replace("Z", "+00:00")).astimezone(UTC), Decimal(str(row["o"])), Decimal(str(row["h"])), Decimal(str(row["l"])), Decimal(str(row["c"])), int(row["v"]), "ALPACA_HISTORICAL") for row in rows)
        if not normalized:
            raise ValueError(f"Alpaca returned no historical bars for {symbol} in the selected date range")
        result[symbol] = normalized
    return result


def _execute_simulation(
    payload: SimulationRequest,
    dataset_path: str,
    alpaca_credentials: tuple[str, str] | None = None,
) -> tuple[dict[str, object], list[dict[str, object]], tuple[EmaParameters, ...] | tuple[RuleParameters, ...]]:
    """Execute a simulation request without HTTP or persistence concerns.

    Args:
        payload: Validated simulation request.
        dataset_path: Historical parquet archive path.

    Returns:
        Dataset metadata, serialized results, and tested parameter configurations.

    Raises:
        ValueError: If the request cannot produce a valid deterministic simulation.
    """
    start, end = payload.date_range
    cost_values = payload.costs
    slippage_bps = Decimal(str(cost_values.get("slippage_bps", payload.slippage_bps)))
    commission = Decimal(str(cost_values.get("commission", payload.commission)))
    validation_values = payload.validation
    test_fraction = Decimal(str(validation_values.get("test_fraction", payload.test_fraction)))
    validation_method = str(validation_values.get("method", payload.validation_mode))
    if payload.data_source == "alpaca":
        if alpaca_credentials is None:
            raise ValueError("Save Alpaca market-data credentials in Settings to use Alpaca historical data")
        api_key, secret_key = alpaca_credentials
        symbols = list(dict.fromkeys([*payload.symbols, *([payload.benchmark_symbol] if payload.benchmark_symbol else [])]))
        series = _load_alpaca_series(symbols, start, end, payload.timeframe, api_key, secret_key)
        benchmark_series = {payload.benchmark_symbol.upper(): series[payload.benchmark_symbol.upper()]} if payload.benchmark_symbol else {}
        series = {symbol.upper(): series[symbol.upper()] for symbol in payload.symbols}
    else:
        benchmark_series = load_parquet_series(dataset_path, [payload.benchmark_symbol], start=start, end=end, timeframe=payload.timeframe) if payload.benchmark_symbol else {}
        series = load_parquet_series(dataset_path, payload.symbols, start=start, end=end, timeframe=payload.timeframe)
    request_values = _optimization_values(payload) if payload.optimize else _rule_request_values(payload)
    if payload.strategy_id == "ema-trend":
        fast_periods = request_values.get("fast_periods", payload.fast_periods)
        slow_periods = request_values.get("slow_periods", payload.slow_periods)
        if not isinstance(fast_periods, list) or not isinstance(slow_periods, list) or not fast_periods or not slow_periods:
            raise ValueError("EMA requests require non-empty fast_periods and slow_periods")
        parameters: tuple[EmaParameters, ...] | tuple[RuleParameters, ...] = ema_parameter_grid(fast_periods, slow_periods, payload.quantity)
        if len(parameters) > 100:
            raise ValueError("parameter grid may contain at most 100 combinations")
        config = BacktestConfig(initial_cash=payload.initial_cash, slippage_bps=slippage_bps, commission=commission, liquidate_at_end=payload.liquidate_at_end, timeframe=payload.timeframe)
        train_bars = int(validation_values.get("train_window", validation_values.get("train_bars", int(min(len(bars) for bars in series.values()) * Decimal(str(validation_values.get("train_fraction", "0.6")))))))
        results = run_walk_forward_sweep(series, parameters, config, train_bars, int(validation_values.get("test_window", 20)), int(validation_values.get("step_size", validation_values.get("test_window", 20)))) if validation_method == "walk_forward" else run_ema_sweep(series, parameters, config, test_fraction)
    else:
        parameters = rule_parameter_grid(payload.strategy_id, request_values)
        if len(parameters) > 100:
            raise ValueError("parameter grid may contain at most 100 combinations")
        if payload.strategy_id == "pairs-spread" and len(series) != 2:
            raise ValueError("pairs-spread requires exactly two symbols")
        config = BacktestConfig(initial_cash=payload.initial_cash, slippage_bps=slippage_bps, commission=commission, liquidate_at_end=payload.liquidate_at_end, timeframe=payload.timeframe)
        train_bars = int(validation_values.get("train_window", validation_values.get("train_bars", int(min(len(bars) for bars in series.values()) * Decimal(str(validation_values.get("train_fraction", "0.6")))))))
        results = run_walk_forward_sweep(series, parameters, config, train_bars, int(validation_values.get("test_window", 20)), int(validation_values.get("step_size", validation_values.get("test_window", 20)))) if validation_method == "walk_forward" else run_rule_based_sweep(series, parameters, config, test_fraction)
    training_by_parameters = {
        _configuration_key(item.parameters): item
        for item in results
        if not item.test
    }
    held_out = sorted(
        (item for item in results if item.test),
        key=lambda item: _ranking_score(item.backtest.metrics, payload),
        reverse=True,
    )
    payload_json = {"symbols": sorted(series), "bar_counts": {symbol: len(bars) for symbol, bars in series.items()}, "request": payload.model_dump(mode="json")}
    benchmark_symbol = payload.benchmark_symbol.upper() if payload.benchmark_symbol else None
    benchmark_metrics: dict[str, str] | None = None
    benchmark_curve: list[dict[str, str]] | None = None
    if benchmark_symbol and benchmark_symbol in benchmark_series and held_out:
        selected = held_out[0].backtest
        result_start = selected.metadata.get("start")
        result_end = selected.metadata.get("end")
        bars = tuple(
            bar
            for bar in benchmark_series[benchmark_symbol]
            if (not isinstance(result_start, datetime) or bar.timestamp >= result_start)
            and (not isinstance(result_end, datetime) or bar.timestamp <= result_end)
        )
        if not bars:
            raise ValueError("benchmark has no bars matching the held-out simulation window")
        initial_equity = held_out[0].backtest.equity_curve[0]
        benchmark_equity = [initial_equity, *(initial_equity * bar.close / bars[0].close for bar in bars)]
        benchmark_curve = [{"timestamp": bar.timestamp.isoformat(), "price": str(bar.close)} for bar in bars]
        benchmark_metrics = {
            key: str(value)
            for key, value in asdict(calculate_metrics(
                benchmark_equity,
                0,
                0,
                held_out[0].backtest.metrics.periods_per_year if held_out else 252,
                timeframe=payload.timeframe,
            )).items()
        }
    result_json = [
        serialize(item, training_by_parameters.get(_configuration_key(item.parameters)), benchmark_metrics, benchmark_curve)
        for item in held_out
    ]
    return payload_json, result_json, parameters


def _ranking_score(metrics: object, payload: SimulationRequest) -> Decimal:
    """Return a validated objective score for one candidate result.

    Args:
        metrics: Performance metrics returned by the backtest engine.
        payload: Request containing optimization constraints and objective.

    Returns:
        Objective score, or a very low score when constraints are violated.
    """
    trade_count = int(getattr(metrics, "trade_count"))
    max_drawdown = Decimal(str(getattr(metrics, "max_drawdown")))
    if trade_count < payload.optimization_min_trades or (payload.optimization_max_drawdown is not None and max_drawdown < payload.optimization_max_drawdown):
        return Decimal("-1E100")
    return Decimal(str(getattr(metrics, payload.optimization_objective)))


def _run_simulation_job(session_factory: object, record_id: str, payload_json: dict[str, object], dataset_path: str, credentials: object, user_id: str) -> None:
    """Run a queued simulation and persist lifecycle state and results.

    Args:
        session_factory: SQLAlchemy session factory used by the application.
        record_id: Simulation record being executed.
        payload_json: JSON-compatible request payload.
        dataset_path: Historical parquet archive path.
        credentials: User-scoped credential service.
        user_id: Owner of the simulation request.
    """
    now = datetime.now(UTC)
    with session_factory.begin() as session:  # type: ignore[union-attr]
        record = session.get(SimulationExperimentRecord, record_id)
        if record is None:
            return
        record.status, record.progress, record.started_at = "RUNNING", 5, now
    try:
        payload = SimulationRequest.model_validate(payload_json)
        alpaca_pair = None
        if payload.data_source == "alpaca":
            source = credentials.get(user_id, "alpaca_market_data_source") or "paper"  # type: ignore[attr-defined]
            preferred = "alpaca_live" if source == "live" else "alpaca_paper"
            fallback = "alpaca_paper" if preferred == "alpaca_live" else "alpaca_live"
            key = credentials.get(user_id, f"{preferred}_api_key") or credentials.get(user_id, f"{fallback}_api_key") or credentials.get(user_id, "alpaca_api_key")  # type: ignore[attr-defined]
            secret = credentials.get(user_id, f"{preferred}_secret_key") or credentials.get(user_id, f"{fallback}_secret_key") or credentials.get(user_id, "alpaca_secret_key")  # type: ignore[attr-defined]
            if not key or not secret:
                raise ValueError("Save an Alpaca market-data key and secret in Settings before running this simulation")
            alpaca_pair = (key, secret)
        payload_data, result_json, parameters = _execute_simulation(payload, dataset_path, alpaca_pair)
        with session_factory.begin() as session:  # type: ignore[union-attr]
            record = session.get(SimulationExperimentRecord, record_id)
            if record is not None:
                record.symbols_json = json.dumps(payload_data)
                record.parameters_json = json.dumps([serialize_parameters(item) for item in parameters])
                record.results_json = json.dumps(result_json, default=str)
                record.status, record.progress, record.finished_at = "SUCCEEDED", 100, datetime.now(UTC)
    except Exception as exc:
        with session_factory.begin() as session:  # type: ignore[union-attr]
            record = session.get(SimulationExperimentRecord, record_id)
            if record is not None:
                record.status, record.progress, record.error, record.finished_at = "FAILED", 100, str(exc), datetime.now(UTC)


@router.get("/{experiment_id}/reviews")
async def list_simulation_reviews(experiment_id: str, request: Request, user: AuthenticatedUser = Depends(current_user)) -> list[dict[str, object]]:
    """Return persisted AI reviews for an owned simulation."""
    with request.app.state.session_factory() as session:
        owned = session.scalar(select(SimulationExperimentRecord).where(SimulationExperimentRecord.id == experiment_id, SimulationExperimentRecord.user_id == user.id))
        if owned is None:
            raise HTTPException(status_code=404, detail="Simulation not found")
        records = session.scalars(select(SimulationReviewRecord).where(SimulationReviewRecord.simulation_id == experiment_id, SimulationReviewRecord.user_id == user.id)).all()
        return [{"variation_key": item.variation_key, "review_markdown": item.review_markdown, "provider": item.provider, "model": item.model, "updated_at": item.updated_at.isoformat()} for item in records]


@router.put("/{experiment_id}/reviews")
async def save_simulation_review(experiment_id: str, payload: SimulationReviewRequest, request: Request, user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    """Create or replace a persisted AI review for an owned simulation."""
    with request.app.state.session_factory.begin() as session:
        owned = session.scalar(select(SimulationExperimentRecord).where(SimulationExperimentRecord.id == experiment_id, SimulationExperimentRecord.user_id == user.id))
        if owned is None:
            raise HTTPException(status_code=404, detail="Simulation not found")
        record = session.scalar(select(SimulationReviewRecord).where(SimulationReviewRecord.simulation_id == experiment_id, SimulationReviewRecord.user_id == user.id, SimulationReviewRecord.variation_key == payload.variation_key))
        if record is None:
            record = SimulationReviewRecord(user_id=user.id, simulation_id=experiment_id, **payload.model_dump())
            session.add(record)
        else:
            record.review_markdown = payload.review_markdown
            record.provider = payload.provider
            record.model = payload.model
        session.flush()
        return {"variation_key": record.variation_key, "review_markdown": record.review_markdown, "provider": record.provider, "model": record.model, "updated_at": record.updated_at.isoformat()}


@router.post("/explain")
async def explain_simulation_variation(
    payload: SimulationExplanationRequest,
    request: Request,
    user: AuthenticatedUser = Depends(current_user),
) -> dict[str, str]:
    """Explain one simulation variation with the user's saved local model.

    Args:
        payload: Variation parameters and calculated metrics.
        request: FastAPI request containing settings and credentials.
        user: Authenticated user whose saved model settings are used.

    Returns:
        Plain-language explanation generated by the configured local model.

    Raises:
        HTTPException: If the provider/model is not configured or unavailable.
    """
    credentials = request.app.state.credentials
    provider = credentials.get(user.id, "research_provider")
    if provider not in {"ollama", "lm_studio"}:
        raise HTTPException(status_code=422, detail="Select Ollama or LM Studio in Settings before explaining results")
    model_name = credentials.get(user.id, "ollama_model" if provider == "ollama" else "lm_studio_model")
    if not model_name:
        model_name = credentials.get(user.id, "local_llm_model")
    if not model_name:
        raise HTTPException(status_code=422, detail=f"Save a {provider} model ID in Settings before explaining results")
    settings = request.app.state.settings
    saved_host = credentials.get(user.id, "local_llm_host")
    endpoint = saved_host if provider == "ollama" and saved_host else (settings.tradingagents_ollama_base_url if provider == "ollama" else settings.tradingagents_lm_studio_base_url)
    prompt = (
        "Explain this trading simulation variation in plain English for a careful user. "
        "Discuss what the parameters mean, held-out performance, train-versus-test differences, "
        "possible overfitting, and limitations. Begin with a clearly labeled 'Final verdict' about strategy quality: "
        "choose exactly one of 'Good candidate', 'Needs caution', or 'Not convincing', and briefly justify it "
        "using the metrics. This is a backtest-quality assessment, not a buy/sell recommendation. "
        f"Strategy: {payload.strategy_id}. Parameters: {json.dumps(payload.parameters, default=str)}. "
        f"Held-out metrics: {json.dumps(payload.metrics, default=str)}. "
        f"Training metrics: {json.dumps(payload.training_metrics or {}, default=str)}."
    )
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                f"{endpoint.rstrip('/')}/chat/completions",
                json={"model": model_name, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2},
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail=f"The local model returned HTTP {exc.response.status_code}; check the saved model ID and local model server") from exc
    except httpx.ConnectError as exc:
        raise HTTPException(status_code=503, detail="The local model server could not be reached; start it and verify the saved local endpoint") from exc
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="The configured local model returned an unexpected response") from exc
    return {"explanation": str(content).strip(), "provider": provider, "model": model_name}


@router.post("/ema", status_code=status.HTTP_202_ACCEPTED)
async def run_simulation(payload: SimulationRequest, request: Request, background_tasks: BackgroundTasks, user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    """Queue a deterministic historical simulation study.

    Args:
        payload: Strategy-specific simulation contract.
        request: FastAPI request containing settings and database state.
        background_tasks: FastAPI task runner for the simulation job.
        user: Authenticated owner of the saved simulation.

    Returns:
        Persisted queued job metadata for polling.
    """
    _validate_strategy(payload)
    settings = request.app.state.settings
    from pathlib import Path
    credentials = request.app.state.credentials
    if payload.data_source == "parquet" and (not settings.huggingface_market_data_path or not Path(settings.huggingface_market_data_path).is_file()):
        raise HTTPException(status_code=503, detail="Configure HUGGINGFACE_MARKET_DATA_PATH and ensure the parquet archive is mounted")
    if payload.data_source == "alpaca":
        source = credentials.get(user.id, "alpaca_market_data_source") or "paper"
        preferred = "alpaca_live" if source == "live" else "alpaca_paper"
        fallback = "alpaca_paper" if preferred == "alpaca_live" else "alpaca_live"
        key = credentials.get(user.id, f"{preferred}_api_key") or credentials.get(user.id, f"{fallback}_api_key") or credentials.get(user.id, "alpaca_api_key")
        secret = credentials.get(user.id, f"{preferred}_secret_key") or credentials.get(user.id, f"{fallback}_secret_key") or credentials.get(user.id, "alpaca_secret_key")
        if not (key and secret):
            raise HTTPException(status_code=503, detail="Save Alpaca credentials in Settings to use historical market data")
    simulation_name = payload.name.strip() if payload.name and payload.name.strip() else f"{payload.strategy_id} study {secrets.token_hex(3).upper()}"
    payload_json = payload.model_dump(mode="json")
    with request.app.state.session_factory.begin() as session:
        record = SimulationExperimentRecord(
            user_id=user.id, name=simulation_name, strategy_id=payload.strategy_id,
            symbols_json=json.dumps({"symbols": [symbol.upper() for symbol in payload.symbols], "request": payload_json}),
            parameters_json="[]", results_json="[]", dataset_path=str(settings.huggingface_market_data_path or "ALPACA_IEX"),
            request_json=json.dumps(payload_json), status="QUEUED", progress=0,
        )
        session.add(record)
        session.flush()
        experiment_id = record.id
    background_tasks.add_task(_run_simulation_job, request.app.state.session_factory, experiment_id, payload_json, str(settings.huggingface_market_data_path or "ALPACA_IEX"), credentials, user.id)
    return {"job_id": experiment_id, "simulation_id": experiment_id, "name": simulation_name, "strategy_id": payload.strategy_id, "status": "QUEUED", "progress": {"percent": 0, "stage": "Queued"}}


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
                SimulationExperimentRecord.started_at,
                SimulationExperimentRecord.finished_at,
                SimulationExperimentRecord.dataset_path,
                SimulationExperimentRecord.symbols_json,
                SimulationExperimentRecord.parameters_json,
                SimulationExperimentRecord.status,
                SimulationExperimentRecord.progress,
                SimulationExperimentRecord.error,
            )
            .where(SimulationExperimentRecord.user_id == user.id)
            .order_by(SimulationExperimentRecord.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        summaries = []
        for row in rows:
            experiment_id, name, strategy_id, created_at, started_at, finished_at, dataset_path, symbols_json, parameters_json, job_status, progress, error = row
            configuration = json.loads(symbols_json)
            run_request = configuration.get("request", {})
            summaries.append(
                {
                    "id": experiment_id,
                    "name": name,
                    "strategy_id": strategy_id,
                    "created_at": created_at,
                    "started_at": started_at,
                    "finished_at": finished_at,
                    "dataset_path": dataset_path,
                    "configuration_count": len(json.loads(parameters_json)),
                    "start_date": run_request.get("start_date"),
                    "end_date": run_request.get("end_date"),
                    "status": job_status,
                    "progress": {"percent": progress, "stage": job_status.title()},
                    "error": error,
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
            "status": row.status,
            "progress": row.progress,
            "error": row.error,
            "started_at": row.started_at,
            "finished_at": row.finished_at,
            "configuration": json.loads(row.symbols_json),
            "parameters": json.loads(row.parameters_json),
            "results": json.loads(row.results_json),
        }


@router.get("/jobs/{job_id}")
async def get_simulation_job(job_id: str, request: Request, user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    """Return a simulation job status and completed result when available.

    Args:
        job_id: Persisted simulation identifier used as the job identifier.
        request: FastAPI request containing the application session factory.
        user: Authenticated owner of the job.

    Returns:
        Job lifecycle status, progress, error, and optional completed result.
    """
    with request.app.state.session_factory() as session:
        row = session.scalar(select(SimulationExperimentRecord).where(SimulationExperimentRecord.id == job_id, SimulationExperimentRecord.user_id == user.id))
        if row is None:
            raise HTTPException(status_code=404, detail="Simulation job not found")
        result = None
        if row.status == "SUCCEEDED":
            result = {
                "id": row.id, "name": row.name, "strategy_id": row.strategy_id,
                "started_at": row.started_at, "finished_at": row.finished_at,
                "configuration": json.loads(row.symbols_json), "parameters": json.loads(row.parameters_json),
                "results": json.loads(row.results_json),
            }
        return {
            "job_id": row.id, "simulation_id": row.id, "name": row.name,
            "strategy_id": row.strategy_id, "status": row.status,
            "progress": {"percent": row.progress, "stage": row.status.title()},
            "started_at": row.started_at, "finished_at": row.finished_at,
            "error": row.error, "result": result,
        }


@router.delete("/{experiment_id}", status_code=204, response_model=None)
async def delete_simulation(experiment_id: str, request: Request, user: AuthenticatedUser = Depends(current_user)) -> None:
    with request.app.state.session_factory.begin() as session:
        row = session.scalar(select(SimulationExperimentRecord).where(SimulationExperimentRecord.id == experiment_id, SimulationExperimentRecord.user_id == user.id))
        if row is None:
            raise HTTPException(status_code=404, detail="Simulation not found")
        session.delete(row)
