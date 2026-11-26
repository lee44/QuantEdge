# QuantEdge AI

QuantEdge AI is a safety-first, full-stack algorithmic trading workspace. The current implementation is an initial vertical slice that runs entirely in deterministic simulation: quotes, risk validation, order execution, account balances, positions, order history, kill-switch controls, and real-time event delivery work without brokerage credentials or real money.

> This software is experimental. It is not investment advice and is not ready for live trading. Simulated fills do not model liquidity, slippage, gaps, fees, or exchange behavior.

## What works today

- Responsive institutional-style Next.js dashboard and order ticket
- Deterministic AAPL, MSFT, NVDA, SPY, and TSLA quote provider
- Decimal-safe simulated cash and position accounting
- Market and marketable/non-marketable limit orders
- Central risk path with buying power, notional, quantity, concentration, long-only, and kill-switch checks
- Idempotency-key duplicate suppression
- Explicit order states, fills, cancellation, order history, and portfolio updates
- FastAPI OpenAPI API and bounded WebSocket event queues
- Liveness/readiness endpoints
- Backend tests and reproducible Docker definitions

Persistence, authentication, real brokerage integration, Celery automation, backtesting, strategies, screeners, AI/ML, and cloud infrastructure remain later phases. See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Architecture

```text
Next.js UI --REST/WebSocket--> FastAPI application
                                  |
                 +----------------+-----------------+
                 |                |                 |
          Simulated market   Risk service    Order service
                                                    |
                                            Simulated broker
                                                    |
                                           Account/positions
```

The API owns all risk and brokerage operations. The frontend has no brokerage credentials. Strategies will propose orders but will not be allowed to call a broker directly.

## Local development

Prerequisites: Python 3.11+, Node 20+, and optionally Docker Desktop.

Backend:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m uvicorn app.main:app --reload
```

Frontend (another terminal):

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>. API documentation is at <http://localhost:8000/docs>.

Docker:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

PostgreSQL and Redis are included for upcoming persistence and distributed-worker phases; the current in-memory simulation slice does not depend on them.

## Tests and checks

```powershell
cd backend
python -m pytest
python -m ruff check .
python -m mypy app

cd ..\frontend
npm run typecheck
npm run build
npm audit
```

## API summary

All endpoints are under `/api/v1`:

- `GET /health/live`, `GET /health/ready`
- `GET /assets`, `GET /quotes/{symbol}`
- `GET /account`
- `GET /orders`, `POST /orders`, `POST /orders/{id}/cancel`
- `PUT /risk/kill-switch`
- `WS /ws`

Order creation requires an `Idempotency-Key` header. API errors use FastAPI's standard structured `detail` response for this first slice.

## Configuration and safety

Copy `.env.example` and replace development secrets before adding authentication or running outside an isolated local machine. `TRADING_MODE=simulation` is the default. No Alpaca adapter is active, and live mode cannot be enabled by the UI.

Do not commit `.env`, tokens, API keys, or broker credentials. See [SECURITY.md](SECURITY.md) and [ARCHITECTURE.md](ARCHITECTURE.md).
