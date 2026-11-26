import sys
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

# Allow this module to be started directly from VS Code's "Run Python File".
# When Python executes app/main.py, it puts app/ on sys.path instead of the
# backend directory that contains the app package.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.router import router
from app.brokers.simulation import SimulatedBroker
from app.core.config import get_settings
from app.market_data.simulation import SimulatedMarketData
from app.realtime import EventHub
from app.risk.service import RiskService
from app.services.trading import TradingService
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    settings = get_settings()
    events = EventHub()
    market_data = SimulatedMarketData()
    risk = RiskService(max_order_notional=Decimal(settings.max_order_notional), max_position_percent=Decimal(settings.max_position_percent), max_order_quantity=Decimal(settings.max_order_quantity))
    app.state.events = events
    app.state.market_data = market_data
    app.state.risk = risk
    app.state.trading = TradingService(market_data, SimulatedBroker(), risk, events.publish)
    yield


settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["*"])
app.include_router(router, prefix="/api/v1")


@app.websocket("/api/v1/ws")
async def websocket_events(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        async for event in websocket.app.state.events.subscribe():
            await websocket.send_json(event)
    except WebSocketDisconnect:
        return


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
