"""Deterministic, simulation-only parameter sweeps over historical OHLCV data."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from itertools import product
from pathlib import Path
from collections.abc import Callable, Mapping, Sequence

from app.backtesting.engine import BacktestConfig, BacktestEngine, BacktestResult, RealizedTrade, Trade
from app.backtesting.metrics import calculate_metrics, periods_per_year_for_timeframe
from app.backtesting.walk_forward import walk_forward
from app.domain import Bar
from app.domain import Side
from app.strategies.contracts import OrderProposal, Strategy, StrategyContext
from app.strategies.examples import EmaTrendStrategy


@dataclass(frozen=True, slots=True)
class EmaParameters:
    fast_period: int
    slow_period: int
    quantity: Decimal = Decimal("1")


@dataclass(frozen=True, slots=True)
class RuleParameters:
    """Immutable, serializable configuration for a catalog rule strategy.

    Args:
        strategy_id: Catalog identifier for the rule strategy.
        values: Ordered parameter name/value pairs used to create the strategy.

    Returns:
        A stable configuration identity suitable for sweep results.
    """

    strategy_id: str
    values: tuple[tuple[str, int | Decimal], ...]

    def as_dict(self) -> dict[str, int | Decimal | str]:
        """Return the strategy identifier and parameters as a plain mapping.

        Returns:
            A copy of the canonical strategy-specific parameter mapping.
        """
        return {"strategy_id": self.strategy_id, **dict(self.values)}


@dataclass(frozen=True, slots=True)
class SweepResult:
    parameters: EmaParameters | RuleParameters
    backtest: BacktestResult
    test: bool


def ema_parameter_grid(
    fast_periods: Sequence[int], slow_periods: Sequence[int], quantity: Decimal = Decimal("1")
) -> tuple[EmaParameters, ...]:
    """Return validated, de-duplicated EMA combinations in stable order.

    Args:
        fast_periods: Candidate short EMA periods.
        slow_periods: Candidate long EMA periods.
        quantity: Positive quantity used by every configuration.

    Returns:
        Stable, de-duplicated fast/slow EMA configurations.

    Raises:
        ValueError: If no valid period pair exists or quantity is not positive.
    """
    result: list[EmaParameters] = []
    seen: set[tuple[int, int]] = set()
    for fast, slow in product(fast_periods, slow_periods):
        if fast <= 0 or slow <= fast:
            continue
        if (fast, slow) not in seen:
            result.append(EmaParameters(fast, slow, quantity))
            seen.add((fast, slow))
    if not result:
        raise ValueError("parameter grid contains no valid fast/slow EMA pairs")
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    return tuple(result)


def load_parquet_series(
    path: str | Path,
    symbols: Sequence[str],
    start: datetime | None = None,
    end: datetime | None = None,
    max_bars_per_symbol: int | None = None,
    timeframe: str = "intraday",
) -> dict[str, tuple[Bar, ...]]:
    """Read requested symbols and date range, optionally aggregated to daily bars.

    Args:
        path: Parquet archive location.
        symbols: Symbols to load.
        start: Inclusive UTC start timestamp.
        end: Exclusive UTC end timestamp.
        max_bars_per_symbol: Optional trailing bar limit.
        timeframe: ``intraday`` to preserve source bars or ``daily`` to aggregate.

    Returns:
        Chronological OHLCV bars grouped by symbol.
    """
    if timeframe not in {"intraday", "daily"}:
        raise ValueError("timeframe must be intraday or daily")
    try:
        import pyarrow.dataset as ds
    except ImportError as exc:
        raise RuntimeError("pyarrow is required to read parquet backtest data") from exc
    normalized = tuple(dict.fromkeys(symbol.upper().strip() for symbol in symbols if symbol.strip()))
    if not normalized:
        raise ValueError("at least one symbol is required")
    dataset = ds.dataset(Path(path), format="parquet")
    expression = ds.field("ticker").isin(list(normalized))
    if start is not None:
        expression = expression & (ds.field("timestamp") >= _utc(start))
    if end is not None:
        expression = expression & (ds.field("timestamp") < _utc(end))
    table = dataset.to_table(
        filter=expression,
        columns=["timestamp", "open", "high", "low", "close", "volume", "ticker"],
    )
    rows = sorted(table.to_pylist(), key=lambda row: (row["ticker"], row["timestamp"]))
    if timeframe == "daily":
        daily: dict[tuple[str, object], dict[str, object]] = {}
        for row in rows:
            key = (str(row["ticker"]).upper(), _utc(row["timestamp"]).date())
            if key not in daily:
                daily[key] = {**row, "timestamp": datetime.combine(key[1], datetime.min.time(), tzinfo=UTC)}
            else:
                item = daily[key]
                item["high"] = max(item["high"], row["high"])
                item["low"] = min(item["low"], row["low"])
                item["close"] = row["close"]
                item["volume"] = item["volume"] + row["volume"]
        rows = sorted(daily.values(), key=lambda row: (row["ticker"], row["timestamp"]))
    series: dict[str, list[Bar]] = {symbol: [] for symbol in normalized}
    for row in rows:
        symbol = str(row["ticker"]).upper()
        series.setdefault(symbol, []).append(
            Bar(symbol, _utc(row["timestamp"]), *(Decimal(str(row[name])) for name in ("open", "high", "low", "close")), int(row["volume"]), "PARQUET")
        )
    result = {
        symbol: tuple(bars[-max_bars_per_symbol:] if max_bars_per_symbol else bars)
        for symbol, bars in series.items()
        if bars
    }
    if not result:
        raise ValueError("no parquet bars matched the requested symbols and date range")
    return result


def run_ema_sweep(
    series: dict[str, Sequence[Bar]],
    parameters: Sequence[EmaParameters],
    config: BacktestConfig | None = None,
    test_fraction: Decimal = Decimal("0.3"),
) -> tuple[SweepResult, ...]:
    """Run each EMA configuration on train and held-out test bars.

    Ranking should use ``test=True`` rows. Train rows are returned for auditability,
    but are deliberately not used to select a winner by this function.
    """
    if not Decimal("0") < test_fraction < Decimal("1"):
        raise ValueError("test_fraction must be between 0 and 1")
    minimum = min(len(bars) for bars in series.values())
    split = minimum - int(Decimal(minimum) * test_fraction)
    if split <= 0 or split >= minimum:
        raise ValueError("series is too short for the requested test split")
    engine = BacktestEngine(config)
    output: list[SweepResult] = []
    for params in parameters:
        strategy = EmaTrendStrategy(params.fast_period, params.slow_period, params.quantity)
        train = {symbol: bars[:split] for symbol, bars in series.items()}
        test = {symbol: bars[split:] for symbol, bars in series.items()}
        # The training partition is used to explore the parameter combinations.
        # The test partition represents later, unseen market data and is kept
        # separate so it can show whether a combination generalizes beyond the
        # data that was used to choose it.
        #
        # Each combination is run on both partitions so callers can compare its
        # training and held-out performance. The test flag identifies which
        # result is safe to use when ranking combinations; selecting the winner
        # from the full history would favor a combination that overfits that
        # history and would no longer be an independent test.
        output.extend((SweepResult(params, engine.run(train, strategy), False),
                       SweepResult(params, engine.run(test, EmaTrendStrategy(params.fast_period, params.slow_period, params.quantity), train), True)))
    return tuple(output)


_RULE_PARAMETER_NAMES: dict[str, tuple[str, ...]] = {
    "sma-crossover": ("fast_period", "slow_period", "quantity"),
    "rsi-reversion": ("period", "oversold", "overbought", "quantity"),
    "macd-trend": ("fast_period", "slow_period", "signal_period", "quantity"),
    "bollinger-reversion": ("period", "deviation", "quantity"),
    "momentum": ("lookback", "threshold", "quantity"),
    "breakout": ("lookback", "quantity"),
    "volume-confirmed": ("lookback", "volume_multiplier", "quantity"),
    "atr-volatility": ("period", "risk_budget", "quantity"),
    "pairs-spread": ("lookback", "hedge_ratio", "entry_zscore", "exit_zscore", "quantity"),
}


def rule_parameter_grid(
    strategy_id: str,
    values: Mapping[str, object],
) -> tuple[RuleParameters, ...]:
    """Build a stable Cartesian parameter grid for one catalog rule strategy.

    Args:
        strategy_id: Rule-based catalog identifier.
        values: Canonical parameter values; each value may be scalar or a sequence.

    Returns:
        Validated configurations in first-seen Cartesian-product order.

    Raises:
        ValueError: If the strategy or any parameter value is invalid.
    """
    if strategy_id not in _RULE_PARAMETER_NAMES:
        raise ValueError(f"unsupported rule strategy: {strategy_id}")
    names = _RULE_PARAMETER_NAMES[strategy_id]
    unknown = set(values) - set(names)
    if unknown:
        raise ValueError(f"unsupported parameters for {strategy_id}: {', '.join(sorted(unknown))}")
    defaults: dict[str, int | Decimal] = {
        "fast_period": 5,
        "slow_period": 20,
        "signal_period": 9,
        "period": 14,
        "oversold": Decimal("30"),
        "overbought": Decimal("70"),
        "deviation": Decimal("2"),
        "lookback": 20,
        "threshold": Decimal("0.01"),
        "volume_multiplier": Decimal("1.5"),
        "risk_budget": Decimal("1"),
        "hedge_ratio": Decimal("1"),
        "entry_zscore": Decimal("2"),
        "exit_zscore": Decimal("0.5"),
        "quantity": Decimal("1"),
    }
    candidates: list[tuple[int | Decimal, ...]] = []
    for name in names:
        raw = values.get(name, defaults[name])
        sequence = raw if isinstance(raw, Sequence) and not isinstance(raw, str | bytes) else (raw,)
        if not sequence:
            raise ValueError(f"parameter '{name}' must contain at least one value")
        candidates.append(tuple(_parameter_value(name, item) for item in sequence))
    result = [RuleParameters(strategy_id, tuple(zip(names, combination, strict=True))) for combination in product(*candidates)]
    for item in result:
        if strategy_id != "pairs-spread":
            _build_rule_strategy(item)
        else:
            _validate_pair_parameters(item)
    return tuple(result)


def run_rule_based_sweep(
    series: dict[str, Sequence[Bar]],
    parameters: Sequence[RuleParameters],
    config: BacktestConfig | None = None,
    test_fraction: Decimal = Decimal("0.3"),
) -> tuple[SweepResult, ...]:
    """Run deterministic train and held-out simulations for catalog rules.

    Args:
        series: Chronological bars grouped by symbol.
        parameters: Validated rule-strategy configurations to evaluate.
        config: Optional simulation cash, slippage, and commission settings.
        test_fraction: Fraction of the tail reserved for held-out evaluation.

    Returns:
        One training and one held-out result per configuration.

    Raises:
        ValueError: If the series split or strategy configuration is invalid.
    """
    if not parameters:
        raise ValueError("at least one rule-strategy configuration is required")
    if not series or any(not bars for bars in series.values()):
        raise ValueError("series must contain at least one bar for every symbol")
    if not Decimal("0") < test_fraction < Decimal("1"):
        raise ValueError("test_fraction must be between 0 and 1")
    minimum = min(len(bars) for bars in series.values())
    split = minimum - int(Decimal(minimum) * test_fraction)
    if split <= 0 or split >= minimum:
        raise ValueError("series is too short for the requested test split")
    engine = BacktestEngine(config)
    output: list[SweepResult] = []
    for item in parameters:
        train = {symbol: bars[:split] for symbol, bars in series.items()}
        test = {symbol: bars[split:] for symbol, bars in series.items()}
        output.extend(
            (
                SweepResult(item, _run_configuration(train, item, engine), False),
                SweepResult(item, _run_configuration(test, item, engine, train), True),
            )
        )
    return tuple(output)


def run_walk_forward_sweep(
    series: dict[str, Sequence[Bar]],
    parameters: Sequence[EmaParameters | RuleParameters],
    config: BacktestConfig | None = None,
    train_bars: int = 100,
    test_bars: int = 20,
    step_size: int | None = None,
) -> tuple[SweepResult, ...]:
    """Evaluate each configuration across chronological walk-forward windows.

    Args:
        series: Chronological bars grouped by symbol.
        parameters: EMA or rule-strategy configurations to evaluate.
        config: Optional execution and metric settings.
        train_bars: Historical context size for each window.
        test_bars: Held-out bars traded in each window.
        step_size: Window advance, defaulting to the held-out width.

    Returns:
        One held-out aggregate result per configuration.

    Raises:
        ValueError: If the series or requested windows are invalid.
    """
    if not parameters:
        raise ValueError("at least one parameter configuration is required")
    engine = BacktestEngine(config)
    output: list[SweepResult] = []
    for item in parameters:
        def factory(training: dict[str, Sequence[Bar]], item: EmaParameters | RuleParameters = item) -> Strategy:
            if isinstance(item, EmaParameters):
                return EmaTrendStrategy(item.fast_period, item.slow_period, item.quantity)
            return _build_rule_strategy(item)

        windows = walk_forward(series, factory, train_bars, test_bars, engine=engine, step_size=step_size)
        if not windows:
            raise ValueError("series is too short for the requested walk-forward windows")
        first = windows[0].result
        equity = list(first.equity_curve)
        trades = list(first.trades)
        realized = list(first.realized_trades)
        for window in windows[1:]:
            equity.extend(window.result.equity_curve[1:])
            trades.extend(window.result.trades)
            realized.extend(window.result.realized_trades)
        periods = config.periods_per_year if config and config.periods_per_year else (config and periods_per_year_for_timeframe(config.timeframe) if config and config.timeframe != "auto" else 252)
        metrics = calculate_metrics(equity, 0, len(realized), periods or 252, timeframe=config.timeframe if config and config.timeframe != "auto" else None, realized_trades=realized)
        aggregate = BacktestResult(
            tuple(equity),
            tuple(trades),
            metrics,
            tuple(realized),
            {
                "validation": "walk_forward",
                "windows": len(windows),
                "start": windows[0].test_start,
                "end": windows[-1].test_end,
                "timeframe": config.timeframe if config else "auto",
                "periods_per_year": periods,
            },
        )
        output.append(SweepResult(item, aggregate, True))
    return tuple(output)


def _parameter_value(name: str, value: object) -> int | Decimal:
    """Convert one request parameter to its deterministic numeric representation.

    Args:
        name: Canonical parameter name.
        value: Pydantic-decoded scalar value.

    Returns:
        An integer period or a Decimal value for all other parameters.

    Raises:
        ValueError: If the value is not numeric or is non-finite.
    """
    try:
        converted: int | Decimal = int(value) if name in {"fast_period", "slow_period", "signal_period", "period", "lookback"} else Decimal(str(value))
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise ValueError(f"parameter '{name}' must be numeric") from exc
    if isinstance(converted, Decimal) and not converted.is_finite():
        raise ValueError(f"parameter '{name}' must be finite")
    return converted


class _RuleStrategy:
    """Deterministic single-symbol strategy adapter for catalog rules."""

    def __init__(self, parameters: RuleParameters) -> None:
        """Store one validated rule configuration.

        Args:
            parameters: Validated strategy identifier and parameter values.
        """
        self.parameters = parameters
        self.strategy_id = parameters.strategy_id
        self.values = dict(parameters.values)

    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        """Propose a simulated order using only completed bars in context.

        Args:
            context: Symbol and completed historical bars supplied by the engine.

        Returns:
            A deterministic order proposal, or None while the strategy is warming up.
        """
        bars = context.bars
        closes = [bar.close for bar in bars]
        quantity = self.values.get("quantity", Decimal("1"))
        assert isinstance(quantity, Decimal)
        if self.strategy_id == "sma-crossover":
            fast = _sma(closes, self.values["fast_period"])
            slow = _sma(closes, self.values["slow_period"])
            if fast is None or slow is None or fast == slow:
                return None
            return _proposal(context, Side.BUY if fast > slow else Side.SELL, quantity, "SMA relationship", self.strategy_id)
        if self.strategy_id == "rsi-reversion":
            value = _rsi(closes, self.values["period"])
            if value is None:
                return None
            oversold, overbought = self.values["oversold"], self.values["overbought"]
            assert isinstance(oversold, Decimal) and isinstance(overbought, Decimal)
            if value <= oversold:
                return _proposal(context, Side.BUY, quantity, f"RSI {value}", self.strategy_id)
            if value >= overbought:
                return _proposal(context, Side.SELL, quantity, f"RSI {value}", self.strategy_id)
            return None
        if self.strategy_id == "macd-trend":
            difference = _macd_series(closes, self.values["fast_period"], self.values["slow_period"])
            signal_period = self.values["signal_period"]
            assert isinstance(signal_period, int)
            if len(difference) < signal_period:
                return None
            signal = _ema_values(difference, signal_period)[-1]
            current = difference[-1]
            if current == signal:
                return None
            return _proposal(context, Side.BUY if current > signal else Side.SELL, quantity, "MACD relationship", self.strategy_id)
        if self.strategy_id == "bollinger-reversion":
            period, deviation = self.values["period"], self.values["deviation"]
            assert isinstance(period, int) and isinstance(deviation, Decimal)
            band = _window(closes, period)
            if band is None:
                return None
            mean, spread = band
            if closes[-1] < mean - deviation * spread:
                return _proposal(context, Side.BUY, quantity, "below lower Bollinger band", self.strategy_id)
            if closes[-1] > mean + deviation * spread:
                return _proposal(context, Side.SELL, quantity, "above upper Bollinger band", self.strategy_id)
            return None
        lookback = self.values.get("lookback")
        if self.strategy_id == "momentum":
            assert isinstance(lookback, int)
            if len(closes) <= lookback:
                return None
            change = closes[-1] / closes[-lookback - 1] - Decimal("1")
            threshold = self.values["threshold"]
            assert isinstance(threshold, Decimal)
            if change > threshold:
                return _proposal(context, Side.BUY, quantity, f"momentum {change}", self.strategy_id)
            if change < -threshold:
                return _proposal(context, Side.SELL, quantity, f"momentum {change}", self.strategy_id)
            return None
        if self.strategy_id == "breakout":
            assert isinstance(lookback, int)
            if len(bars) <= lookback:
                return None
            window = bars[-lookback - 1:-1]
            if closes[-1] > max(bar.high for bar in window):
                return _proposal(context, Side.BUY, quantity, "upper range breakout", self.strategy_id)
            if closes[-1] < min(bar.low for bar in window):
                return _proposal(context, Side.SELL, quantity, "lower range breakout", self.strategy_id)
            return None
        if self.strategy_id == "volume-confirmed":
            assert isinstance(lookback, int)
            if len(bars) <= lookback:
                return None
            prior = bars[-lookback - 1:-1]
            average_volume = Decimal(sum(bar.volume for bar in prior)) / Decimal(len(prior))
            multiplier = self.values["volume_multiplier"]
            assert isinstance(multiplier, Decimal)
            if bars[-1].volume <= average_volume * multiplier:
                return None
            if closes[-1] > closes[-2]:
                return _proposal(context, Side.BUY, quantity, "up move confirmed by volume", self.strategy_id)
            if closes[-1] < closes[-2]:
                return _proposal(context, Side.SELL, quantity, "down move confirmed by volume", self.strategy_id)
            return None
        if self.strategy_id == "atr-volatility":
            period = self.values["period"]
            assert isinstance(period, int)
            atr_value = _atr(bars, period)
            if atr_value is None or atr_value <= 0 or len(closes) < 2:
                return None
            risk_budget = self.values["risk_budget"]
            assert isinstance(risk_budget, Decimal)
            sized_quantity = quantity * risk_budget / atr_value
            if closes[-1] > closes[-2]:
                return _proposal(context, Side.BUY, sized_quantity, "up move sized by ATR", self.strategy_id)
            if closes[-1] < closes[-2]:
                return _proposal(context, Side.SELL, sized_quantity, "down move sized by ATR", self.strategy_id)
        return None


def _build_rule_strategy(parameters: RuleParameters) -> _RuleStrategy:
    """Validate and construct a single-symbol rule strategy adapter.

    Args:
        parameters: Candidate strategy configuration.

    Returns:
        A deterministic strategy adapter.

    Raises:
        ValueError: If the configuration violates the strategy contract.
    """
    values = dict(parameters.values)
    for name, value in values.items():
        if name in {"fast_period", "slow_period", "signal_period", "period", "lookback"} and (not isinstance(value, int) or value <= 0):
            raise ValueError(f"{name} must be a positive integer")
        if name not in {"fast_period", "slow_period", "signal_period", "period", "lookback"} and (not isinstance(value, Decimal) or value <= 0):
            raise ValueError(f"{name} must be a positive Decimal")
    if parameters.strategy_id in {"sma-crossover", "macd-trend"} and values["slow_period"] <= values["fast_period"]:
        raise ValueError("slow_period must be greater than fast_period")
    if parameters.strategy_id == "rsi-reversion" and not values["oversold"] < values["overbought"] < Decimal("100"):
        raise ValueError("RSI thresholds must be ordered below 100")
    if parameters.strategy_id == "pairs-spread":
        raise ValueError("pairs-spread requires the multi-symbol backtest path")
    if parameters.strategy_id == "bollinger-reversion" and values["period"] <= 1:
        raise ValueError("Bollinger period must be greater than 1")
    return _RuleStrategy(parameters)


def _validate_pair_parameters(parameters: RuleParameters) -> None:
    """Validate the pair-specific numeric and z-score relationships.

    Args:
        parameters: Pair strategy configuration to validate.
    """
    values = dict(parameters.values)
    for name in ("hedge_ratio", "entry_zscore", "exit_zscore", "quantity"):
        if not isinstance(values[name], Decimal) or values[name] <= 0:
            raise ValueError(f"{name} must be a positive Decimal")
    if values["exit_zscore"] >= values["entry_zscore"]:
        raise ValueError("exit_zscore must be less than entry_zscore")
    if not isinstance(values["lookback"], int) or values["lookback"] <= 1:
        raise ValueError("lookback must be greater than 1")


def _run_configuration(series: dict[str, Sequence[Bar]], parameters: RuleParameters, engine: BacktestEngine, context_series: dict[str, Sequence[Bar]] | None = None) -> BacktestResult:
    """Run one configuration through the appropriate deterministic executor.

    Args:
        series: Chronological bars grouped by symbol.
        parameters: Rule-strategy configuration.
        engine: Backtest engine carrying simulation settings.
        context_series: Optional earlier bars used only for indicator warmup.

    Returns:
        The simulated equity, trades, and performance metrics.
    """
    if parameters.strategy_id == "pairs-spread":
        return _run_pairs_backtest(series, parameters, engine.config)
    return engine.run(series, _build_rule_strategy(parameters), context_series)


def _proposal(context: StrategyContext, side: Side, quantity: Decimal, reason: str, strategy_id: str) -> OrderProposal:
    """Create a strategy proposal without broker or HTTP dependencies.

    Args:
        context: Current symbol context.
        side: Proposed order side.
        quantity: Positive Decimal quantity.
        reason: Human-readable deterministic signal reason.
        strategy_id: Catalog strategy identifier.

    Returns:
        A domain order proposal.
    """
    return OrderProposal(context.symbol, side, quantity, reason, strategy_id)


def _sma(values: Sequence[Decimal], period: int) -> Decimal | None:
    """Calculate a Decimal simple moving average over the latest values.

    Args:
        values: Chronological Decimal values.
        period: Number of values in the moving window.

    Returns:
        The moving average, or None until the window is full.
    """
    if len(values) < period:
        return None
    return sum(values[-period:], Decimal("0")) / Decimal(period)


def _ema_values(values: Sequence[Decimal], period: int) -> list[Decimal]:
    """Calculate a Decimal EMA sequence once its initial window is available.

    Args:
        values: Chronological Decimal values.
        period: EMA window length.

    Returns:
        EMA values aligned to the first complete window.
    """
    if len(values) < period:
        return []
    result = sum(values[:period], Decimal("0")) / Decimal(period)
    output = [result]
    alpha = Decimal("2") / Decimal(period + 1)
    for value in values[period:]:
        result = (value - result) * alpha + result
        output.append(result)
    return output


def _rsi(values: Sequence[Decimal], period: int) -> Decimal | None:
    """Calculate a Wilder-style Decimal RSI.

    Args:
        values: Chronological closing prices.
        period: RSI lookback period.

    Returns:
        RSI from 0 through 100, or None until enough closes exist.
    """
    if period <= 0 or len(values) <= period:
        return None
    gains = [max(values[index] - values[index - 1], Decimal("0")) for index in range(1, len(values))]
    losses = [max(values[index - 1] - values[index], Decimal("0")) for index in range(1, len(values))]
    average_gain = sum(gains[:period], Decimal("0")) / Decimal(period)
    average_loss = sum(losses[:period], Decimal("0")) / Decimal(period)
    for gain, loss in zip(gains[period:], losses[period:], strict=True):
        average_gain = (average_gain * Decimal(period - 1) + gain) / Decimal(period)
        average_loss = (average_loss * Decimal(period - 1) + loss) / Decimal(period)
    if average_loss == 0:
        return Decimal("100")
    return Decimal("100") - Decimal("100") / (Decimal("1") + average_gain / average_loss)


def _macd_series(values: Sequence[Decimal], fast_period: int, slow_period: int) -> list[Decimal]:
    """Calculate MACD differences from fast and slow Decimal EMAs.

    Args:
        values: Chronological closing prices.
        fast_period: Short EMA period.
        slow_period: Long EMA period.

    Returns:
        MACD difference values aligned from the first slow EMA.
    """
    if len(values) < slow_period:
        return []
    result: list[Decimal] = []
    for index in range(slow_period - 1, len(values)):
        fast = _ema_values(values[: index + 1], fast_period)
        slow = _ema_values(values[: index + 1], slow_period)
        if fast and slow:
            result.append(fast[-1] - slow[-1])
    return result


def _window(values: Sequence[Decimal], period: int) -> tuple[Decimal, Decimal] | None:
    """Return the latest Decimal mean and population standard deviation.

    Args:
        values: Chronological values.
        period: Window length.

    Returns:
        Mean and standard deviation, or None until the window is full.
    """
    if period <= 0 or len(values) < period:
        return None
    window = values[-period:]
    mean = sum(window, Decimal("0")) / Decimal(period)
    variance = sum((value - mean) ** 2 for value in window) / Decimal(period)
    return mean, variance.sqrt()


def _atr(bars: Sequence[Bar], period: int) -> Decimal | None:
    """Calculate average true range from Decimal OHLCV bars.

    Args:
        bars: Chronological bars.
        period: ATR lookback period.

    Returns:
        Average true range, or None until enough bars exist.
    """
    if period <= 0 or len(bars) <= period:
        return None
    true_ranges: list[Decimal] = []
    for index, bar in enumerate(bars):
        previous_close = bars[index - 1].close if index else bar.close
        true_ranges.append(max(bar.high - bar.low, abs(bar.high - previous_close), abs(bar.low - previous_close)))
    return sum(true_ranges[-period:], Decimal("0")) / Decimal(period)


def _run_pairs_backtest(
    series: dict[str, Sequence[Bar]],
    parameters: RuleParameters,
    config: BacktestConfig,
) -> BacktestResult:
    """Run a deterministic, long/short two-symbol spread simulation.

    Args:
        series: Exactly two chronological symbol series.
        parameters: Pair lookback, hedge ratio, z-score, and quantity settings.
        config: Simulation cash, slippage, and commission settings.

    Returns:
        Pair equity curve, filled leg trades, and calculated metrics.

    Raises:
        ValueError: If the request does not contain exactly two symbols.
    """
    if len(series) != 2:
        raise ValueError("pairs-spread requires exactly two symbols")
    first, second = tuple(series)
    first_by_time = {bar.timestamp: bar for bar in series[first]}
    second_by_time = {bar.timestamp: bar for bar in series[second]}
    points = sorted(set(first_by_time) & set(second_by_time))
    values = dict(parameters.values)
    lookback, hedge_ratio = values["lookback"], values["hedge_ratio"]
    entry, exit_zscore, quantity = values["entry_zscore"], values["exit_zscore"], values["quantity"]
    assert isinstance(lookback, int) and isinstance(hedge_ratio, Decimal)
    assert isinstance(entry, Decimal) and isinstance(exit_zscore, Decimal) and isinstance(quantity, Decimal)
    periods = config.periods_per_year or (periods_per_year_for_timeframe(config.timeframe) if config.timeframe != "auto" else 252)
    if len(points) <= lookback:
        initial = (config.initial_cash,)
        return BacktestResult(initial, (), calculate_metrics(initial, 0, 0, periods, timeframe=None if config.timeframe == "auto" else config.timeframe), metadata={"symbols": (first, second), "benchmark_compatible": True})
    cash = config.initial_cash
    positions = {first: Decimal("0"), second: Decimal("0")}
    equity = [cash]
    trades: list[Trade] = []
    realized: list[RealizedTrade] = []
    open_legs: dict[str, tuple[Decimal, Decimal, Decimal, object]] = {}
    spreads = [first_by_time[point].close - hedge_ratio * second_by_time[point].close for point in points]
    for index in range(lookback, len(points)):
        window = spreads[index - lookback:index]
        mean = sum(window, Decimal("0")) / Decimal(lookback)
        deviation = (sum((value - mean) ** 2 for value in window) / Decimal(lookback)).sqrt()
        zscore = Decimal("0") if deviation == 0 else (spreads[index - 1] - mean) / deviation
        first_bar, second_bar = first_by_time[points[index]], second_by_time[points[index]]
        legs = ((first, quantity * (Decimal("-1") if zscore > 0 else Decimal("1"))), (second, quantity * hedge_ratio * (Decimal("1") if zscore > 0 else Decimal("-1"))))
        if not open_legs and abs(zscore) >= entry:
            for symbol, signed_quantity in legs:
                bar = first_bar if symbol == first else second_bar
                cash, price, fee = _pair_order(cash, trades, bar, signed_quantity, config, "spread entry")
                positions[symbol] = signed_quantity
                open_legs[symbol] = (signed_quantity, price, fee, bar.timestamp)
        elif open_legs and abs(zscore) <= exit_zscore:
            cash, exit_legs = _close_pair(cash, trades, first_bar, second_bar, positions, config, "spread exit")
            realized.append(_pair_realized(open_legs, exit_legs, points[index], "spread exit", False))
            open_legs.clear()
            positions[first] = positions[second] = Decimal("0")
        marked = cash + positions[first] * first_bar.close + positions[second] * second_bar.close
        equity.append(marked)
    if open_legs and config.liquidate_at_end:
        final_first, final_second = first_by_time[points[-1]], second_by_time[points[-1]]
        cash, exit_legs = _close_pair(cash, trades, final_first, final_second, positions, config, "end liquidation", True)
        realized.append(_pair_realized(open_legs, exit_legs, points[-1], "end liquidation", True))
        equity.append(cash)
    metrics = calculate_metrics(equity, 0, len(realized), periods, timeframe=None if config.timeframe == "auto" else config.timeframe, realized_trades=realized)
    metadata = {"symbols": (first, second), "timeframe": config.timeframe, "periods_per_year": periods, "liquidated_at_end": bool(realized and realized[-1].forced_exit), "benchmark_compatible": True}
    return BacktestResult(tuple(equity), tuple(trades), metrics, tuple(realized), metadata)


def _pair_order(
    cash: Decimal,
    trades: list[Trade],
    bar: Bar,
    signed_quantity: Decimal,
    config: BacktestConfig,
    reason: str,
    reference_price: Decimal | None = None,
) -> tuple[Decimal, Decimal, Decimal]:
    """Apply one simulated pair leg at the next bar open.

    Args:
        cash: Current simulated cash balance.
        trades: Mutable trade output list.
        bar: Current fill bar.
        signed_quantity: Positive buy or negative sell quantity.
        config: Slippage and commission settings.
        reason: Pair signal reason.
        reference_price: Optional close price used for forced liquidation.

    Returns:
        Cash balance, effective fill price, and allocated fill fee.
    """
    if signed_quantity == 0:
        return cash, Decimal("0"), Decimal("0")
    side = Side.BUY if signed_quantity > 0 else Side.SELL
    quantity = abs(signed_quantity)
    slip = (config.slippage_bps + config.spread_bps / Decimal("2")) / Decimal("10000")
    base = reference_price if reference_price is not None else bar.open
    price = base * (Decimal("1") + slip if side is Side.BUY else Decimal("1") - slip)
    notional = quantity * price
    fee = max(config.commission + notional * config.commission_bps / Decimal("10000") + quantity * config.commission_per_unit, config.minimum_commission)
    trades.append(Trade(bar.symbol, side, quantity, price, bar.timestamp, reason))
    return cash - signed_quantity * price - fee, price, fee


def _close_pair(
    cash: Decimal,
    trades: list[Trade],
    first_bar: Bar,
    second_bar: Bar,
    positions: dict[str, Decimal],
    config: BacktestConfig,
    reason: str,
    forced: bool = False,
) -> tuple[Decimal, dict[str, tuple[Decimal, Decimal, object]]]:
    """Close both pair legs and return their effective exits and costs.

    Args:
        cash: Current pair cash balance.
        trades: Mutable execution output list.
        first_bar: Current bar for the first symbol.
        second_bar: Current bar for the second symbol.
        positions: Signed pair quantities to close.
        config: Simulation cost settings.
        reason: Exit or liquidation reason.
        forced: Whether the close occurs at final bar closes.

    Returns:
        Updated cash and exit details keyed by symbol.
    """
    exits: dict[str, tuple[Decimal, Decimal, object]] = {}
    for bar in (first_bar, second_bar):
        signed_quantity = -positions[bar.symbol]
        cash, price, fee = _pair_order(cash, trades, bar, signed_quantity, config, reason, bar.close if forced else None)
        exits[bar.symbol] = (price, fee, bar.timestamp)
    return cash, exits


def _pair_realized(
    entries: dict[str, tuple[Decimal, Decimal, Decimal, object]],
    exits: dict[str, tuple[Decimal, Decimal, object]],
    exit_timestamp: object,
    reason: str,
    forced: bool,
) -> RealizedTrade:
    """Aggregate two entry/exit legs into one realized pair round trip.

    Args:
        entries: Signed quantity, entry price, fee, and timestamp by symbol.
        exits: Exit price, fee, and timestamp by symbol.
        exit_timestamp: Common round-trip close timestamp.
        reason: Signal or liquidation reason.
        forced: Whether the round trip was force-liquidated.

    Returns:
        One realized trade with combined pair P&L and costs.
    """
    entry_value = Decimal("0")
    exit_value = Decimal("0")
    gross = Decimal("0")
    costs = Decimal("0")
    symbols = tuple(entries)
    entry_timestamp = next(iter(entries.values()))[3]
    for symbol, (signed_quantity, entry_price, entry_fee, _) in entries.items():
        exit_price, exit_fee, _ = exits[symbol]
        entry_value += abs(signed_quantity) * entry_price
        exit_value += abs(signed_quantity) * exit_price
        gross += signed_quantity * (exit_price - entry_price)
        costs += entry_fee + exit_fee
    net = gross - costs
    return RealizedTrade(symbols, entry_timestamp, exit_timestamp, entry_value, exit_value, gross, costs, net, net / entry_value if entry_value else Decimal("0"), forced, reason)


@dataclass(frozen=True, slots=True)
class WalkForwardWindow:
    """One chronological train/test validation window."""

    training_start: object
    training_end: object
    test_start: object
    test_end: object
    result: BacktestResult


def walk_forward_validate(
    series: dict[str, Sequence[Bar]],
    strategy_factory: Callable[[dict[str, Sequence[Bar]]], object],
    train_bars: int,
    test_bars: int,
    engine: BacktestEngine | None = None,
    step_bars: int | None = None,
    expanding: bool = True,
) -> tuple[WalkForwardWindow, ...]:
    """Run leakage-safe rolling or expanding walk-forward validation.

    Args:
        series: Chronological bars grouped by symbol.
        strategy_factory: Builds a strategy using training bars only.
        train_bars: Number of bars in each training partition.
        test_bars: Number of later bars in each test partition.
        engine: Optional engine used for every test window.
        step_bars: Window advance; defaults to the test width.
        expanding: Keep all prior observations when true, otherwise roll training.

    Returns:
        Non-overlapping chronological validation windows with test-only results.

    Raises:
        ValueError: If inputs are empty, invalid, or cannot form a complete window.
    """
    if train_bars <= 0 or test_bars <= 0 or (step_bars is not None and step_bars <= 0):
        raise ValueError("train_bars, test_bars, and step_bars must be positive")
    if not series or any(not bars for bars in series.values()):
        raise ValueError("series must contain at least one non-empty symbol series")
    step = step_bars or test_bars
    minimum = min(len(bars) for bars in series.values())
    if minimum < train_bars + test_bars:
        raise ValueError("series is too short for one walk-forward window")
    runner = engine or BacktestEngine()
    windows: list[WalkForwardWindow] = []
    start = 0
    while start + train_bars + test_bars <= minimum:
        train_start = 0 if expanding else start
        train_end = start + train_bars
        test_end = train_end + test_bars
        training = {symbol: bars[train_start:train_end] for symbol, bars in series.items()}
        testing = {symbol: bars[train_end:test_end] for symbol, bars in series.items()}
        result = runner.run(testing, strategy_factory(training), training)
        first = next(iter(testing.values()))
        metadata = {**result.metadata, "validation": "walk_forward", "window_start": start, "training_bars": train_bars, "test_bars": test_bars}
        result = BacktestResult(result.equity_curve, result.trades, result.metrics, result.realized_trades, metadata)
        windows.append(WalkForwardWindow(training[next(iter(training))][0].timestamp, training[next(iter(training))][-1].timestamp, first[0].timestamp, first[-1].timestamp, result))
        start += step
    return tuple(windows)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
