# QuantEdge AI Implementation Plan

Last updated: 2026-11-26

## Phase 1: safe simulation vertical slice — in progress

Dependencies: none outside local Docker services.

- [x] Repository conventions and architecture boundaries
- [x] FastAPI application skeleton and validated settings
- [x] Deterministic market data and simulated brokerage domain
- [x] Centralized pre-trade risk validation and kill switch
- [x] Idempotent order submission, cancellation, fills, and portfolio updates
- [x] Versioned REST endpoints and WebSocket event stream
- [x] Initial backend unit/API tests
- [x] Next.js trading dashboard and order ticket (typecheck and production build verified)
- [x] Docker Compose, database/Redis service definitions, and health checks
- [ ] Verify complete Docker startup and browser workflow
- [ ] PostgreSQL persistence, Alembic schema, and secure authentication

Acceptance criteria: a local user can view deterministic quotes/account state, submit or cancel a simulated order through risk validation, observe portfolio changes and receive real-time events. Duplicate requests return the original order. Kill switch blocks new orders.

## Phase 2: persisted core trading — planned

- SQLAlchemy models and Alembic migrations for users, accounts, orders, executions, positions, risk, and audit logs
- Secure cookie authentication, session revocation, CSRF protection, and RBAC
- Redis event bus/cache; durable order event log and restart recovery
- Alpaca paper adapter verified against the official SDK
- Watchlists, historical bars, charting, and reconciliation

Acceptance criteria: all state survives restart; users are isolated; the paper adapter passes contract tests; broker reconciliation handles unknown/time-out states.

## Phase 3: strategies and automation — planned

- Tested indicator library and strategy contracts
- Initial experimental strategies and safe JSON rule evaluator
- Celery workers, Beat schedules, distributed bot locks and heartbeats
- Extended portfolio and risk controls

## Phase 4: backtesting — planned

- Historical ingestion, bias-aware execution model, metrics, reports, and benchmark comparison
- Single/multi-symbol and walk-forward runs

## Phase 5: advanced product — planned

- Screener, strategy builder, notifications, news, audit UI, performance analytics
- Optional advisory AI/ML subsystem, isolated from execution permissions

## Phase 6: production hardening and deployment — planned

- Threat-model review, load/failure testing, observability, dependency scanning
- CI pipeline, AWS Terraform templates, backup/restore and operations runbooks

Live trading remains a separate, disabled milestone requiring independent review, extended paper operation, explicit owner authorization, reconciliation, risk limits, audit durability, and an operational kill switch.

