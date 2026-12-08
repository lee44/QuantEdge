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

### Optional Kronos Markets forecast

The Markets chart can request a five session daily candle forecast from Kronos-base. Historical candles come from Alpaca IEX; forecast candles are model predictions. This feature does not submit orders and is optional for simulation.
Kronos predicts candle fields independently; QuantEdge expands predicted high and low when needed so each candle contains its predicted open and close.

On the backend host, install the optional dependencies with `python -m pip install -e ".[kronos]"` from `backend`, then clone the [Kronos source](https://github.com/shiyu-coder/Kronos) at a reviewed revision. Set `KRONOS_SOURCE_DIR` to that checkout's absolute path in `backend/.env` or the backend process environment. The backend loads the model and tokenizer from the Hugging Face Hub on first forecast, so that first request needs network access and may take longer. The source checkout and model weights are not committed to QuantEdge. Alpaca credentials (`ALPACA_API_KEY` and `ALPACA_SECRET_KEY`) are required for this Markets feature; brokerage credentials remain on the backend.

Kronos's inference dependencies are optional; ordinary simulation does not install PyTorch. If Kronos is not configured, the forecast button reports the setup error while the ordinary Markets graph remains available.

### Optional TradingAgents research reports

After choosing a ticker on Markets, the Generate report dialog runs the installed TradingAgents Python package with OpenAI, Ollama, or LM Studio. TradingAgents provides the research and cites its data sources. This flow is separate from QuantEdge's simulated advisory data and cannot submit orders. OpenAI provider calls may incur charges. QuantEdge simulation works without this setup.

Install the backend requirements, including TradingAgents v0.7.1, into the backend virtual environment. Set `OPENAI_API_KEY` in `backend/.env` or the backend process environment. For example, in PowerShell:

```powershell
cd backend
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
$env:OPENAI_API_KEY = "your-openai-key"
python -m uvicorn app.main:app --reload
```

The server uses `TRADINGAGENTS_OPENAI_MODEL`, defaulting to `openai/gpt-4.1`. For local research, start a model server on the **backend host**, then set its served model ID in `backend/.env`:

```text
# Ollama: pull and serve the named model first.
TRADINGAGENTS_OLLAMA_MODEL=your-ollama-model
TRADINGAGENTS_OLLAMA_BASE_URL=http://localhost:11434/v1

# LM Studio: load a model and start its Developer API server first.
TRADINGAGENTS_LM_STUDIO_MODEL=your-lm-studio-model-id
TRADINGAGENTS_LM_STUDIO_BASE_URL=http://localhost:1234/v1
```

Choose the matching provider in Generate Report. View Reports beside it opens Research History, with each completed report expandable beneath its history row. Local models need to support tool calling for TradingAgents research. The backend owns these endpoints; browsers cannot supply a URL. Market, news, and fundamentals data may still come from external TradingAgents data vendors. The backend isolates TradingAgents cache and memory per QuantEdge user under `~/.quantedge/research`. Research runs as a user-owned background job: the Generate Report dialog closes after submission, and completed reports remain available after navigating away or refreshing. Job metadata and reports are stored in QuantEdge's database. An interrupted job becomes failed after its runtime limit; it is never automatically retried.
The report shows a Buy, Hold, or Sell verdict above its sections. TradingAgents' original five-tier rating remains in the Decision section: Overweight is summarized as Buy and Underweight as Sell. An unreadable rating displays Do Not Buy, never Hold.

The TradingAgents Python package is pinned to v0.7.1 in `backend/requirements.txt`. Its dependencies require the updated Pydantic pin in `backend/pyproject.toml`. The newer npm CLI does not support native Windows, and this backend integration does not require it.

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
