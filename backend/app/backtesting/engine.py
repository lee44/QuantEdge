from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import cast

from app.backtesting.data import validate_series
from app.backtesting.metrics import PerformanceMetrics, calculate_metrics, periods_per_year_for_timeframe
from app.domain import Bar, Side
from app.strategies.contracts import Strategy, StrategyContext


_BPS = Decimal("10000")


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """Configuration for a deterministic historical backtest.

    Args:
        initial_cash: Starting cash balance in the account currency.
        slippage_bps: One-way execution slippage in basis points.
        commission: Legacy fixed commission charged for every filled order.
        warmup_bars: Completed bars required before a strategy may signal.
        commission_bps: Proportional commission charged on filled notional.
        spread_bps: Full bid/ask spread charged as half-spread per fill.
        commission_per_unit: Variable commission charged per filled unit.
        minimum_commission: Minimum commission for each filled order.
        borrow_rate_annualized: Annualized borrow rate for short positions.
        timeframe: Bar timeframe used to annualize metrics. ``auto`` infers it.
        periods_per_year: Explicit annualization factor, overriding timeframe.
        liquidate_at_end: Whether open positions are closed at the final close.

    Raises:
        ValueError: If a monetary, rate, or sizing setting is invalid.
    """

    initial_cash: Decimal = Decimal("100000")
    slippage_bps: Decimal = Decimal("0")
    commission: Decimal = Decimal("0")
    warmup_bars: int = 1
    commission_bps: Decimal = Decimal("0")
    spread_bps: Decimal = Decimal("0")
    commission_per_unit: Decimal = Decimal("0")
    minimum_commission: Decimal = Decimal("0")
    borrow_rate_annualized: Decimal = Decimal("0")
    timeframe: str = "auto"
    periods_per_year: int | None = None
    liquidate_at_end: bool = True

    def __post_init__(self) -> None:
        """Validate configuration before a simulation can mutate account state."""
        non_negative = (
            self.slippage_bps,
            self.commission,
            self.commission_bps,
            self.spread_bps,
            self.commission_per_unit,
            self.minimum_commission,
            self.borrow_rate_annualized,
        )
        if self.initial_cash <= 0:
            raise ValueError("initial_cash must be positive")
        if self.warmup_bars < 0:
            raise ValueError("warmup_bars must not be negative")
        if any(value < 0 for value in non_negative):
            raise ValueError("cost and borrow settings must not be negative")
        if self.periods_per_year is not None and self.periods_per_year <= 0:
            raise ValueError("periods_per_year must be positive")
        if self.timeframe != "auto":
            periods_per_year_for_timeframe(self.timeframe)


@dataclass(frozen=True, slots=True)
class Trade:
    """One simulated execution leg.

    Args:
        symbol: Instrument traded by the execution.
        side: Buy or sell direction.
        quantity: Positive filled quantity.
        price: Effective fill price after slippage and spread.
        timestamp: Timestamp of the bar used for the fill.
        reason: Strategy or liquidation reason for the fill.
    """

    symbol: str
    side: Side
    quantity: Decimal
    price: Decimal
    timestamp: object
    reason: str


@dataclass(frozen=True, slots=True)
class RealizedTrade:
    """A completed round trip, distinct from its execution legs.

    Args:
        symbols: Symbols included in the round trip; pairs contain two.
        entry_timestamp: Timestamp at which the position was opened.
        exit_timestamp: Timestamp at which it was closed.
        entry_value: Gross entry notional across all legs.
        exit_value: Gross exit notional across all legs.
        gross_pnl: P&L before commissions and other explicit costs.
        costs: Total entry and exit costs allocated to this round trip.
        net_pnl: Gross P&L less all allocated costs.
        return_pct: Net P&L divided by gross entry notional.
        forced_exit: Whether the round trip was closed by end liquidation.
        reason: Signal or liquidation reason that closed the round trip.
    """

    symbols: tuple[str, ...]
    entry_timestamp: object
    exit_timestamp: object
    entry_value: Decimal
    exit_value: Decimal
    gross_pnl: Decimal
    costs: Decimal
    net_pnl: Decimal
    return_pct: Decimal
    forced_exit: bool
    reason: str


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """Backtest output with execution, realized, and comparison metadata.

    Args:
        equity_curve: Account equity after the initial balance and each mark.
        trades: Filled execution legs in chronological order.
        metrics: Timeframe-aware performance and risk metrics.
        realized_trades: Completed round trips used for win accounting.
        metadata: JSON-friendly run metadata used by reports and benchmarks.
    """

    equity_curve: tuple[Decimal, ...]
    trades: tuple[Trade, ...]
    metrics: PerformanceMetrics
    realized_trades: tuple[RealizedTrade, ...] = ()
    metadata: Mapping[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class _OpenLot:
    """FIFO lot used to match a sell execution to its buy execution."""

    quantity: Decimal
    price: Decimal
    entry_cost: Decimal
    timestamp: object
    reason: str


@dataclass(frozen=True, slots=True)
class _FillCost:
    """Internal effective fill and fee calculation."""

    price: Decimal
    fee: Decimal
    total_cash: Decimal


class BacktestEngine:
    """Execute strategy proposals against deterministic historical bars."""

    def __init__(self, config: BacktestConfig | None = None) -> None:
        """Create an engine with validated simulation settings.

        Args:
            config: Optional cost, timing, and account configuration.
        """
        self.config = config or BacktestConfig()

    def run(
        self,
        series: dict[str, Sequence[Bar]],
        strategy: Strategy,
        context_series: dict[str, Sequence[Bar]] | None = None,
    ) -> BacktestResult:
        """Run a strategy using completed-bar signals and next-bar fills.

        Args:
            series: Chronological bars that may be traded.
            strategy: Domain strategy that proposes orders without broker access.
            context_series: Optional earlier bars supplied only as indicator context.

        Returns:
            Executions, realized round trips, equity curve, and performance metrics.

        Raises:
            ValueError: If the series or walk-forward context is invalid.
        """
        data = validate_series(cast(dict[str, Iterable[Bar]], series))
        context = self._validate_context(data, context_series)
        timeline = sorted({bar.timestamp for bars in data.values() for bar in bars})
        by_symbol = {symbol: {bar.timestamp: bar for bar in bars} for symbol, bars in data.items()}
        # Histories advance incrementally so each bar is visited once per symbol
        # instead of rebuilding the complete prefix during every timeline step.
        histories = {symbol: list(context[symbol]) for symbol in data}
        cash = self.config.initial_cash
        positions = {symbol: Decimal("0") for symbol in data}
        lots: dict[str, list[_OpenLot]] = {symbol: [] for symbol in data}
        equity = [cash]
        trades: list[Trade] = []
        realized: list[RealizedTrade] = []
        previous_mark: datetime | None = None

        for point in timeline:
            for symbol in data:
                current = by_symbol[symbol].get(point)
                if current is None:
                    continue
                history = histories[symbol]
                if len(history) < self.config.warmup_bars:
                    history.append(current)
                    continue
                proposal = strategy.evaluate(StrategyContext(symbol, history))
                if proposal is None or proposal.quantity <= 0 or proposal.symbol.upper() != symbol:
                    history.append(current)
                    continue
                if proposal.side is Side.BUY:
                    fill = self._fill_cost(current, proposal.side, proposal.quantity)
                    if fill.total_cash <= cash:
                        cash -= fill.total_cash
                        positions[symbol] += proposal.quantity
                        lots[symbol].append(
                            _OpenLot(proposal.quantity, fill.price, fill.fee, current.timestamp, proposal.reason)
                        )
                        trades.append(Trade(symbol, proposal.side, proposal.quantity, fill.price, current.timestamp, proposal.reason))
                elif positions[symbol] >= proposal.quantity:
                    fill = self._fill_cost(current, proposal.side, proposal.quantity)
                    cash += proposal.quantity * fill.price - fill.fee
                    positions[symbol] -= proposal.quantity
                    trades.append(Trade(symbol, proposal.side, proposal.quantity, fill.price, current.timestamp, proposal.reason))
                    realized.extend(
                        self._close_lots(
                            symbol,
                            lots[symbol],
                            proposal.quantity,
                            fill.price,
                            fill.fee,
                            current.timestamp,
                            proposal.reason,
                            False,
                        )
                    )
                history.append(current)

            elapsed_years = self._elapsed_years(previous_mark, point)
            cash -= self._borrow_cost(positions, by_symbol, point, elapsed_years)
            previous_mark = point if isinstance(point, datetime) else None
            marked = cash + sum(
                quantity * self._latest_close(by_symbol[symbol], point)
                for symbol, quantity in positions.items()
            )
            equity.append(marked)

        liquidated = False
        if self.config.liquidate_at_end:
            for symbol, quantity in tuple(positions.items()):
                if quantity <= 0:
                    continue
                final_bar = data[symbol][-1]
                fill = self._fill_cost(final_bar, Side.SELL, quantity, final_bar.close)
                cash += quantity * fill.price - fill.fee
                positions[symbol] = Decimal("0")
                trades.append(Trade(symbol, Side.SELL, quantity, fill.price, final_bar.timestamp, "end liquidation"))
                realized.extend(
                    self._close_lots(
                        symbol,
                        lots[symbol],
                        quantity,
                        fill.price,
                        fill.fee,
                        final_bar.timestamp,
                        "end liquidation",
                        True,
                    )
                )
                liquidated = True
            if liquidated:
                equity.append(cash)

        periods = self.config.periods_per_year or self._periods_per_year(data)
        metrics = calculate_metrics(
            equity,
            sum(1 for item in realized if item.net_pnl > 0),
            len(realized),
            periods,
            timeframe=self.config.timeframe if self.config.timeframe != "auto" else None,
            realized_trades=realized,
        )
        metadata = self._metadata(data, periods, liquidated, positions)
        return BacktestResult(tuple(equity), tuple(trades), metrics, tuple(realized), metadata)

    def _validate_context(
        self,
        data: dict[str, tuple[Bar, ...]],
        context_series: dict[str, Sequence[Bar]] | None,
    ) -> dict[str, tuple[Bar, ...]]:
        """Validate non-tradable walk-forward context bars.

        Args:
            data: Validated bars that may be traded.
            context_series: Optional historical bars preceding the test series.

        Returns:
            Normalized context bars keyed by the traded symbols.

        Raises:
            ValueError: If context symbols or timestamps overlap the test data.
        """
        if context_series is None:
            return {symbol: () for symbol in data}
        context = validate_series(cast(dict[str, Iterable[Bar]], context_series))
        if set(context) != set(data):
            raise ValueError("context_series must contain exactly the traded symbols")
        for symbol, bars in context.items():
            if bars[-1].timestamp >= data[symbol][0].timestamp:
                raise ValueError("context_series must end before tradable bars begin")
        return context

    def _fill_cost(
        self,
        bar: Bar,
        side: Side,
        quantity: Decimal,
        reference_price: Decimal | None = None,
    ) -> _FillCost:
        """Calculate one effective fill price and all explicit execution costs.

        Args:
            bar: Bar used for the execution.
            side: Buy or sell side.
            quantity: Positive quantity being filled.
            reference_price: Optional close used for forced liquidation.

        Returns:
            Effective price, fee, and total cash impact for the order.
        """
        if quantity <= 0:
            raise ValueError("fill quantity must be positive")
        base = reference_price if reference_price is not None else bar.open
        adjustment = (self.config.slippage_bps + self.config.spread_bps / Decimal("2")) / _BPS
        price = base * (Decimal("1") + adjustment if side is Side.BUY else Decimal("1") - adjustment)
        notional = quantity * price
        variable = notional * self.config.commission_bps / _BPS
        fee = self.config.commission + variable + quantity * self.config.commission_per_unit
        fee = max(fee, self.config.minimum_commission)
        total_cash = notional + fee if side is Side.BUY else Decimal("0")
        return _FillCost(price, fee, total_cash)

    def _close_lots(
        self,
        symbol: str,
        lots: list[_OpenLot],
        quantity: Decimal,
        exit_price: Decimal,
        exit_fee: Decimal,
        exit_timestamp: object,
        reason: str,
        forced_exit: bool,
    ) -> list[RealizedTrade]:
        """Match a sell against FIFO lots and allocate its fee proportionally.

        Args:
            symbol: Symbol whose open lots are being closed.
            lots: Open long lots for the symbol.
            quantity: Quantity being closed.
            exit_price: Effective sell price.
            exit_fee: Total fee charged by the sell order.
            exit_timestamp: Timestamp of the closing fill.
            reason: Closing signal or liquidation reason.
            forced_exit: Whether the close was forced at end of data.

        Returns:
            One realized round trip for each matched lot.

        Raises:
            ValueError: If the close exceeds the open lot quantity.
        """
        if quantity <= 0 or quantity > sum(lot.quantity for lot in lots):
            raise ValueError("close quantity exceeds open position")
        remaining = quantity
        output: list[RealizedTrade] = []
        while remaining > 0:
            lot = lots[0]
            matched = min(remaining, lot.quantity)
            entry_fee = lot.entry_cost * matched / lot.quantity
            exit_fee_share = exit_fee * matched / quantity
            gross = matched * (exit_price - lot.price)
            costs = entry_fee + exit_fee_share
            entry_value = matched * lot.price
            net = gross - costs
            output.append(
                RealizedTrade(
                    (symbol,),
                    lot.timestamp,
                    exit_timestamp,
                    entry_value,
                    matched * exit_price,
                    gross,
                    costs,
                    net,
                    net / entry_value if entry_value else Decimal("0"),
                    forced_exit,
                    reason or lot.reason,
                )
            )
            lot.quantity -= matched
            lot.entry_cost -= entry_fee
            remaining -= matched
            if lot.quantity == 0:
                lots.pop(0)
        return output

    def _borrow_cost(
        self,
        positions: dict[str, Decimal],
        by_symbol: dict[str, dict[datetime, Bar]],
        point: datetime,
        elapsed_years: Decimal,
    ) -> Decimal:
        """Charge borrow on short notional for one elapsed mark interval.

        Args:
            positions: Current signed positions by symbol.
            by_symbol: Timestamp-indexed bars by symbol.
            point: Current global mark timestamp.
            elapsed_years: Fraction of a year since the prior mark.

        Returns:
            Borrow cost to deduct from cash.
        """
        if self.config.borrow_rate_annualized == 0 or elapsed_years <= 0:
            return Decimal("0")
        return sum(
            (
                abs(quantity)
                * self._latest_close(by_symbol[symbol], point)
                * self.config.borrow_rate_annualized
                * elapsed_years
                for symbol, quantity in positions.items()
                if quantity < 0
            ),
            Decimal("0"),
        )

    def _elapsed_years(self, previous: datetime | None, current: datetime) -> Decimal:
        """Return elapsed calendar years for timestamp-aware carrying costs.

        Args:
            previous: Prior mark timestamp, if any.
            current: Current mark timestamp.

        Returns:
            Elapsed years, or zero when timestamps are not datetimes.
        """
        if previous is None or not isinstance(current, datetime):
            return Decimal("0")
        return Decimal(str(max((current - previous).total_seconds(), 0))) / Decimal("31557600")

    def _periods_per_year(self, data: dict[str, tuple[Bar, ...]]) -> int:
        """Infer annualized periods from configured timeframe or bar spacing.

        Args:
            data: Validated series used by this backtest.

        Returns:
            Positive annualization factor for performance metrics.
        """
        if self.config.timeframe != "auto":
            return periods_per_year_for_timeframe(self.config.timeframe)
        timestamps = sorted({bar.timestamp for bars in data.values() for bar in bars})
        deltas = [
            right - left
            for left, right in zip(timestamps, timestamps[1:], strict=False)
            if isinstance(left, datetime) and isinstance(right, datetime)
        ]
        if not deltas:
            return 252
        seconds = sum(delta.total_seconds() for delta in deltas) / len(deltas)
        return max(1, round(31557600 / seconds)) if seconds > 0 else 252

    def _metadata(
        self,
        data: dict[str, tuple[Bar, ...]],
        periods: int,
        liquidated: bool,
        positions: dict[str, Decimal],
    ) -> dict[str, object]:
        """Build stable metadata for reports and benchmark alignment.

        Args:
            data: Validated simulated series.
            periods: Annualization factor used for metrics.
            liquidated: Whether any end liquidation fill occurred.
            positions: Final signed positions after optional liquidation.

        Returns:
            JSON-friendly run metadata.
        """
        starts = [bars[0].timestamp for bars in data.values()]
        ends = [bars[-1].timestamp for bars in data.values()]
        return {
            "symbols": tuple(sorted(data)),
            "start": min(starts),
            "end": max(ends),
            "timeframe": self.config.timeframe,
            "periods_per_year": periods,
            "initial_cash": self.config.initial_cash,
            "liquidated_at_end": liquidated,
            "open_positions": {symbol: quantity for symbol, quantity in positions.items() if quantity},
            "costs": {
                "slippage_bps": self.config.slippage_bps,
                "spread_bps": self.config.spread_bps,
                "commission": self.config.commission,
                "commission_bps": self.config.commission_bps,
                "commission_per_unit": self.config.commission_per_unit,
                "minimum_commission": self.config.minimum_commission,
            },
            "benchmark_compatible": True,
        }

    @staticmethod
    def _latest_close(bars: dict[datetime, Bar], point: datetime) -> Decimal:
        """Return the latest available close at or before a mark timestamp.

        Args:
            bars: Timestamp-indexed bars for one symbol.
            point: Current global mark timestamp.

        Returns:
            Latest close, or zero if the symbol has no bar at the mark yet.
        """
        available = [timestamp for timestamp in bars if timestamp <= point]
        return bars[max(available)].close if available else Decimal("0")
