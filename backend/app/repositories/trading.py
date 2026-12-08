from __future__ import annotations

import json
from datetime import UTC, datetime
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain import Account, Order, OrderStatus, OrderType, Position, Side
from app.models import (
    AccountRecord,
    AuditLogRecord,
    OrderEventRecord,
    OrderRecord,
    PositionRecord,
    ExecutionRecord, PortfolioSnapshotRecord, CashFlowRecord, RiskEventRecord,
    RiskProfileRecord,
    WatchlistRecord,
    BotRecord,
    utcnow,
)


class TradingRepository:
    def __init__(self, factory: sessionmaker[Session], environment: str = "SIMULATION") -> None:
        self.factory = factory
        self.environment = environment

    def _account_record(self, session: Session, user_id: str) -> AccountRecord:
        record = session.scalar(
            select(AccountRecord).where(
                AccountRecord.user_id == user_id, AccountRecord.environment == self.environment
            )
        )
        if record is None:
            record = AccountRecord(user_id=user_id, environment=self.environment)
            session.add(record)
            session.flush()
        return record

    def load_account(self, user_id: str) -> tuple[Account, bool]:
        with self.factory.begin() as session:
            record = self._account_record(session, user_id)
            positions = session.scalars(
                select(PositionRecord).where(PositionRecord.account_id == record.id)
            ).all()
            account = Account(
                cash=record.cash,
                starting_equity=record.starting_equity,
                positions={
                    item.symbol: Position(item.symbol, item.quantity, item.average_entry_price)
                    for item in positions
                },
            )
            return account, record.kill_switch_active

    def risk_profile(self, user_id: str) -> tuple[object, object, object] | None:
        with self.factory() as session:
            record = session.scalar(select(RiskProfileRecord).where(RiskProfileRecord.user_id == user_id))
            return None if record is None else (record.max_order_notional, record.max_position_percent, record.max_order_quantity)

    def list_watchlist(self, user_id: str) -> list[WatchlistRecord]:
        with self.factory() as session:
            return list(session.scalars(select(WatchlistRecord).where(WatchlistRecord.user_id == user_id).order_by(WatchlistRecord.created_at)).all())

    def add_watchlist(self, user_id: str, symbol: str) -> WatchlistRecord:
        normalized = symbol.upper().strip()
        with self.factory.begin() as session:
            if session.scalar(select(WatchlistRecord).where(WatchlistRecord.user_id == user_id, WatchlistRecord.symbol == normalized)):
                raise ValueError("symbol is already in the watchlist")
            record = WatchlistRecord(user_id=user_id, symbol=normalized)
            session.add(record); session.flush(); return record

    def remove_watchlist(self, user_id: str, symbol: str) -> None:
        with self.factory.begin() as session:
            session.execute(delete(WatchlistRecord).where(WatchlistRecord.user_id == user_id, WatchlistRecord.symbol == symbol.upper().strip()))

    def list_bots(self, user_id: str) -> list[BotRecord]:
        with self.factory() as session:
            return list(session.scalars(select(BotRecord).where(BotRecord.user_id == user_id).order_by(BotRecord.created_at.desc())).all())

    def list_running_bots(self) -> list[BotRecord]:
        with self.factory() as session:
            return list(session.scalars(select(BotRecord).where(BotRecord.status == "RUNNING", BotRecord.environment == self.environment)).all())

    def update_bot_heartbeat(self, bot_id: str, state: str, error: str | None = None) -> None:
        with self.factory.begin() as session:
            record = session.get(BotRecord, bot_id)
            if record is not None:
                record.last_state = state
                record.last_error = error
                record.last_heartbeat_at = utcnow()

    def create_bot(self, user_id: str, name: str, strategy_id: str, symbol: str, parameters: dict[str, object]) -> BotRecord:
        with self.factory.begin() as session:
            record = BotRecord(user_id=user_id, name=name.strip(), strategy_id=strategy_id, symbol=symbol.upper().strip(), parameters_json=json.dumps(parameters, default=str), environment=self.environment, status="STOPPED")
            session.add(record); session.flush(); return record

    def update_bot_parameters(self, bot_id: str, parameters: dict[str, object]) -> None:
        """Persist mutable strategy state for a bot.

        Args:
            bot_id: Bot identifier.
            parameters: Complete bot parameter and state mapping.
        """
        with self.factory.begin() as session:
            record = session.get(BotRecord, bot_id)
            if record is not None and record.environment == self.environment:
                record.parameters_json = json.dumps(parameters, default=str)

    def last_bot_buy_at(self, user_id: str, bot_id: str) -> datetime | None:
        """Find the latest accepted bot buy in the active environment.

        Args:
            user_id: Bot owner's identifier.
            bot_id: Bot identifier embedded in its order idempotency key.

        Returns:
            The UTC order submission time, or none when no accepted buy exists.
        """
        with self.factory() as session:
            created_at = session.scalar(
                select(OrderRecord.created_at)
                .join(AccountRecord, OrderRecord.account_id == AccountRecord.id)
                .where(
                    AccountRecord.user_id == user_id,
                    AccountRecord.environment == self.environment,
                    OrderRecord.idempotency_key.startswith(f"bot:{bot_id}:"),
                    OrderRecord.side == Side.BUY.value,
                    OrderRecord.status.in_((OrderStatus.SUBMITTED.value, OrderStatus.UNKNOWN.value, OrderStatus.FILLED.value, OrderStatus.ACCEPTED.value)),
                )
                .order_by(OrderRecord.created_at.desc())
                .limit(1)
            )
            if created_at is None:
                return None
            return created_at.replace(tzinfo=UTC) if created_at.tzinfo is None else created_at.astimezone(UTC)

    def set_bot_status(self, user_id: str, bot_id: str, status: str) -> BotRecord | None:
        with self.factory.begin() as session:
            record = session.scalar(select(BotRecord).where(BotRecord.user_id == user_id, BotRecord.id == bot_id, BotRecord.environment == self.environment))
            if record is None: return None
            record.status = status; record.last_error = None
            session.flush(); return record

    def set_risk_profile(self, user_id: str, limits: tuple[object, object, object]) -> None:
        with self.factory.begin() as session:
            record = session.scalar(select(RiskProfileRecord).where(RiskProfileRecord.user_id == user_id))
            if record is None:
                record = RiskProfileRecord(user_id=user_id, max_order_notional=limits[0], max_position_percent=limits[1], max_order_quantity=limits[2]); session.add(record)
            else:
                record.max_order_notional, record.max_position_percent, record.max_order_quantity = limits

    def find_by_idempotency(self, user_id: str, key: str) -> Order | None:
        with self.factory() as session:
            account = self._account_record(session, user_id)
            record = session.scalar(
                select(OrderRecord).where(
                    OrderRecord.account_id == account.id, OrderRecord.idempotency_key == key
                )
            )
            return None if record is None else self._to_domain(record)

    def list_orders(self, user_id: str) -> list[Order]:
        with self.factory() as session:
            account = self._account_record(session, user_id)
            records = session.scalars(
                select(OrderRecord)
                .where(OrderRecord.account_id == account.id)
                .order_by(OrderRecord.created_at.desc())
            ).all()
            return [self._to_domain(record) for record in records]

    def list_audit_events(self, user_id: str, limit: int = 100) -> list[AuditLogRecord]:
        with self.factory() as session:
            return list(session.scalars(select(AuditLogRecord).where(AuditLogRecord.user_id == user_id).order_by(AuditLogRecord.created_at.desc()).limit(limit)).all())

    def list_portfolio_snapshots(self, user_id: str, limit: int = 100) -> list[PortfolioSnapshotRecord]:
        with self.factory() as session:
            account = self._account_record(session, user_id)
            return list(session.scalars(select(PortfolioSnapshotRecord).where(PortfolioSnapshotRecord.account_id == account.id).order_by(PortfolioSnapshotRecord.created_at).limit(limit)).all())

    def open_order_count(self, user_id: str) -> int:
        with self.factory() as session:
            account = self._account_record(session, user_id)
            return len(session.scalars(select(OrderRecord).where(OrderRecord.account_id == account.id, OrderRecord.status.in_((OrderStatus.ACCEPTED.value, OrderStatus.SUBMITTED.value, OrderStatus.UNKNOWN.value)))).all())

    def pending_orders(self) -> list[tuple[str, Order]]:
        with self.factory() as session:
            rows = session.execute(select(AccountRecord.user_id, OrderRecord).join(OrderRecord).where(AccountRecord.environment == self.environment, OrderRecord.status.in_([OrderStatus.SUBMITTED.value, OrderStatus.UNKNOWN.value]))).all()
            return [(user_id, self._to_domain(order)) for user_id, order in rows]

    def apply_fill(self, user_id: str, order: Order, quantity, price, execution_id: str | None) -> None:
        account, _ = self.load_account(user_id)
        current = account.positions.get(order.symbol)
        value = quantity * price
        if order.side is Side.BUY:
            old_qty = current.quantity if current else 0
            old_cost = old_qty * current.average_entry_price if current else 0
            account.positions[order.symbol] = Position(order.symbol, old_qty + quantity, (old_cost + value) / (old_qty + quantity))
            account.cash -= value
        else:
            if current is None or current.quantity < quantity:
                raise ValueError("broker fill exceeds recorded position")
            current.quantity -= quantity
            account.cash += value
            if current.quantity == 0: del account.positions[order.symbol]
        order.filled_quantity = quantity
        order.filled_average_price = price
        order.status = OrderStatus.FILLED
        self.save(user_id, order, account, "order.filled")

    def get_order(self, user_id: str, order_id: str) -> Order | None:
        with self.factory() as session:
            account = self._account_record(session, user_id)
            record = session.scalar(
                select(OrderRecord).where(
                    OrderRecord.account_id == account.id, OrderRecord.id == order_id
                )
            )
            return None if record is None else self._to_domain(record)

    def save(self, user_id: str, order: Order, account: Account, event_type: str, *, risk_approved: bool | None = None, risk_reasons: tuple[str, ...] = ()) -> None:
        with self.factory.begin() as session:
            account_record = self._account_record(session, user_id)
            account_record.cash = account.cash
            existing = session.get(OrderRecord, order.id)
            if existing is None:
                existing = OrderRecord(
                    id=order.id,
                    account_id=account_record.id,
                    client_order_id=order.client_order_id,
                    broker_order_id=order.broker_order_id,
                    idempotency_key=order.idempotency_key,
                    symbol=order.symbol,
                    side=order.side.value,
                    quantity=order.quantity,
                    order_type=order.order_type.value,
                    limit_price=order.limit_price,
                    status=order.status.value,
                    filled_quantity=order.filled_quantity,
                    filled_average_price=order.filled_average_price,
                    rejection_reason=order.rejection_reason,
                    created_at=order.created_at,
                    updated_at=order.updated_at,
                )
                session.add(existing)
            else:
                existing.status = order.status.value
                existing.broker_order_id = order.broker_order_id
                existing.filled_quantity = order.filled_quantity
                existing.filled_average_price = order.filled_average_price
                existing.rejection_reason = order.rejection_reason
            session.execute(
                delete(PositionRecord).where(PositionRecord.account_id == account_record.id)
            )
            session.add_all(
                [
                    PositionRecord(
                        account_id=account_record.id,
                        symbol=position.symbol,
                        quantity=position.quantity,
                        average_entry_price=position.average_entry_price,
                    )
                    for position in account.positions.values()
                ]
            )
            session.add(
                OrderEventRecord(
                    order_id=order.id, status=order.status.value, detail=order.rejection_reason
                )
            )
            if order.status is OrderStatus.FILLED and order.filled_average_price is not None:
                execution_id = f"{order.id}:fill"
                if session.scalar(select(ExecutionRecord).where(ExecutionRecord.order_id == order.id, ExecutionRecord.broker_execution_id == (order.broker_order_id or execution_id))) is None:
                    session.add(ExecutionRecord(id=execution_id, order_id=order.id, quantity=order.filled_quantity, price=order.filled_average_price, broker_execution_id=order.broker_order_id or execution_id))
                    signed_value = order.filled_quantity * order.filled_average_price
                    session.add(CashFlowRecord(account_id=account_record.id, order_id=order.id, amount=(-signed_value if order.side is Side.BUY else signed_value), reason="execution"))
            if risk_approved is not None:
                session.add(RiskEventRecord(user_id=user_id, order_id=order.id, approved=risk_approved, reasons="; ".join(risk_reasons) or None))
            session.add(PortfolioSnapshotRecord(account_id=account_record.id, cash=account.cash, equity=account.cash,))
            session.add(
                AuditLogRecord(
                    user_id=user_id,
                    event_type=event_type,
                    resource_id=order.id,
                    detail=order.status.value,
                )
            )

    def set_kill_switch(self, user_id: str, active: bool) -> None:
        with self.factory.begin() as session:
            account = self._account_record(session, user_id)
            account.kill_switch_active = active
            session.add(
                AuditLogRecord(
                    user_id=user_id,
                    event_type="risk.kill_switch",
                    resource_id=account.id,
                    detail=str(active).lower(),
                )
            )

    @staticmethod
    def _to_domain(record: OrderRecord) -> Order:
        return Order(
            id=record.id,
            client_order_id=record.client_order_id,
            broker_order_id=record.broker_order_id,
            idempotency_key=record.idempotency_key,
            symbol=record.symbol,
            side=Side(record.side),
            quantity=record.quantity,
            order_type=OrderType(record.order_type),
            limit_price=record.limit_price,
            status=OrderStatus(record.status),
            filled_quantity=record.filled_quantity,
            filled_average_price=record.filled_average_price,
            rejection_reason=record.rejection_reason,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
