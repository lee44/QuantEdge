# QuantEdge AI Implementation Plan

Last updated: 2026-12-08

## Phase 1: safe simulation vertical slice — complete except browser/container proof

Dependencies: none outside local Docker services.

- [x] Repository conventions and architecture boundaries
- [x] FastAPI application skeleton and validated settings
- [x] Deterministic market data and simulated brokerage domain
- [x] Centralized pre-trade risk validation and kill switch
- [x] Idempotent order submission, cancellation, fills, and portfolio updates
- [x] Versioned REST endpoints and WebSocket event stream
- [x] Initial backend unit/API tests
- [x] Next.js trading dashboard and order ticket (typecheck and production build verified)
- [x] Route-based frontend workspaces with shared authenticated navigation for overview, markets, portfolio, orders, strategies, risk, and settings
- [x] Docker Compose, database/Redis service definitions, and health checks
- [ ] Verify complete Docker startup and browser workflow
- [x] PostgreSQL-compatible persistence and reversible Alembic schema
- [x] Secure local authentication, session revocation, CSRF protection, and ownership

Acceptance criteria: a local user can view deterministic quotes/account state, submit or cancel a simulated order through risk validation, observe portfolio changes and receive real-time events. Duplicate requests return the original order. Kill switch blocks new orders.

## Phase 2: persisted core trading — complete except product extensions and environment proof

- [x] SQLAlchemy models and Alembic migration for users, sessions, accounts, orders, order events, positions, and audit logs
- [x] Argon2 passwords, opaque HTTP-only sessions, revocation, CSRF protection, and initial ADMIN role
- [x] Persistent account, positions, orders, idempotency keys, kill-switch state, and audit events
- [x] Authenticated WebSocket handshake and user-owned REST resources
- [x] Executions, persistent risk events, portfolio snapshots, cash-flow records, and initial ADMIN role enforcement
- [x] Redis Streams event bus with event IDs, replay, heartbeats, and user-scoped reconnect filtering
- [x] Quote cache with freshness timestamps and server-side trading role gates
- [x] Configurable persistent risk profiles and admin user/session management API
- [x] Role-management UI
- [x] Alpaca paper adapter behind a broker interface, paper runtime wiring, broker-order persistence, polling/reconciliation, and fake-client contract coverage
- [x] Searchable simulated market browser, deterministic historical OHLCV bars, and quote-to-order-ticket selection
- [x] Watchlists, historical bars, charting, and broader reconciliation tooling

Acceptance criteria: all state survives restart; users are isolated; the paper adapter passes contract tests; broker reconciliation handles unknown/time-out states.

Current verification: watchlists are persisted per user with API coverage, historical bars and market chart sparklines are available from the deterministic market-data service, and paper reconciliation remains broker-status driven. Docker startup, PostgreSQL migration execution, and the full LAN browser workflow remain unverified.

## Phase 3: strategies and automation — foundation implemented

- [x] Tested indicator library and strategy contracts
- [x] Initial experimental strategies and safe JSON rule evaluator
- [x] Worker entrypoints, periodic scheduling, lock leases, and heartbeats
- [x] Extended risk controls with open-order limits; portfolio state remains persisted through the existing ledger

## Phase 4: backtesting — foundation implemented

- [x] Historical OHLCV CSV ingestion with UTC and chronology validation
- [x] Bias-aware execution model with next-bar-open fills, slippage, commission, and no broker access
- [x] Performance metrics, reports, and benchmark comparison
- [x] Single-/multi-symbol and walk-forward runs
- [x] Filtered parquet EMA parameter sweeps with held-out test results
- [x] Realized round-trip accounting, forced end liquidation, configurable execution costs, and timeframe-aware risk metrics
- [x] Persisted asynchronous simulation jobs with progress/failure state, benchmark fields, and walk-forward validation

## Phase 5: advanced product — vertical slice implemented

- [x] Deterministic authenticated screener over available market symbols
- [x] Authenticated Discover workspace for Alpaca top gainers, bounded seven-session IEX trend candidates, and linked Alpaca news attention. Provider failures appear per section; focused mocked backend tests and frontend typecheck pass. Live Alpaca and browser validation pending
- [x] Proposal-only strategy builder with validated parameters
- [x] Advisory analysis endpoint and dashboard panel, isolated from execution permissions
- [x] Optional TradingAgents Python research using OpenAI, Ollama, or LM Studio, with separate Generate Report and View Reports actions, persisted background jobs, and user-scoped history, isolated from order submission; model-server runs pending validation
- [x] User-scoped encrypted Alpaca market-data and OpenAI research credentials in Settings General, with authenticated status, save, and removal endpoints; persistent backend encryption key required. Source and mocked API verification only; live provider and browser validation pending.
- [x] Per-user paper and live trading routing: separate encrypted credentials, verified account binding, per-user broker resolution, durable pre-submission intents, uncertain-outcome recovery, cumulative partial-fill accounting, and background reconciliation are implemented. Deterministic broker tests pass; real Alpaca paper/live execution and browser validation remain pending. The backend live gate remains off by default.
- [x] Optional, on-demand Kronos-base Markets daily and hourly forecasts from Alpaca IEX candles; Today uses completed hourly history and future market-hour timestamps, with chart overlay and forecast panel. Focused backend tests, targeted lint and type checks, and frontend typecheck pass; model runtime and browser validation pending
- [x] User-scoped notifications
- [x] Read-only user-scoped audit history UI
- [x] Persisted-snapshot performance summary and dashboard UI

The current Phase 5 slice is research-only: advisory output cannot submit, modify, or cancel orders. Remaining product extensions require their own persistence and UI work.

## Phase 6: production hardening and deployment — planned

- Threat-model review, load/failure testing, observability, dependency scanning
- CI pipeline, AWS Terraform templates, backup/restore and operations runbooks

Live trading remains a separate, disabled milestone requiring independent review, extended paper operation, explicit owner authorization, reconciliation, risk limits, audit durability, and an operational kill switch.


