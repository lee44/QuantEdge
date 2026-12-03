# QuantEdge AI Engineering Guide

## Scope

QuantEdge AI is a safety-first trading platform. Simulation is the default and must remain fully functional without external credentials. Live trading is outside the MVP and must never be enabled by a frontend-only control.

## Architecture

- `backend/app`: FastAPI modular monolith. Keep domain logic independent from HTTP and broker SDKs.
- `frontend`: Next.js App Router client. Brokerage secrets never cross this boundary.
- `workers`: background-process entrypoints; reuse backend application services.
- `infrastructure`: deployment and monitoring assets only.

## Frontend UI

- Use shadcn/ui as the frontend component standard. Configuration lives in `frontend/components.json`, and reusable primitives belong in `frontend/components/ui`.
- Prefer existing shadcn/ui primitives and variants for buttons, dialogs, inputs, selects, tables, tabs, cards, and other common controls instead of page-specific HTML controls or global CSS classes.
- Add missing components through the shadcn CLI from `frontend`, then adapt their variants to QuantEdge's visual tokens without bypassing their accessibility behavior.
- Compose feature-specific components from shared primitives; do not duplicate a primitive inside a page.

## Invariants

- Use `Decimal` for money and quantities; never binary floats in order or ledger logic.
- Every order passes the centralized risk service.
- Broker fills, not submission responses, establish execution.
- Order submission requires an idempotency key and must not be blindly retried.
- Simulation, paper, and live records are isolated by trading environment.
- Store timestamps in UTC.
- Strategies propose signals and orders but never invoke brokers.
- Fail closed when critical account, quote, risk, or connectivity state is unavailable.

## Workflow

1. Update `IMPLEMENTATION_PLAN.md` when phase status changes.
2. Add focused tests for domain behavior before or with implementation.
3. Run `ruff check backend`, `mypy backend/app`, and `pytest backend/tests` for backend changes.
4. Run frontend lint, typecheck, and tests for frontend changes.
5. Never claim runtime, browser, Docker, or integration validation unless that exact boundary was tested.
6. For every new or modified function, add a concise Google-style docstring. Document every parameter under `Args:` and document the return value under `Returns:` or yielded value under `Yields:` when applicable. Add inline comments only for non-obvious behavior, ownership, lifecycle, safety constraints, or design rationale; avoid comments that merely restate the code.

## Security

- Never commit secrets or real credentials.
- Do not log authorization headers, cookies, passwords, encryption keys, or broker credentials.
- Automated tests may use only the deterministic simulated broker.
- Cloud provisioning and paid services require explicit owner approval.

