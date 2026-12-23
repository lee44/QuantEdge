from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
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
    BotActivityRecord,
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

    def bound_broker_account(self, user_id: str) -> str | None:
        """Read the broker account bound to a user and this environment.

        Args:
            user_id: Owner of the environment-specific account.

        Returns:
            Bound external account identifier, if any.
        """
        with self.factory() as session:
            return session.scalar(select(AccountRecord.broker_account_id).where(
                AccountRecord.user_id == user_id,
                AccountRecord.environment == self.environment,
            ))

    def bind_broker_account(self, user_id: str, broker_account_id: str, account: Account | None = None) -> None:
        """Bind one verified external account without allowing account takeover.

        Args:
            user_id: Authenticated account owner.
            broker_account_id: Identifier returned by the connected broker.
            account: Broker account snapshot used to initialize the local ledger.

        Raises:
            ValueError: The account is invalid or belongs to another binding.
        """
        if self.environment not in {"PAPER", "LIVE"} or not broker_account_id.strip() or account is None:
            raise ValueError("A connected environment, broker account ID, and account snapshot are required")
        try:
            with self.factory.begin() as session:
                record = self._account_record(session, user_id)
                if record.broker_account_id not in {None, broker_account_id}:
                    raise ValueError("A different broker account is already bound to this environment")
                if record.broker_account_id is None:
                    legacy_order = session.scalar(select(OrderRecord.id).where(
                        OrderRecord.account_id == record.id,
                    ).limit(1))
                    if legacy_order is not None:
                        raise ValueError("An unbound account with existing orders requires manual review")
                    record.broker_account_id = broker_account_id
                    if account is not None:
                        record.cash = account.cash
                        record.starting_equity = account.starting_equity
                        session.execute(delete(PositionRecord).where(PositionRecord.account_id == record.id))
                        session.add_all(PositionRecord(
                            account_id=record.id,
                            symbol=position.symbol,
                            quantity=position.quantity,
                            average_entry_price=position.average_entry_price,
                        ) for position in account.positions.values())
        except IntegrityError as exc:
            raise ValueError("Broker account is already bound to another user") from exc

    def risk_profile(self, user_id: str) -> tuple[object, object, object] | None:
        with self.factory() as session:
            record = session.scalar(select(RiskProfileRecord).where(RiskProfileRecord.user_id == user_id))
            return None if record is None else (record.max_order_notional, record.max_position_percent, record.max_order_quantity)

    def list_watchlist(self, user_id: str) -> list[WatchlistRecord]:
        with self.factory() as session:
            return list(session.scalars(select(WatchlistRecord).where(WatchlistRecord.user_id == user_id).order_by(WatchlistRecord.created_at)).all())

    def add_watchlist(self, user_id: str, symbol: str) -> WatchlistRecord:
        """Add a symbol to one user's watchlist.

        Args:
            user_id: Watchlist owner.
            symbol: Market symbol to add.

        Returns:
            Persisted watchlist item.
        """
        normalized = symbol.upper().strip()
        with self.factory.begin() as session:
            if session.scalar(select(WatchlistRecord).where(WatchlistRecord.user_id == user_id, WatchlistRecord.symbol == normalized)):
                raise ValueError("symbol is already in the watchlist")
            record = WatchlistRecord(user_id=user_id, symbol=normalized)
            session.add(record)
            session.flush()
            return record

    def remove_watchlist(self, user_id: str, symbol: str) -> None:
        with self.factory.begin() as session:
            session.execute(delete(WatchlistRecord).where(WatchlistRecord.user_id == user_id, WatchlistRecord.symbol == symbol.upper().strip()))

    def list_bots(self, user_id: str) -> list[BotRecord]:
        with self.factory() as session:
            return list(session.scalars(select(BotRecord).where(BotRecord.user_id == user_id).order_by(BotRecord.created_at.desc())).all())

    def list_running_bots(self) -> list[BotRecord]:
        with self.factory() as session:
            return list(session.scalars(select(BotRecord).where(BotRecord.status == "RUNNING", BotRecord.environment == self.environment)).all())

    def delete_bot(self, user_id: str, bot_id: str) -> bool:
        """Delete a bot owned by the user in this trading environment.

        Args:
            user_id: Bot owner.
            bot_id: Bot identifier.

        Returns:
            True when a matching bot was deleted, otherwise False.
        """
        with self.factory.begin() as session:
            bot = session.scalar(select(BotRecord).where(BotRecord.id == bot_id, BotRecord.user_id == user_id, BotRecord.environment == self.environment))
            if bot is None:
                return False
            owned, pending = self._bot_exposure(session, user_id, bot_id)
            if bot.strategy_id == "fear-rebound" and (owned > 0 or pending):
                raise ValueError("Close the bot's filled position and settle pending orders before deleting it")
            result = session.execute(
                delete(BotRecord).where(
                    BotRecord.id == bot_id,
                    BotRecord.user_id == user_id,
                    BotRecord.environment == self.environment,
                )
            )
            return result.rowcount > 0

    def _bot_exposure(self, session: Session, user_id: str, bot_id: str) -> tuple[Decimal, bool]:
        """Derive a bot's position only from its own filled order quantities.

        Args:
            session: Active database session.
            user_id: Bot owner.
            bot_id: Bot identifier embedded in order idempotency keys.

        Returns:
            Net filled shares and whether an order still needs resolution.
        """
        orders = session.scalars(select(OrderRecord).join(AccountRecord, OrderRecord.account_id == AccountRecord.id).where(
            AccountRecord.user_id == user_id,
            AccountRecord.environment == self.environment,
            OrderRecord.idempotency_key.startswith(f"bot:{bot_id}:"),
        )).all()
        owned = sum((order.filled_quantity if order.side == Side.BUY.value else -order.filled_quantity for order in orders), Decimal("0"))
        pending = any(order.status in {OrderStatus.SUBMITTED.value, OrderStatus.UNKNOWN.value, OrderStatus.ACCEPTED.value, OrderStatus.APPROVED.value} for order in orders)
        return owned, pending

    def bot_exposure(self, user_id: str, bot_id: str) -> tuple[Decimal, bool]:
        """Read a bot's fill-derived position and unresolved-order flag.

        Args:
            user_id: Bot owner.
            bot_id: Bot identifier.

        Returns:
            Net filled shares and whether an order is pending.
        """
        with self.factory() as session:
            return self._bot_exposure(session, user_id, bot_id)

    def reserved_fear_quantity(self, user_id: str, symbol: str, releasing_bot_id: str | None = None) -> tuple[Decimal, Decimal]:
        """Count filled fear-bot shares reserved from unrelated sell orders.

        Args:
            user_id: Account owner.
            symbol: Equity being sold.
            releasing_bot_id: Bot whose own sell may release its reserve.

        Returns:
            Total reserved shares and releasing bot's filled shares.
        """
        with self.factory() as session:
            bots = session.scalars(select(BotRecord).where(
                BotRecord.user_id == user_id,
                BotRecord.environment == self.environment,
                BotRecord.symbol == symbol.upper().strip(),
                BotRecord.strategy_id == "fear-rebound",
            )).all()
            total = Decimal("0")
            releasing = Decimal("0")
            for bot in bots:
                owned, _pending = self._bot_exposure(session, user_id, bot.id)
                if owned < 0:
                    raise ValueError("Fear bot fill-derived position is inconsistent")
                total += owned
                if bot.id == releasing_bot_id:
                    releasing = owned
            return total, releasing

    def update_bot_heartbeat(self, bot_id: str, state: str, error: str | None = None) -> None:
        """Update worker status and append every worker action to bot history.

        Args:
            bot_id: Bot identifier.
            state: Action or state reached by the worker.
            error: Optional safe error detail associated with the action.

        Returns:
            None.
        """
        with self.factory.begin() as session:
            record = session.get(BotRecord, bot_id)
            if record is not None:
                record.last_state = state
                record.last_error = error
                record.last_heartbeat_at = utcnow()
                # Repeated states are meaningful: each row represents one worker
                # evaluation, including actions that produce no order.
                session.add(BotActivityRecord(bot_id=bot_id, event_type=state[:40], detail=error[:1000] if error else None))

    def record_bot_activity(self, bot_id: str, event_type: str, detail: str | None = None) -> None:
        """Append one activity event for a bot in this environment.

        Args:
            bot_id: Bot identifier.
            event_type: Short activity category.
            detail: Safe, user-visible event description.
        """
        with self.factory.begin() as session:
            exists = session.scalar(
                select(BotRecord.id).where(
                    BotRecord.id == bot_id, BotRecord.environment == self.environment
                )
            )
            if exists is not None:
                session.add(
                    BotActivityRecord(bot_id=bot_id, event_type=event_type[:40], detail=detail[:1000] if detail else None)
                )

    def list_bot_activity(self, user_id: str, bot_id: str, limit: int = 100) -> list[BotActivityRecord] | None:
        """List recent activity after checking bot ownership and environment.

        Args:
            user_id: Bot owner.
            bot_id: Bot identifier.
            limit: Maximum number of events to return.

        Returns:
            Newest activity first, or None when the bot is not owned here.
        """
        with self.factory() as session:
            owned = session.scalar(
                select(BotRecord.id).where(
                    BotRecord.id == bot_id,
                    BotRecord.user_id == user_id,
                    BotRecord.environment == self.environment,
                )
            )
            if owned is None:
                return None
            return list(
                session.scalars(
                    select(BotActivityRecord)
                    .where(BotActivityRecord.bot_id == bot_id)
                    .order_by(BotActivityRecord.created_at.desc())
                    .limit(limit)
                ).all()
            )

    def claim_bot(self, bot_id: str, owner: str, lease_seconds: int = 300) -> bool:
        """Atomically claim a running bot until its lease expires.

        Args:
            bot_id: Bot identifier.
            owner: Unique worker process identifier.
            lease_seconds: Lease duration in seconds.

        Returns:
            Whether this worker acquired the bot lease.
        """
        now = utcnow()
        with self.factory.begin() as session:
            result = session.execute(
                update(BotRecord)
                .where(
                    BotRecord.id == bot_id,
                    BotRecord.environment == self.environment,
                    BotRecord.status == "RUNNING",
                    or_(BotRecord.lease_expires_at.is_(None), BotRecord.lease_expires_at <= now),
                )
                .values(lease_owner=owner, lease_expires_at=now + timedelta(seconds=lease_seconds))
            )
            return result.rowcount == 1

    def renew_bot_claim(self, bot_id: str, owner: str, lease_seconds: int = 300) -> bool:
        """Renew a bot lease only while its status and owner still match.

        Args:
            bot_id: Bot identifier.
            owner: Unique worker process identifier.
            lease_seconds: Lease duration in seconds.

        Returns:
            Whether the lease was renewed.
        """
        now = utcnow()
        with self.factory.begin() as session:
            result = session.execute(
                update(BotRecord)
                .where(BotRecord.id == bot_id, BotRecord.environment == self.environment,
                       BotRecord.status == "RUNNING", BotRecord.lease_owner == owner,
                       BotRecord.lease_expires_at > now)
                .values(lease_expires_at=now + timedelta(seconds=lease_seconds))
            )
            return result.rowcount == 1

    def release_bot_claim(self, bot_id: str, owner: str) -> None:
        """Release a bot lease owned by this worker.

        Args:
            bot_id: Bot identifier.
            owner: Unique worker process identifier.
        """
        with self.factory.begin() as session:
            session.execute(
                update(BotRecord).where(BotRecord.id == bot_id, BotRecord.environment == self.environment,
                                        BotRecord.lease_owner == owner)
                .values(lease_owner=None, lease_expires_at=None)
            )

    def last_bot_processed_bar_at(self, bot_id: str) -> datetime | None:
        """Read the last completed daily bar processed by a bot.

        Args:
            bot_id: Bot identifier.

        Returns:
            The stored bar timestamp in UTC, or None before the first evaluation.
        """
        with self.factory() as session:
            value = session.scalar(
                select(BotRecord.last_processed_bar_at).where(
                    BotRecord.id == bot_id, BotRecord.environment == self.environment
                )
            )
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    def mark_bot_bar_processed(self, bot_id: str, owner: str, timestamp: datetime) -> bool:
        """Persist a processed bar only for the active worker lease.

        Args:
            bot_id: Bot identifier.
            owner: Unique worker claim token.
            timestamp: Completed bar timestamp.

        Returns:
            Whether the bot still owned an active lease and was updated.
        """
        now = utcnow()
        normalized = timestamp.replace(tzinfo=UTC) if timestamp.tzinfo is None else timestamp.astimezone(UTC)
        with self.factory.begin() as session:
            result = session.execute(
                update(BotRecord)
                .where(
                    BotRecord.id == bot_id, BotRecord.environment == self.environment,
                    BotRecord.status == "RUNNING", BotRecord.lease_owner == owner,
                    BotRecord.lease_expires_at > now,
                    or_(BotRecord.last_processed_bar_at.is_(None), BotRecord.last_processed_bar_at < normalized),
                )
                .values(last_processed_bar_at=normalized)
            )
            return result.rowcount == 1

    def bot_claim_is_active(self, bot_id: str, owner: str) -> bool:
        """Check that a running bot still has the caller's unexpired lease.

        Args:
            bot_id: Bot identifier.
            owner: Unique worker process identifier.

        Returns:
            Whether the claim remains active.
        """
        now = utcnow()
        with self.factory() as session:
            return session.scalar(
                select(BotRecord.id).where(
                    BotRecord.id == bot_id, BotRecord.environment == self.environment,
                    BotRecord.status == "RUNNING", BotRecord.lease_owner == owner,
                    BotRecord.lease_expires_at > now,
                )
            ) is not None

    def create_bot(self, user_id: str, name: str, strategy_id: str, symbol: str, parameters: dict[str, object]) -> BotRecord:
        """Persist a stopped bot in this trading environment.

        Args:
            user_id: Bot owner.
            name: Display name.
            strategy_id: Strategy identifier.
            symbol: Market symbol.
            parameters: Strategy parameters.

        Returns:
            Persisted bot.
        """
        with self.factory.begin() as session:
            record = BotRecord(user_id=user_id, name=name.strip(), strategy_id=strategy_id, symbol=symbol.upper().strip(), parameters_json=json.dumps(parameters, default=str), environment=self.environment, status="STOPPED")
            session.add(record)
            session.flush()
            session.add(BotActivityRecord(bot_id=record.id, event_type="CREATED", detail=f"{record.symbol} · {record.strategy_id}"))
            return record

    def edit_bot(self, user_id: str, bot_id: str, name: str, strategy_id: str, symbol: str, parameters: dict[str, object]) -> BotRecord | None:
        """Update a stopped bot owned by the user in this trading environment.

        Args:
            user_id: Bot owner.
            bot_id: Bot identifier.
            name: Display name.
            strategy_id: Strategy identifier.
            symbol: Market symbol.
            parameters: Complete bot configuration.

        Returns:
            The updated bot, or none when it is not owned by the user.

        Raises:
            ValueError: If the bot is currently running.
        """
        with self.factory.begin() as session:
            record = session.scalar(select(BotRecord).where(
                BotRecord.id == bot_id, BotRecord.user_id == user_id, BotRecord.environment == self.environment,
            ))
            if record is None:
                return None
            if record.status == "RUNNING":
                raise ValueError("Stop the bot before editing its configuration")
            record.name = name.strip()
            record.strategy_id = strategy_id
            record.symbol = symbol.upper().strip()
            record.parameters_json = json.dumps(parameters, default=str)
            session.add(BotActivityRecord(bot_id=record.id, event_type="UPDATED", detail=f"{record.symbol} · {record.strategy_id}"))
            return record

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
        """Set one owner's bot status in this environment.

        Args:
            user_id: Bot owner.
            bot_id: Bot identifier.
            status: New bot status.

        Returns:
            Updated bot or None when it is not owned here.
        """
        with self.factory.begin() as session:
            record = session.scalar(select(BotRecord).where(BotRecord.user_id == user_id, BotRecord.id == bot_id, BotRecord.environment == self.environment))
            if record is None:
                return None
            if status != "RUNNING" and record.strategy_id == "fear-rebound":
                owned, pending = self._bot_exposure(session, user_id, bot_id)
                if owned > 0 or pending:
                    raise ValueError("Close the bot's filled position and settle pending orders before stopping it")
            record.status = status
            record.last_error = None
            if status != "RUNNING":
                record.lease_owner = None
                record.lease_expires_at = None
            session.flush()
            session.add(BotActivityRecord(bot_id=bot_id, event_type="STARTED" if status == "RUNNING" else "STOPPED"))
            return record

    def set_risk_profile(self, user_id: str, limits: tuple[Decimal, Decimal, Decimal]) -> None:
        """Store a user's risk limits.

        Args:
            user_id: Profile owner.
            limits: Maximum notional, position percent, and quantity.
        """
        with self.factory.begin() as session:
            record = session.scalar(select(RiskProfileRecord).where(RiskProfileRecord.user_id == user_id))
            if record is None:
                record = RiskProfileRecord(user_id=user_id, max_order_notional=limits[0], max_position_percent=limits[1], max_order_quantity=limits[2])
                session.add(record)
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

    def pending_orders(self, user_id: str | None = None) -> list[tuple[str, Order]]:
        """List unsettled orders, including intents without a broker ID.

        Args:
            user_id: Restrict to the broker account owner when provided.

        Returns:
            Owner and order for every unsettled order in this environment.
        """
        with self.factory() as session:
            statement = select(AccountRecord.user_id, OrderRecord).join(OrderRecord).where(
                AccountRecord.environment == self.environment,
                OrderRecord.status.in_([OrderStatus.SUBMITTED.value, OrderStatus.UNKNOWN.value]),
            )
            if user_id is not None:
                statement = statement.where(AccountRecord.user_id == user_id)
            rows = session.execute(statement).all()
            return [(user_id, self._to_domain(order)) for user_id, order in rows]

    def save_intent(self, user_id: str, order: Order, account: Account, risk_reasons: tuple[str, ...] = ()) -> None:
        """Commit an uncertain order intent before any broker network call.

        Args:
            user_id: Authenticated account owner.
            order: Risk-approved order with a stable client order ID.
            account: Local account snapshot for the selected environment.
            risk_reasons: Risk service findings to audit with the intent.
        """
        order.status = OrderStatus.UNKNOWN
        self.save(user_id, order, account, "order.intent", risk_approved=True, risk_reasons=risk_reasons)

    def record_submission(self, user_id: str, order: Order) -> None:
        """Persist broker acknowledgement or an unresolved submission outcome.

        Args:
            user_id: Authenticated account owner.
            order: Order carrying its current broker ID and status.
        """
        account, _ = self.load_account(user_id)
        self.save(user_id, order, account, "order.submission")

    def apply_fill(self, user_id: str, order: Order, cumulative_quantity: Decimal,
                   cumulative_average_price: Decimal, execution_id: str | None) -> None:
        """Apply only newly observed broker fill value in one transaction.

        Args:
            user_id: Authenticated account owner.
            order: Previously persisted order.
            cumulative_quantity: Broker's total filled quantity for this order.
            cumulative_average_price: Broker's average price across all fills.
            execution_id: Broker execution reference when available.

        Raises:
            ValueError: Broker fill regresses, exceeds the order, or exceeds a sell position.
        """
        if cumulative_quantity <= 0 or cumulative_average_price <= 0:
            raise ValueError("Broker fill quantity and price must be positive")
        with self.factory.begin() as session:
            account_record = self._account_record(session, user_id)
            record = session.scalar(select(OrderRecord).where(
                OrderRecord.id == order.id, OrderRecord.account_id == account_record.id,
            ).with_for_update())
            if record is None:
                raise ValueError("Order is not in this account")
            previous_quantity = record.filled_quantity or Decimal("0")
            if cumulative_quantity < previous_quantity or cumulative_quantity > record.quantity:
                raise ValueError("Broker fill quantity is inconsistent")
            if cumulative_quantity == previous_quantity:
                return
            previous_value = previous_quantity * (record.filled_average_price or Decimal("0"))
            cumulative_value = cumulative_quantity * cumulative_average_price
            delta_quantity = cumulative_quantity - previous_quantity
            delta_value = cumulative_value - previous_value
            if delta_value <= 0:
                raise ValueError("Broker cumulative fill value is inconsistent")
            delta_price = delta_value / delta_quantity
            position = session.scalar(select(PositionRecord).where(
                PositionRecord.account_id == account_record.id,
                PositionRecord.symbol == record.symbol,
            ).with_for_update())
            if record.side == Side.BUY.value:
                if position is None:
                    position = PositionRecord(account_id=account_record.id, symbol=record.symbol,
                                              quantity=Decimal("0"), average_entry_price=Decimal("0"))
                    session.add(position)
                old_cost = position.quantity * position.average_entry_price
                position.quantity += delta_quantity
                position.average_entry_price = (old_cost + delta_value) / position.quantity
                account_record.cash -= delta_value
            else:
                if position is None or position.quantity < delta_quantity:
                    raise ValueError("Broker sell fill exceeds recorded position")
                position.quantity -= delta_quantity
                account_record.cash += delta_value
                if position.quantity == 0:
                    session.delete(position)
            record.filled_quantity = cumulative_quantity
            record.filled_average_price = cumulative_average_price
            record.status = (OrderStatus.FILLED.value if cumulative_quantity == record.quantity
                             else OrderStatus.SUBMITTED.value)
            # Alpaca's order ID can be the only execution reference; the cumulative
            # quantity distinguishes successive partial-fill observations.
            fill_key = f"{record.client_order_id}:{cumulative_quantity}"
            session.add(ExecutionRecord(order_id=record.id, quantity=delta_quantity,
                                        price=delta_price, broker_execution_id=fill_key))
            session.add(CashFlowRecord(account_id=account_record.id, order_id=record.id,
                                       amount=(-delta_value if record.side == Side.BUY.value else delta_value),
                                       reason="execution"))
            session.add(OrderEventRecord(order_id=record.id, status=record.status,
                                         detail=f"Cumulative broker fill {cumulative_quantity}"))
            if record.idempotency_key.startswith("bot:"):
                bot_id = record.idempotency_key.split(":", 2)[1]
                bot = session.scalar(
                    select(BotRecord).where(
                        BotRecord.id == bot_id,
                        BotRecord.user_id == user_id,
                        BotRecord.environment == self.environment,
                    )
                )
                if bot is not None:
                    session.add(
                        BotActivityRecord(
                            bot_id=bot.id,
                            event_type="ORDER_FILL",
                            detail=f"Cumulative fill {cumulative_quantity} at average price {cumulative_average_price}.",
                        )
                    )
            session.add(PortfolioSnapshotRecord(account_id=account_record.id,
                                                cash=account_record.cash, equity=account_record.cash))
            session.add(AuditLogRecord(user_id=user_id, event_type="order.filled",
                                       resource_id=record.id, detail=record.status))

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
        """Persist order state while protecting connected fill accounting.

        Args:
            user_id: Account owner.
            order: Order state to persist.
            account: Current local account snapshot.
            event_type: Audit event category.
            risk_approved: Optional centralized risk decision.
            risk_reasons: Risk findings for the audit record.
        """
        with self.factory.begin() as session:
            account_record = self._account_record(session, user_id)
            existing = session.get(OrderRecord, order.id)
            preserve_ledger = (self.environment in {"PAPER", "LIVE"} and existing is not None
                               and existing.filled_quantity > 0)
            if not preserve_ledger:
                account_record.cash = account.cash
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
                if existing.account_id != account_record.id:
                    raise ValueError("Order is not in this account")
                if existing.filled_quantity > order.filled_quantity:
                    order.filled_quantity = existing.filled_quantity
                    order.filled_average_price = existing.filled_average_price
                if existing.status in {OrderStatus.FILLED.value, OrderStatus.CANCELED.value,
                                       OrderStatus.REJECTED.value}:
                    order.status = OrderStatus(existing.status)
                existing.status = order.status.value
                existing.broker_order_id = order.broker_order_id or existing.broker_order_id
                existing.filled_quantity = order.filled_quantity
                existing.filled_average_price = order.filled_average_price
                existing.rejection_reason = order.rejection_reason
            if not preserve_ledger:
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
            if order.idempotency_key.startswith("bot:"):
                bot_id = order.idempotency_key.split(":", 2)[1]
                bot = session.scalar(
                    select(BotRecord).where(
                        BotRecord.id == bot_id,
                        BotRecord.user_id == user_id,
                        BotRecord.environment == self.environment,
                    )
                )
                if bot is not None:
                    detail = (
                        f"Order {order.id}: {order.side.value} {order.quantity} {order.symbol}, "
                        f"status {order.status.value}, risk {('approved' if risk_approved else 'rejected') if risk_approved is not None else 'pending'}."
                    )
                    if risk_reasons:
                        detail += f" {'; '.join(risk_reasons)}."
                    if order.rejection_reason:
                        detail += f" {order.rejection_reason}"
                    session.add(BotActivityRecord(bot_id=bot.id, event_type="ORDER_RESULT", detail=detail))
            if self.environment == "SIMULATION" and order.status is OrderStatus.FILLED and order.filled_average_price is not None:
                execution_id = f"{order.id}:fill"
                if session.scalar(select(ExecutionRecord).where(ExecutionRecord.order_id == order.id, ExecutionRecord.broker_execution_id == (order.broker_order_id or execution_id))) is None:
                    session.add(ExecutionRecord(order_id=order.id, quantity=order.filled_quantity,
                                                price=order.filled_average_price,
                                                broker_execution_id=order.broker_order_id or execution_id))
                    signed_value = order.filled_quantity * order.filled_average_price
                    session.add(CashFlowRecord(account_id=account_record.id, order_id=order.id, amount=(-signed_value if order.side is Side.BUY else signed_value), reason="execution"))
            if risk_approved is not None:
                session.add(RiskEventRecord(user_id=user_id, order_id=order.id, approved=risk_approved, reasons="; ".join(risk_reasons) or None))
            session.add(PortfolioSnapshotRecord(account_id=account_record.id, cash=account_record.cash, equity=account_record.cash,))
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
