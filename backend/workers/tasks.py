import json
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from collections.abc import Callable
from typing import Any
import logging
from uuid import uuid4

from app.domain import OrderType, Side
from app.strategies.contracts import OrderProposal, Strategy, StrategyContext
from app.strategies.examples import EmaTrendStrategy
from app.strategies.catalog import SmaCrossoverStrategy
from app.strategies.long_term import LongTermDipBuy, ScheduledInvesting
from app.indicators import ema, sma
from workers.locks import InMemoryBotLock
from app.services.trading import TradingService
from app.market_data.sessions import NEW_YORK, session_date
from app.services.fear_news import CredentialReader, _alpaca_keys, assess_fear_news
from app.services.alpaca_market import alpaca_bars, alpaca_intraday_bars, alpaca_quote
from app.strategies.fear_rebound import EXIT_START, SESSION_END, entry_signal
import asyncio

logger = logging.getLogger(__name__)


def _trace(trading: TradingService, bot_id: str, event_type: str, detail: str) -> None:
    """Append an optional, safe user-visible worker trace event.

    Args:
        trading: Trading service whose repository owns the bot activity stream.
        bot_id: Persisted bot identifier.
        event_type: Short trace event category.
        detail: Safe explanation of the worker step.
    """
    recorder = getattr(trading.repository, "record_bot_activity", None)
    if recorder is not None:
        recorder(bot_id, event_type, detail)


@dataclass(frozen=True, slots=True)
class Heartbeat:
    bot_id: str
    state: str
    observed_at: datetime


def frequency_allows_buy(last_buy_at: datetime | None, count: int, unit: str, now: datetime) -> bool:
    """Check whether the minimum interval since a previous buy has elapsed.

    Args:
        last_buy_at: UTC time of the last accepted buy, if any.
        count: Positive number of calendar units.
        unit: Days, weeks, or months.
        now: Current UTC time.

    Returns:
        Whether another buy may be submitted now.
    """
    if count < 1 or unit not in {"hours", "days", "weeks", "months"}:
        raise ValueError("Invalid long-term buy interval")
    if last_buy_at is None:
        return True
    last_buy_at = last_buy_at.replace(tzinfo=UTC) if last_buy_at.tzinfo is None else last_buy_at.astimezone(UTC)
    if unit == "hours":
        next_buy_at = last_buy_at + timedelta(hours=count)
    elif unit == "days":
        next_buy_at = last_buy_at + timedelta(days=count)
    elif unit == "weeks":
        next_buy_at = last_buy_at + timedelta(weeks=count)
    else:
        month_index = last_buy_at.year * 12 + last_buy_at.month - 1 + count
        year, month_offset = divmod(month_index, 12)
        month = month_offset + 1
        day = min(last_buy_at.day, monthrange(year, month)[1])
        next_buy_at = last_buy_at.replace(year=year, month=month, day=day)
    return now >= next_buy_at


def evaluate_bot(bot_id: str, strategy: Strategy, context: StrategyContext, lock: InMemoryBotLock, owner: str, on_proposal: Callable[[OrderProposal], None]) -> Heartbeat:
    if not lock.acquire(f"bot:{bot_id}", owner):
        return Heartbeat(bot_id, "SKIPPED_LOCKED", datetime.now(UTC))
    try:
        proposal = strategy.evaluate(context)
        if proposal:
            on_proposal(proposal)
        return Heartbeat(bot_id, "PROPOSED" if proposal else "IDLE", datetime.now(UTC))
    finally:
        lock.release(f"bot:{bot_id}", owner)


async def evaluate_persisted_bots(
    trading: TradingService,
    owner: str = "local-worker",
    selected_environment: Callable[[str], str] | None = None,
    credentials: CredentialReader | None = None,
    settings: Any | None = None,
) -> None:
    """Evaluate running bots and submit only through TradingService's risk gate.

    Args:
        trading: Active environment's trading service.
        owner: Lock owner for this worker process.
        selected_environment: Current user environment lookup, when persisted selections are enabled.
        credentials: User-scoped saved integration settings.
        settings: Backend local model endpoint defaults.

    Returns:
        None.
    """
    owner = f"{owner}:{uuid4()}"
    for bot in trading.repository.list_running_bots():
        if selected_environment is not None and selected_environment(bot.user_id) != trading.environment:
            continue
        _trace(trading, bot.id, "WORKER_SEEN", f"Worker found running bot in {getattr(trading, 'environment', 'unknown')} and is checking whether it can be evaluated.")
        claim_owner = f"{owner}:{bot.id}:{uuid4()}"
        try:
            claim_method = getattr(trading.repository, "claim_bot", None)
            claimed = True if claim_method is None else claim_method(bot.id, claim_owner)
        except Exception:
            logger.exception("Unable to claim bot %s in %s", bot.id, getattr(trading, "environment", "unknown"))
            continue
        if not claimed:
            _trace(trading, bot.id, "CLAIM_SKIPPED", "Another worker currently owns the evaluation lease.")
            continue
        try:
            parameters = json.loads(bot.parameters_json)
            bot_type = parameters.get("bot_type", "DAY_TRADING")
            quantity = Decimal(str(parameters["quantity"]))
            _trace(trading, bot.id, "CONFIG_LOADED", f"Loaded {bot_type} strategy {bot.strategy_id} for {bot.symbol}; configured quantity {quantity}.")
            if bot.strategy_id == "fear-rebound":
                if bot_type != "DAY_TRADING":
                    raise ValueError("Fear rebound strategy requires a day trading bot")
                await _evaluate_fear_bot(trading, bot, quantity, claim_owner, selected_environment, credentials, settings)
                _trace(trading, bot.id, "EVALUATION_COMPLETE", "Fear rebound evaluation completed.")
                continue
            strategy: Strategy
            if bot_type == "DAY_TRADING":
                strategy_types: dict[str, type[EmaTrendStrategy] | type[SmaCrossoverStrategy]] = {
                    "ema-trend": EmaTrendStrategy,
                    "sma-crossover": SmaCrossoverStrategy,
                }
                strategy_type = strategy_types.get(bot.strategy_id)
                if strategy_type is None:
                    raise ValueError(f"Unsupported day trading strategy: {bot.strategy_id}")
                strategy = strategy_type(int(parameters["fast_period"]), int(parameters["slow_period"]), quantity)
                bar_count = int(parameters["slow_period"])
            elif bot_type == "LONG_TERM":
                if bot.strategy_id == "long-dip-buy":
                    reference_close = Decimal(str(parameters["last_buy_price"])) if parameters.get("last_buy_price") is not None else None
                    strategy = LongTermDipBuy(Decimal(str(parameters["drop_percent"])), quantity, reference_close)
                    bar_count = 2
                elif bot.strategy_id == "scheduled-investing":
                    if parameters.get("frequency_unit", "weeks") not in {"weeks", "months"}:
                        raise ValueError("Scheduled investing requires a weekly or monthly interval")
                    if not frequency_allows_buy(
                        trading.repository.last_bot_buy_at(bot.user_id, bot.id),
                        int(parameters.get("frequency_count", 1)),
                        str(parameters.get("frequency_unit", "weeks")),
                        datetime.now(UTC),
                    ):
                        _trace(trading, bot.id, "FREQUENCY_BLOCK", "Scheduled purchase interval has not elapsed.")
                        trading.repository.update_bot_heartbeat(bot.id, "WAITING_FREQUENCY")
                        continue
                    _trace(trading, bot.id, "QUOTE_REQUESTED", f"Requesting current quote for {bot.symbol} to size scheduled investment.")
                    quote = trading.market_data.get_quote(bot.symbol)
                    _trace(trading, bot.id, "QUOTE_RECEIVED", f"Quote received for {bot.symbol}; ask {quote.ask}.")
                    strategy = ScheduledInvesting(Decimal(str(parameters["investment_amount"])), quote.ask)
                    bar_count = 0
                else:
                    raise ValueError(f"Unsupported long-term strategy: {bot.strategy_id}")
            else:
                raise ValueError(f"Unsupported bot type: {bot_type}")
            if bar_count:
                daily_reader = getattr(trading.market_data, "get_daily_bars", trading.market_data.get_bars)
                _trace(trading, bot.id, "BARS_REQUESTED", f"Requesting up to {bar_count} completed daily bars for {bot.symbol}.")
                bars = tuple(daily_reader(bot.symbol, bar_count))
                if not bars:
                    _trace(trading, bot.id, "BARS_EMPTY", f"No daily bars were returned for {bot.symbol}; strategy evaluation skipped.")
                    trading.repository.update_bot_heartbeat(bot.id, "WAITING_BAR")
                    continue
                last_processed_reader = getattr(trading.repository, "last_bot_processed_bar_at", lambda *_args: None)
                last_processed = last_processed_reader(bot.id)
                latest_bar_at = bars[-1].timestamp
                _trace(trading, bot.id, "BARS_RECEIVED", f"Received {len(bars)} daily bars; latest bar timestamp {latest_bar_at.isoformat()}.")
                if last_processed is not None and latest_bar_at <= last_processed:
                    _trace(trading, bot.id, "BAR_ALREADY_PROCESSED", f"Latest bar {latest_bar_at.isoformat()} is not newer than the last processed bar {last_processed.isoformat()}.")
                    _trace(trading, bot.id, "EVALUATION_COMPLETE", "Latest daily bar was already processed; waiting for a newer completed bar.")
                    trading.repository.update_bot_heartbeat(bot.id, "WAITING_NEW_BAR")
                    continue
            else:
                bars = ()
                latest_bar_at = None
            _trace(trading, bot.id, "STRATEGY_EVALUATION", f"Evaluating {bot.strategy_id} with {len(bars)} daily bars.")
            proposal = strategy.evaluate(StrategyContext(bot.symbol, bars))
            state = "PROPOSED" if proposal else "IDLE"
            if proposal is None:
                session_label = session_date(bars[-1].timestamp).isoformat() if bars else datetime.now(NEW_YORK).date().isoformat()
                event_type = "WAITING_PRICE" if bot.strategy_id == "scheduled-investing" else "NO_SIGNAL"
                event_detail = "The budget is below one share at the current ask." if event_type == "WAITING_PRICE" else f"No signal for {session_label}."
                if bot.strategy_id == "long-dip-buy" and len(bars) >= 2:
                    previous_close = Decimal(str(parameters["last_buy_price"])) if parameters.get("last_buy_price") is not None else bars[-2].close
                    current_close = bars[-1].close
                    decline = (previous_close - current_close) / previous_close * Decimal("100") if previous_close > 0 else Decimal("0")
                    event_detail = f"No buy: latest close {current_close} versus reference close {previous_close} is a {decline:.2f}% decline; threshold is {parameters['drop_percent']}%. Session {session_label}."
                elif bot.strategy_id == "ema-trend" and bars:
                    fast_value, slow_value = ema(bars, int(parameters["fast_period"])), ema(bars, int(parameters["slow_period"]))
                    event_detail = f"No EMA signal: fast EMA {fast_value}, slow EMA {slow_value}; equal values produced no proposal. Session {session_label}."
                elif bot.strategy_id == "sma-crossover" and bars:
                    fast_value, slow_value = sma(bars, int(parameters["fast_period"])), sma(bars, int(parameters["slow_period"]))
                    event_detail = f"No SMA signal: fast SMA {fast_value}, slow SMA {slow_value}; equal values produced no proposal. Session {session_label}."
                _trace(trading, bot.id, event_type, event_detail)
            else:
                session_label = session_date(bars[-1].timestamp).isoformat() if bars else datetime.now(NEW_YORK).date().isoformat()
                _trace(
                    trading,
                    bot.id,
                    "SIGNAL",
                    f"{proposal.side.value} {proposal.quantity} {proposal.symbol} · {proposal.reason} · session {session_label}",
                )
            if bot.strategy_id == "scheduled-investing" and proposal is None:
                trading.repository.update_bot_heartbeat(bot.id, "WAITING_PRICE")
                continue
            if proposal is not None and bot_type == "LONG_TERM" and proposal.side is not Side.BUY:
                raise ValueError("Long-term bots may only buy")
            if proposal is not None and bot_type == "LONG_TERM" and bot.strategy_id != "scheduled-investing" and not frequency_allows_buy(
                trading.repository.last_bot_buy_at(bot.user_id, bot.id),
                int(parameters.get("frequency_count", 1)),
                str(parameters.get("frequency_unit", "weeks")),
                datetime.now(UTC),
            ):
                _trace(trading, bot.id, "FREQUENCY_BLOCK", "Signal found, but the configured minimum interval since the prior buy has not elapsed.")
                trading.repository.update_bot_heartbeat(bot.id, "WAITING_FREQUENCY")
                if latest_bar_at is not None:
                    mark_processed = getattr(trading.repository, "mark_bot_bar_processed", lambda *_args: True)
                    mark_processed(bot.id, claim_owner, latest_bar_at)
                _trace(trading, bot.id, "EVALUATION_COMPLETE", "Evaluation ended because the minimum buy interval has not elapsed.")
                continue
            if proposal is not None:
                if selected_environment is not None and selected_environment(bot.user_id) != trading.environment:
                    _trace(trading, bot.id, "ENVIRONMENT_CHANGED", "Selected trading environment changed during evaluation; order was not submitted.")
                    trading.repository.update_bot_heartbeat(bot.id, "STOPPED_ENVIRONMENT")
                    continue
                # Stop/delete and lease loss are checked after data access, immediately before order submission.
                renew_claim = getattr(trading.repository, "renew_bot_claim", lambda *_args: True)
                if not renew_claim(bot.id, claim_owner):
                    _trace(trading, bot.id, "LEASE_LOST", "Evaluation lease was lost before order submission; order was not submitted.")
                    trading.repository.update_bot_heartbeat(bot.id, "STOPPED_BEFORE_SUBMIT")
                    continue
                # Daily strategies key by the same New York session date as their completed bar.
                bar_key = datetime.now(NEW_YORK).strftime("%Y%m%d") if latest_bar_at is None else session_date(latest_bar_at).strftime("%Y%m%d")
                _trace(trading, bot.id, "ORDER_SUBMISSION", f"Submitting risk-gated {proposal.side.value} {proposal.quantity} {proposal.symbol} market order for session {bar_key}.")
                _order, decision, _duplicate = await trading.submit_order(
                    symbol=proposal.symbol, side=proposal.side, quantity=proposal.quantity, order_type=OrderType.MARKET, idempotency_key=f"bot:{bot.id}:{bar_key}", user_id=bot.user_id
                )
                reasons = getattr(decision, "reasons", ())
                _trace(trading, bot.id, "RISK_DECISION", f"Risk gate {'approved' if decision.approved else 'rejected'} order; value {getattr(decision, 'order_value', 'unknown')}; reasons: {'; '.join(reasons) if reasons else 'none'}.")
                if bot.strategy_id == "long-dip-buy" and decision.approved and not _duplicate:
                    parameters["last_buy_price"] = str(bars[-1].close)
                    trading.repository.update_bot_parameters(bot.id, parameters)
            mark_processed = getattr(trading.repository, "mark_bot_bar_processed", lambda *_args: True)
            if latest_bar_at is not None and not mark_processed(bot.id, claim_owner, latest_bar_at):
                trading.repository.update_bot_heartbeat(bot.id, "LEASE_LOST_AFTER_EVALUATION")
                continue
            trading.repository.update_bot_heartbeat(bot.id, state)
            _trace(trading, bot.id, "EVALUATION_COMPLETE", f"Worker evaluation completed with state {state}.")
        except Exception as exc:  # worker keeps evaluating other users' bots
            _trace(trading, bot.id, "WORKER_EXCEPTION", f"{type(exc).__name__}: {str(exc)[:450]}")
            trading.repository.update_bot_heartbeat(bot.id, "ERROR", str(exc)[:500])
        finally:
            try:
                _trace(trading, bot.id, "LEASE_RELEASE", "Worker released the bot evaluation lease.")
                release = getattr(trading.repository, "release_bot_claim", None)
                if release is not None:
                    release(bot.id, claim_owner)
            except Exception:
                logger.exception("Unable to release bot lease for %s", bot.id)


async def _evaluate_fear_bot(
    trading: TradingService,
    bot: Any,
    quantity: Decimal,
    claim_owner: str,
    selected_environment: Callable[[str], str] | None,
    credentials: CredentialReader | None,
    settings: Any | None,
) -> None:
    """Evaluate an intraday fear entry or fill-derived same-day exit.

    Args:
        trading: Active environment's risk-gated trading service.
        bot: Persisted bot record.
        quantity: Configured entry share count.
        claim_owner: Current worker lease owner.
        selected_environment: User's selected environment lookup.
        credentials: Saved local model and Alpaca configuration.
        settings: Backend local model endpoint defaults.

    Returns:
        None after recording a heartbeat or submitting through TradingService.
    """
    if trading.environment not in {"SIMULATION", "PAPER"}:
        raise ValueError("Fear rebound bots cannot trade live")
    now = datetime.now(UTC)
    eastern = now.astimezone(NEW_YORK)
    local_time = eastern.time().replace(tzinfo=None)
    owned, pending = trading.repository.bot_exposure(bot.user_id, bot.id)
    _trace(trading, bot.id, "POSITION_CHECK", f"Checked bot-owned fills: {owned} shares; unresolved order: {'yes' if pending else 'no'}.")
    if owned < 0:
        raise ValueError("Bot fill-derived position is inconsistent")
    if pending:
        _trace(trading, bot.id, "PENDING_ORDER", "Waiting for the outstanding bot order to reconcile before taking another action.")
        trading.repository.update_bot_heartbeat(bot.id, "WAITING_ORDER")
        return
    if owned > 0:
        if local_time < EXIT_START:
            trading.repository.update_bot_heartbeat(bot.id, "HOLDING")
            return
        if eastern.weekday() >= 5 or local_time >= SESSION_END:
            trading.repository.update_bot_heartbeat(bot.id, "EXIT_OVERDUE", "Bot still owns filled shares; market session is closed")
            return
        if selected_environment is not None and selected_environment(bot.user_id) != trading.environment:
            trading.repository.update_bot_heartbeat(bot.id, "STOPPED_ENVIRONMENT")
            return
        renew_claim = getattr(trading.repository, "renew_bot_claim", lambda *_args: True)
        if not renew_claim(bot.id, claim_owner):
            trading.repository.update_bot_heartbeat(bot.id, "STOPPED_BEFORE_SUBMIT")
            return
        key = f"bot:{bot.id}:{eastern:%Y%m%d}:exit"
        _order, decision, _duplicate = await trading.submit_order(
            symbol=bot.symbol, side=Side.SELL, quantity=owned, order_type=OrderType.MARKET,
            idempotency_key=key, user_id=bot.user_id,
        )
        reasons = getattr(decision, "reasons", ())
        _trace(trading, bot.id, "RISK_DECISION", f"Risk gate {'approved' if decision.approved else 'rejected'} exit order; reasons: {'; '.join(reasons) if reasons else 'none'}.")
        trading.repository.update_bot_heartbeat(bot.id, "EXIT_SUBMITTED" if decision.approved else "EXIT_REJECTED")
        return
    if eastern.weekday() >= 5 or local_time >= EXIT_START:
        _trace(trading, bot.id, "SESSION_CHECK", "Entry window is closed or this is a weekend; waiting for the next eligible session.")
        trading.repository.update_bot_heartbeat(bot.id, "WAITING_SESSION")
        return
    last_buy_at = trading.repository.last_bot_buy_at(bot.user_id, bot.id)
    if last_buy_at is not None and session_date(last_buy_at) == eastern.date():
        _trace(trading, bot.id, "DAILY_LIMIT", "A buy was already submitted for this New York session.")
        trading.repository.update_bot_heartbeat(bot.id, "WAITING_NEXT_SESSION")
        return
    if credentials is None or settings is None:
        raise ValueError("Fear news settings are unavailable")
    api_key, secret_key = _alpaca_keys(bot.user_id, credentials)
    _trace(trading, bot.id, "NEWS_ASSESSMENT", "Requesting news assessment using the configured local model.")
    assessment = await assess_fear_news(bot.user_id, bot.symbol, credentials, settings, now)
    if assessment is None:
        _trace(trading, bot.id, "NEWS_UNAVAILABLE", "No usable news assessment is available yet.")
        trading.repository.update_bot_heartbeat(bot.id, "WAITING_NEWS")
        return
    daily, minutes, raw_quote = await asyncio.gather(
        asyncio.to_thread(alpaca_bars, bot.symbol, api_key, secret_key),
        asyncio.to_thread(alpaca_intraday_bars, bot.symbol, "today", api_key, secret_key),
        asyncio.to_thread(alpaca_quote, bot.symbol, api_key, secret_key),
    )
    _trace(trading, bot.id, "MARKET_DATA_RECEIVED", f"Received {len(daily)} daily bars, {len(minutes)} intraday bars, and a quote for {bot.symbol}.")
    quote_at = datetime.fromisoformat(str(raw_quote["t"]).replace("Z", "+00:00"))
    if quote_at.tzinfo is None:
        raise ValueError("Alpaca quote has no timezone")
    if not entry_signal(assessment, daily, minutes, quote_at.astimezone(UTC), now):
        _trace(trading, bot.id, "SIGNAL_CHECK_FAILED", "Fear, trend, dip, rebound, volume, or quote-freshness conditions did not all pass.")
        trading.repository.update_bot_heartbeat(bot.id, "NO_SIGNAL")
        return
    if selected_environment is not None and selected_environment(bot.user_id) != trading.environment:
        trading.repository.update_bot_heartbeat(bot.id, "STOPPED_ENVIRONMENT")
        return
    renew_claim = getattr(trading.repository, "renew_bot_claim", lambda *_args: True)
    if not renew_claim(bot.id, claim_owner):
        trading.repository.update_bot_heartbeat(bot.id, "STOPPED_BEFORE_SUBMIT")
        return
    key = f"bot:{bot.id}:{eastern:%Y%m%d}:entry"
    _order, decision, _duplicate = await trading.submit_order(
        symbol=bot.symbol, side=Side.BUY, quantity=quantity, order_type=OrderType.MARKET,
        idempotency_key=key, user_id=bot.user_id,
    )
    reasons = getattr(decision, "reasons", ())
    _trace(trading, bot.id, "RISK_DECISION", f"Risk gate {'approved' if decision.approved else 'rejected'} entry order; reasons: {'; '.join(reasons) if reasons else 'none'}.")
    _trace(trading, bot.id, "FEAR_SIGNAL", f"Fear {assessment.fear}, uncertainty {assessment.uncertainty}, temporary {assessment.transient}; articles {', '.join(assessment.article_ids)}")
    trading.repository.update_bot_heartbeat(bot.id, "ENTRY_SUBMITTED" if decision.approved else "ENTRY_REJECTED")

