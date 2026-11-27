# QuantEdge AI

QuantEdge AI is a safety-first, full-stack algorithmic trading workspace. The current local MVP runs entirely in deterministic simulation with durable account, order, position, risk, audit, and authentication state. It requires no brokerage credentials or real money.

> This software is experimental. It is not investment advice and is not ready for live trading. Simulated fills do not model liquidity, slippage, gaps, fees, or exchange behavior.

## What works today

- Responsive institutional-style Next.js dashboard and order ticket
- Deterministic AAPL, MSFT, NVDA, SPY, and TSLA quote provider
- Decimal-safe simulated cash and position accounting
- Market and marketable/non-marketable limit orders
- Central risk path with buying power, notional, quantity, concentration, long-only, and kill-switch checks
- Idempotency-key duplicate suppression
- Explicit order states, fills, cancellation, order history, and portfolio updates
- PostgreSQL-compatible SQLAlchemy persistence and reversible Alembic migration
- Argon2 password hashing, opaque HTTP-only sessions, CSRF protection, and ownership checks
- FastAPI OpenAPI API and authenticated, bounded WebSocket event queues
- Liveness/readiness endpoints
- Backend tests and reproducible Docker definitions

Real brokerage integration, Redis distribution, Celery automation, backtesting, strategies, screeners, AI/ML, and cloud infrastructure remain later phases. See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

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
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

For access from another device on your LAN, use `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload` or run `app/main.py`, which uses the LAN-accessible development bind by default.

Frontend (another terminal):

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>. API documentation is at <http://localhost:8000/docs>.

When opening the frontend over LAN, leave `NEXT_PUBLIC_API_URL` blank so the browser automatically uses the backend on the same host (for example, `192.168.1.9:8000`). This keeps authentication cookies on the same host. If you set the variable manually, use the LAN backend URL rather than `localhost`.

On first use, choose **Create local owner** on the sign-in screen. The one-time bootstrap endpoint closes after the first administrator is provisioned. Alternatively, set `BOOTSTRAP_ADMIN_EMAIL` and a strong `BOOTSTRAP_ADMIN_PASSWORD` before the first backend start.

Docker:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Docker uses PostgreSQL for durable storage. Redis is included for the upcoming distributed event and worker phase. Docker intentionally has no default administrator password; create the owner from the frontend after startup.

## Tests and checks

Historical parameter sweeps:

```powershell
cd backend
python scripts/run_ema_sweep.py --file ../market_data/stocks_bars_1m.parquet `
  --symbols AAPL MSFT --fast 3 5 8 --slow 15 20 30 --top 10
```

This reads only the selected symbols, uses the final 30% as held-out data, and ranks configurations by held-out Sharpe ratio. It is simulation-only and never connects to a broker. Use walk-forward validation before treating a configuration as a candidate.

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
- `POST /auth/bootstrap`, `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`
- `GET /assets`, `GET /quotes/{symbol}`
- `GET /account`
- `GET /orders`, `POST /orders`, `POST /orders/{id}/cancel`
- `PUT /risk/kill-switch`
- `WS /ws`

Trading resources require an authenticated session. State-changing requests require the session's `X-CSRF-Token`, and order creation additionally requires an `Idempotency-Key` header.

## Configuration and safety

Copy `.env.example` and replace development secrets before adding authentication or running outside an isolated local machine. `TRADING_MODE=simulation` is the default. No Alpaca adapter is active, and live mode cannot be enabled by the UI.

Do not commit `.env`, tokens, API keys, or broker credentials. See [SECURITY.md](SECURITY.md) and [ARCHITECTURE.md](ARCHITECTURE.md).
