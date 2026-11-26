from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Callable
from app.strategies.contracts import OrderProposal, Strategy, StrategyContext
from app.workers.locks import InMemoryBotLock

@dataclass(frozen=True, slots=True)
class Heartbeat:
    bot_id: str
    state: str
    observed_at: datetime

def evaluate_bot(bot_id: str, strategy: Strategy, context: StrategyContext, lock: InMemoryBotLock, owner: str, on_proposal: Callable[[OrderProposal], None]) -> Heartbeat:
    if not lock.acquire(f"bot:{bot_id}", owner): return Heartbeat(bot_id, "SKIPPED_LOCKED", datetime.now(UTC))
    try:
        proposal = strategy.evaluate(context)
        if proposal: on_proposal(proposal)
        return Heartbeat(bot_id, "PROPOSED" if proposal else "IDLE", datetime.now(UTC))
    finally: lock.release(f"bot:{bot_id}", owner)
