"""User-owned trading environment preference and availability."""

from collections.abc import Awaitable, Callable
from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.brokers.alpaca_paper import AlpacaBrokerAdapter
from app.brokers.base import BrokerAdapter
from app.market_data.base import MarketData
from app.models import UserRecord
from app.repositories.trading import TradingRepository
from app.risk.service import RiskService
from app.services.credentials import CredentialService, CredentialUnavailable
from app.services.trading import TradingService

TradingEnvironment = Literal["SIMULATION", "PAPER", "LIVE"]


class EnvironmentUnavailable(Exception):
    """Raised when a requested trading environment cannot be selected."""

    def __init__(self, detail: str, status_code: int = 409) -> None:
        """Retain a safe public reason and response status.

        Args:
            detail: Safe error message without credential values.
            status_code: HTTP status to report at the API boundary.
        """
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


class TradingEnvironmentService:
    """Manage a user's selected environment independently from process startup."""

    def __init__(self, factory: sessionmaker[Session], credentials: CredentialService,
                 live_enabled: bool, requested_mode: str = "simulation") -> None:
        """Configure preference persistence and the operator live gate.

        Args:
            factory: Database session factory.
            credentials: User-scoped encrypted credential service.
            live_enabled: Operator's backend live trading gate.
            requested_mode: Mode requested by legacy process configuration.
        """
        self.factory = factory
        self.credentials = credentials
        self.live_enabled = live_enabled
        self.requested_mode = requested_mode

    def selected(self, user_id: str) -> TradingEnvironment:
        """Read the current user's persisted environment.

        Args:
            user_id: Authenticated user identifier.

        Returns:
            The selected environment, defaulting safely to simulation.
        """
        with self.factory() as session:
            selected = session.scalar(select(UserRecord.selected_environment).where(UserRecord.id == user_id))
        return cast(TradingEnvironment, selected) if selected in {"SIMULATION", "PAPER", "LIVE"} else "SIMULATION"

    def live_orders_enabled(self, user_id: str) -> bool:
        """Read whether this user has explicitly enabled live order submission.

        Args:
            user_id: Authenticated user identifier.

        Returns:
            Whether live order submission is enabled for this user.
        """
        with self.factory() as session:
            enabled = session.scalar(select(UserRecord.live_orders_enabled).where(UserRecord.id == user_id))
        return bool(enabled)

    def set_live_orders_enabled(self, user_id: str, enabled: bool) -> dict[str, object]:
        """Set the user's live order gate after verifying their live account.

        Args:
            user_id: Authenticated user identifier.
            enabled: Whether to permit live order submissions.

        Returns:
            Refreshed environment status.

        Raises:
            EnvironmentUnavailable: Live access is not enabled or verified.
        """
        if enabled:
            if not self.live_enabled:
                raise EnvironmentUnavailable("Live trading is disabled by backend configuration", 403)
            self._verify_broker(user_id, "LIVE")
        with self.factory.begin() as session:
            user = session.get(UserRecord, user_id)
            if user is None:
                raise EnvironmentUnavailable("User is unavailable", 401)
            user.live_orders_enabled = enabled
        return self.status(user_id)

    def _broker(self, user_id: str, environment: TradingEnvironment) -> AlpacaBrokerAdapter:
        """Create the selected user's broker with environment-specific credentials.

        Args:
            user_id: Authenticated user identifier.
            environment: Connected environment to access.

        Returns:
            A broker bound to the supplied credentials and environment.

        Raises:
            EnvironmentUnavailable: Credentials are missing or unusable.
        """
        prefix = "alpaca_paper" if environment == "PAPER" else "alpaca_live"
        try:
            api_key = self.credentials.get(user_id, f"{prefix}_api_key")
            secret_key = self.credentials.get(user_id, f"{prefix}_secret_key")
        except CredentialUnavailable as exc:
            raise EnvironmentUnavailable(str(exc), 503) from exc
        if not api_key or not secret_key:
            raise EnvironmentUnavailable(f"{environment.title()} trading credentials are incomplete")
        try:
            return AlpacaBrokerAdapter(api_key=api_key, secret_key=secret_key, paper=environment == "PAPER")
        except Exception as exc:
            raise EnvironmentUnavailable("Unable to initialize the broker connection", 503) from exc

    def _verify_broker(self, user_id: str, environment: TradingEnvironment) -> tuple[AlpacaBrokerAdapter, str]:
        """Verify current broker access and its bound account identity.

        Args:
            user_id: Authenticated user identifier.
            environment: Connected environment to verify.

        Returns:
            Verified broker and provider account identifier.

        Raises:
            EnvironmentUnavailable: The provider is unreachable or the account changed.
        """
        broker = self._broker(user_id, environment)
        try:
            broker_account_id = broker.account_id()
        except Exception as exc:
            raise EnvironmentUnavailable("Unable to verify the broker account", 503) from exc
        bound = TradingRepository(self.factory, environment).bound_broker_account(user_id)
        if bound is not None and bound != broker_account_id:
            raise EnvironmentUnavailable("Broker credentials identify a different account")
        return broker, broker_account_id

    def status(self, user_id: str) -> dict[str, object]:
        """Describe mode readiness without revealing any saved credential.

        Args:
            user_id: Authenticated user identifier.

        Returns:
            Current selection, credential flags, and availability flags.
        """
        flags = self.credentials.status(user_id)
        paper_configured = flags["alpaca_paper_api_key"] and flags["alpaca_paper_secret_key"]
        live_configured = flags["alpaca_live_api_key"] and flags["alpaca_live_secret_key"]
        paper_available = False
        paper_reason: str | None = None
        live_available = False
        if paper_configured:
            try:
                self._verify_broker(user_id, "PAPER")
                paper_available = True
            except EnvironmentUnavailable as exc:
                paper_reason = exc.detail
        if live_configured and self.live_enabled:
            try:
                self._verify_broker(user_id, "LIVE")
                live_available = True
            except EnvironmentUnavailable:
                pass
        selected = self.selected(user_id)
        selected_available = (selected == "SIMULATION" or
                              (selected == "PAPER" and paper_available) or
                              (selected == "LIVE" and live_available))
        return {
            "selected": selected,
            "active": selected_available,
            "paper_configured": paper_configured,
            "live_configured": live_configured,
            "live_enabled": self.live_enabled,
            "live_orders_enabled": self.live_orders_enabled(user_id),
            "paper_available": paper_available,
            "paper_reason": paper_reason,
            "live_available": live_available,
            "reason": ("The selected broker is unavailable; orders are blocked until access is restored or you switch to Simulation."
                       if not selected_available else
                       "Verify saved broker credentials and account access before selecting a connected environment."
                       if not paper_available or not live_available else None),
        }

    def select(self, user_id: str, environment: TradingEnvironment) -> dict[str, object]:
        """Persist a connected selection after broker account verification.

        Args:
            user_id: Authenticated user identifier.
            environment: Requested trading environment.

        Returns:
            Updated status without credentials.

        Raises:
            EnvironmentUnavailable: The requested broker mode is not ready.
        """
        previous = self.selected(user_id)
        if previous != environment:
            repository = TradingRepository(self.factory, previous)
            for bot in repository.list_bots(user_id):
                if bot.environment != previous or bot.strategy_id != "fear-rebound":
                    continue
                owned, pending = repository.bot_exposure(user_id, bot.id)
                if owned != 0 or pending:
                    raise EnvironmentUnavailable(
                        "Close the fear rebound bot position and settle its orders before switching environments"
                    )
        if environment == "LIVE" and not self.live_enabled:
            raise EnvironmentUnavailable("Live trading is disabled by backend configuration", 403)
        if environment in {"PAPER", "LIVE"}:
            broker, broker_account_id = self._verify_broker(user_id, environment)
            try:
                account = broker.account()
            except Exception as exc:
                raise EnvironmentUnavailable("Unable to verify broker funds and positions", 503) from exc
            try:
                TradingRepository(self.factory, environment).bind_broker_account(user_id, broker_account_id, account)
            except ValueError as exc:
                raise EnvironmentUnavailable(str(exc)) from exc
            with self.factory.begin() as session:
                user = session.get(UserRecord, user_id)
                if user is None:
                    raise EnvironmentUnavailable("User is unavailable", 401)
                user.selected_environment = environment
            return self.status(user_id)
        with self.factory.begin() as session:
            user = session.get(UserRecord, user_id)
            if user is None:
                raise EnvironmentUnavailable("User is unavailable", 401)
            user.selected_environment = "SIMULATION"
        return self.status(user_id)

    def resolve(self, user_id: str, market_data: MarketData, risk: RiskService,
                publish: Callable[[dict[str, object]], Awaitable[None]]) -> TradingService:
        """Resolve a trading service for one user's selected environment.

        Args:
            user_id: Authenticated user identifier.
            market_data: Simulation market data service.
            risk: Fresh request-scoped risk service.
            publish: Event publisher.

        Returns:
            Trading service isolated by user and environment.

        Raises:
            EnvironmentUnavailable: Selected connected account cannot be verified.
        """
        return self.resolve_environment(user_id, self.selected(user_id), market_data, risk, publish)

    def resolve_environment(self, user_id: str, environment: TradingEnvironment,
                            market_data: MarketData, risk: RiskService,
                            publish: Callable[[dict[str, object]], Awaitable[None]],
                            *, for_reconciliation: bool = False) -> TradingService:
        """Resolve one user's broker and ledger for a fixed environment.

        Args:
            user_id: Authenticated user identifier.
            environment: Ledger and broker environment to resolve.
            market_data: Simulation market data service.
            risk: Fresh risk service.
            publish: Event publisher.
            for_reconciliation: Permit recovery of historical Live orders after disabling new Live trades.

        Returns:
            Isolated service for this user and environment.

        Raises:
            EnvironmentUnavailable: The connected account cannot be verified.
        """
        if environment == "LIVE" and not self.live_enabled and not for_reconciliation:
            raise EnvironmentUnavailable("Live trading is disabled by backend configuration", 403)
        if environment == "SIMULATION":
            from app.brokers.simulation import SimulatedBroker
            broker: BrokerAdapter = SimulatedBroker()
        else:
            broker, broker_account_id = self._verify_broker(user_id, environment)
            bound = TradingRepository(self.factory, environment).bound_broker_account(user_id)
            if bound != broker_account_id:
                raise EnvironmentUnavailable("Broker account is not bound to this user")
        return TradingService(
            market_data, broker, risk, TradingRepository(self.factory, environment), publish,
            environment=environment,
            selection_guard=(lambda owner, mode: self.selected(owner) == mode and (mode != "LIVE" or self.live_orders_enabled(owner))) if not for_reconciliation else None,
        )
