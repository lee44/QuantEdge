import asyncio
import sys
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from workers.tasks import evaluate_persisted_bots

# Allow this module to be started directly from VS Code's "Run Python File".
# When Python executes app/main.py, it puts app/ on sys.path instead of the
# backend directory that contains the app package.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.auth import router as auth_router
from app.api.router import router
from app.api.simulations import router as simulations_router
from app.brokers.alpaca_paper import AlpacaPaperAdapter
from app.brokers.base import BrokerAdapter
from app.brokers.simulation import SimulatedBroker
from app.core.config import get_settings
from app.database import create_database_engine, create_session_factory, initialize_database
from app.market_data.cache import QuoteCache
from app.market_data.huggingface import HuggingFaceMarketData
from app.market_data.simulation import SimulatedMarketData
from app.market_data.alpaca_paper import AlpacaPaperMarketData
from app.market_data.base import MarketData
from app.realtime import EventHub
from app.repositories.trading import TradingRepository
from app.risk.service import RiskService
from app.services.auth import AuthService
from app.services.trading import TradingService
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    # Build all application-scoped dependencies once per process. Routes access
    # these shared services through app.state rather than constructing their own
    # database sessions, market-data providers, brokers, or risk policies.

    settings = get_settings()
    events = EventHub(settings.redis_url)
    engine = create_database_engine(settings.database_url)
    initialize_database(engine)
    session_factory = create_session_factory(engine)
    simulated_market_data = SimulatedMarketData()
    market_data: MarketData = HuggingFaceMarketData(settings.huggingface_market_data_path, simulated_market_data) if settings.huggingface_market_data_path else simulated_market_data
    risk = RiskService(
        max_order_notional=Decimal(settings.max_order_notional),
        max_position_percent=Decimal(settings.max_position_percent),
        max_order_quantity=Decimal(settings.max_order_quantity),
    )
    app.state.events = events
    app.state.session_factory = session_factory
    app.state.settings = settings
    app.state.market_data = market_data
    app.state.quote_cache = QuoteCache(settings.redis_url, settings.quote_max_age_seconds)
    app.state.risk = risk
    app.state.auth = AuthService(session_factory, settings.session_ttl_hours)
    # Simulation is the safe default and does not require external credentials.
    # Paper mode is selected only by backend configuration, never by a frontend
    # control, and uses a separate repository environment for its ledger records.
    broker: BrokerAdapter = SimulatedBroker()
    environment = "SIMULATION"
    if settings.trading_mode == "paper":
        broker = AlpacaPaperAdapter(api_key=settings.alpaca_api_key or "", secret_key=settings.alpaca_secret_key or "")
        market_data = AlpacaPaperMarketData(settings.alpaca_api_key or "", settings.alpaca_secret_key or "")
        app.state.market_data = market_data
        environment = "PAPER"
    app.state.trading = TradingService(market_data, broker, risk, TradingRepository(session_factory, environment), events.publish, environment=environment)

    async def evaluate_bots_periodically() -> None:
        # Keep periodic bot evaluation in the application event loop so it is
        # cancelled together with the FastAPI lifespan.
        """Evaluate bots periodically."""
        while True:
            await asyncio.sleep(60)
            if environment in {"SIMULATION", "PAPER"}:
                await evaluate_persisted_bots(app.state.trading)

    app.state.bot_task = asyncio.create_task(evaluate_bots_periodically())
    if environment == "PAPER":
        # Reconcile immediately on startup so persisted orders are not treated
        # as settled merely because the process was restarted.
        app.state.trading.reconcile()

        async def poll_paper_orders() -> None:
            # Broker fills, not submission responses, establish execution. A
            # failed poll therefore leaves the order unsettled for the next one.
            """Poll paper orders."""
            while True:
                await asyncio.sleep(5)
                try:
                    app.state.trading.reconcile()
                except Exception:
                    # Keep polling; an unavailable broker must not mark an order filled.
                    continue

        app.state.paper_poll_task = asyncio.create_task(poll_paper_orders())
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
