import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import uuid4

# Allow this module to be started directly from VS Code's "Run Python File".
# When Python executes app/main.py, it puts app/ on sys.path instead of the
# backend directory that contains the app package.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.auth import router as auth_router
from app.api.credentials import router as credentials_router
from app.api.router import router
from app.api.simulations import router as simulations_router
from app.api.trading_environment import router as trading_environment_router
from app.brokers.base import BrokerAdapter
from app.brokers.simulation import SimulatedBroker
from app.core.config import get_settings
from app.database import create_database_engine, create_session_factory, initialize_database
from app.market_data.base import MarketData
from app.market_data.cache import QuoteCache
from app.market_data.huggingface import HuggingFaceMarketData
from app.market_data.simulation import SimulatedMarketData
from app.realtime import EventHub
from app.repositories.trading import TradingRepository
from app.risk.service import RiskService
from app.services.auth import AuthService
from app.services.credentials import CredentialService
from app.services.trading import TradingService
from app.services.trading_environment import TradingEnvironmentService
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from workers.tasks import evaluate_persisted_bots

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    """Start and stop application services in the effective safe environment.

    Args:
        app: FastAPI instance receiving shared services.

    Yields:
        Control to serve requests while application resources are active.
    """
    # Build all application-scoped dependencies once per process. Routes access
    # these shared services through app.state rather than constructing their own
    # database sessions, market-data providers, brokers, or risk policies.

    settings = get_settings()
    if settings.trading_mode != "simulation":
        # The legacy process-wide broker can expose one account to other users.
        # Keep the app usable in simulation while connected modes are closed.
        logger.warning("Requested %s trading is unavailable; starting in simulation", settings.trading_mode)
    events = EventHub(settings.redis_url)
    engine = create_database_engine(settings.database_url)
    initialize_database(engine)
    session_factory = create_session_factory(engine)
    simulated_market_data = SimulatedMarketData()
    market_data: MarketData = HuggingFaceMarketData(settings.huggingface_market_data_path, simulated_market_data) if settings.huggingface_market_data_path else simulated_market_data

    def risk_service() -> RiskService:
        """Create independent mutable risk state for a request or reconciliation.

        Returns:
            Risk service with operator limits.
        """
        return RiskService(
            max_order_notional=Decimal(settings.max_order_notional),
            max_position_percent=Decimal(settings.max_position_percent),
            max_order_quantity=Decimal(settings.max_order_quantity),
        )

    risk = risk_service()
    app.state.events = events
    app.state.session_factory = session_factory
    app.state.settings = settings
    app.state.market_data = market_data
    app.state.quote_cache = QuoteCache(settings.redis_url, settings.quote_max_age_seconds)
    app.state.risk = risk
    app.state.auth = AuthService(session_factory, settings.session_ttl_hours)
    app.state.credentials = CredentialService(session_factory, settings.credential_encryption_key.get_secret_value() if settings.credential_encryption_key else None)
    app.state.trading_environments = TradingEnvironmentService(session_factory, app.state.credentials, settings.live_trading_enabled, settings.trading_mode)

    def trading_for(user_id: str) -> TradingService:
        """Resolve an authenticated user's currently selected trading service.

        Args:
            user_id: Authenticated user identifier.

        Returns:
            Isolated service for that user's selected environment.
        """
        return app.state.trading_environments.resolve(user_id, market_data, risk_service(), events.publish)

    app.state.trading_for = trading_for
    # Simulation is the safe default and does not require external credentials.
    broker: BrokerAdapter = SimulatedBroker()
    environment = "SIMULATION"
    app.state.trading = TradingService(market_data, broker, risk, TradingRepository(session_factory, environment), events.publish, environment=environment)
    worker_owner = f"bot-worker:{uuid4()}"

    async def evaluate_bots_periodically() -> None:
        # Keep periodic bot evaluation in the application event loop so it is
        # cancelled together with the FastAPI lifespan.
        """Evaluate bots periodically."""
        while True:
            await asyncio.sleep(60)
            await evaluate_persisted_bots(
                app.state.trading,
                owner=worker_owner,
                selected_environment=lambda owner: app.state.trading_environments.selected(owner),
                credentials=app.state.credentials,
                settings=settings,
            )
            # Connected workers are resolved per user so credentials, broker
            # account binding, ledger, and selection checks cannot cross users.
            for connected_environment in ("PAPER", "LIVE"):
                repository = TradingRepository(session_factory, connected_environment)
                owners = {bot.user_id for bot in repository.list_running_bots()}
                for user_id in owners:
                    try:
                        service = app.state.trading_environments.resolve_environment(user_id, connected_environment, market_data, risk_service(), events.publish)
                        await evaluate_persisted_bots(
                            service,
                            owner=worker_owner,
                            selected_environment=lambda owner: app.state.trading_environments.selected(owner),
                            credentials=app.state.credentials,
                            settings=settings,
                        )
                    except Exception:
                        # A single unavailable account must not affect other users.
                        logger.warning("Connected bot evaluation failed for %s", user_id)

    if settings.bot_worker_enabled:
        app.state.bot_task = asyncio.create_task(evaluate_bots_periodically())

    async def poll_connected_orders() -> None:
        """Recover each user's pending broker orders in their original environment."""
        connected_environments: tuple[Literal["PAPER", "LIVE"], ...] = ("PAPER", "LIVE")
        while True:
            for connected_environment in connected_environments:
                try:
                    pending = TradingRepository(session_factory, connected_environment).pending_orders()
                except Exception:
                    logger.warning("Unable to list pending %s orders", connected_environment)
                    continue
                for user_id in {owner for owner, _ in pending}:
                    try:
                        service = app.state.trading_environments.resolve_environment(
                            user_id,
                            connected_environment,
                            market_data,
                            risk_service(),
                            events.publish,
                            for_reconciliation=True,
                        )
                        await asyncio.to_thread(service.reconcile, user_id)
                    except Exception:
                        # Keep uncertain orders pending for the next verified poll.
                        logger.warning("Connected order reconciliation failed for %s", connected_environment)
            await asyncio.sleep(5)

    app.state.paper_poll_task = asyncio.create_task(poll_connected_orders())
    if settings.bootstrap_admin_email and settings.bootstrap_admin_password and not app.state.auth.has_users():
        app.state.auth.bootstrap_admin(settings.bootstrap_admin_email, settings.bootstrap_admin_password)
    yield
    # Stop background work before releasing the database engine they may use.
    # Cancellation is sufficient here because both tasks await asyncio.sleep.
    if hasattr(app.state, "paper_poll_task"):
        app.state.paper_poll_task.cancel()
    if hasattr(app.state, "bot_task"):
        app.state.bot_task.cancel()
    engine.dispose()


settings = get_settings()
fastapi_app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
fastapi_app.include_router(router, prefix="/api/v1")
fastapi_app.include_router(simulations_router, prefix="/api/v1")
fastapi_app.include_router(auth_router, prefix="/api/v1")
fastapi_app.include_router(credentials_router, prefix="/api/v1")
fastapi_app.include_router(trading_environment_router, prefix="/api/v1")

# Keep CORS outside FastAPI's error middleware so even an unexpected 500 response
# remains readable by an allowed browser origin. Otherwise the browser replaces the
# useful backend response with a misleading "blocked by CORS policy" error.
app = CORSMiddleware(
    app=fastapi_app,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)


@fastapi_app.websocket("/api/v1/ws")
async def websocket_events(websocket: WebSocket) -> None:
    user = websocket.app.state.auth.authenticate(websocket.cookies.get("qe_session"))
    if user is None:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    try:
        async for event in websocket.app.state.events.subscribe(websocket.query_params.get("last_event_id")):
            if event.get("user_id") not in (None, user.id):
                continue
            await websocket.send_json(event)
    except WebSocketDisconnect:
        return


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
