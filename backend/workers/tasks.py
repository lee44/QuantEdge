import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Callable

from app.domain import OrderType, Side
from app.strategies.contracts import OrderProposal, Strategy, StrategyContext
from app.strategies.examples import EmaTrendStrategy
from workers.locks import InMemoryBotLock


@dataclass(frozen=True, slots=True)
class Heartbeat:
    bot_id: str
    state: str
    observed_at: datetime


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


async def evaluate_persisted_bots(trading, owner: str = "local-worker") -> None:  # type: ignore[no-untyped-def]
    """Evaluate running bots and submit only through TradingService's risk gate."""
    lock = getattr(trading, "bot_lock", None)
    if lock is None:
        lock = InMemoryBotLock()
        trading.bot_lock = lock
    for bot in trading.repository.list_running_bots():
        try:
            parameters = json.loads(bot.parameters_json)
            bars = tuple(trading.market_data.get_bars(bot.symbol, int(parameters["slow_period"])))
            strategy = EmaTrendStrategy(
                fast_period=int(parameters["fast_period"]),
                slow_period=int(parameters["slow_period"]),
                quantity=Decimal(str(parameters["quantity"])),
            )
            proposals: list[OrderProposal] = []
            heartbeat = evaluate_bot(bot.id, strategy, StrategyContext(bot.symbol, bars), lock, owner, proposals.append)
            proposal = proposals[0] if proposals else None
            if proposal is not None:
                bar_key = bars[-1].timestamp.strftime("%Y%m%dT%H%M%SZ")
                await trading.submit_order(
                    symbol=proposal.symbol, side=proposal.side, quantity=proposal.quantity, order_type=OrderType.MARKET, idempotency_key=f"bot:{bot.id}:{bar_key}", user_id=bot.user_id
                )
            trading.repository.update_bot_heartbeat(bot.id, heartbeat.state)
        except Exception as exc:  # worker keeps evaluating other users' bots
            trading.repository.update_bot_heartbeat(bot.id, "ERROR", str(exc)[:500])
