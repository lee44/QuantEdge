# Architecture

## Current system

QuantEdge begins as a modular monolith so trading invariants can remain transactional and observable. Ports for market data and brokerage behavior are represented by isolated modules; deterministic simulation is the only active implementation.

```mermaid
flowchart LR
    UI[Next.js trading UI] -->|REST| API[FastAPI API]
    API --> APP[Trading application service]
    APP --> MD[Simulated market data]
    APP --> RISK[Central risk service]
    RISK --> OMS[Order state management]
    OMS --> BROKER[Simulated broker]
    BROKER --> PORT[Cash and positions]
    APP --> EVENTS[Event hub]
    EVENTS -->|WebSocket| UI
```

## Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> RISK_REJECTED: risk fails
    CREATED --> APPROVED: risk passes
    APPROVED --> FILLED: simulated marketable order
    APPROVED --> ACCEPTED: non-marketable limit
    ACCEPTED --> CANCELED: explicit cancellation
```

The broker is authoritative for fills. The current simulated broker returns a synchronous confirmed fill; a network broker must persist `SUBMITTING`, reconcile timeouts by client order ID, and consume broker events before moving to a filled state.

## Boundaries and next evolution

- API: validation, authorization (planned), HTTP/WebSocket contracts.
- Application: workflow orchestration and idempotency.
- Domain: orders, accounts, positions, exact financial values.
- Risk: mandatory pre-trade approval; cannot be bypassed by UI, automation, strategy, or AI.
- Infrastructure: providers, persistence, Redis, Celery, telemetry.

Phase 2 replaces in-memory repositories with PostgreSQL transactions and Redis-backed event distribution while retaining the domain interfaces. The worker imports application services rather than duplicating execution logic.

## Known limitations

State is process-local and resets at restart. Authentication and user isolation are not implemented yet, so the server is suitable only for local simulation. The simulated fill model omits slippage, fees, liquidity, partial fills, halts, and corporate actions. Only market and limit orders exist in this slice.

