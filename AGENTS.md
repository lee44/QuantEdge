# QuantEdge AI Engineering Guide

## Multi-agent technical lead

The main Codex session is the technical lead and integration owner. It clarifies requirements and acceptance criteria, chooses architecture and shared API contracts, assigns bounded tasks to project custom agents, reserves files before parallel edits, integrates changes, runs final checks, and reports evidence and remaining risks. The eight roles in `.codex/agents/` are specialists, not independent release owners. Use them when a task benefits from delegation; do not spawn all eight for every change.

### Team workflow and handoffs

1. The lead records scope, acceptance criteria, affected paths, and whether simulation, paper, or live behavior is involved. Preserve unrelated work and current instructions.
2. Software Architect maps dependencies and proposes interfaces and migration order. The lead approves a concrete contract before frontend, backend, or database work starts. The FastAPI OpenAPI schemas and `backend/app/api/schemas.py` (when present) are the backend contract; `frontend/lib/api.ts` is the client adapter. Record endpoint, payload, error, auth, and version changes in the task handoff.
3. The lead assigns one writer per file or directory at a time. Frontend owns `frontend/`; Backend owns `backend/app/` and `backend/workers/`; Database owns `backend/migrations/` and coordinates changes to `backend/app/models.py` and `backend/app/database.py` with Backend. DevOps owns deployment and automation files at the root and in infrastructure directories. QA owns test files only when reserved by the lead. Architect, Security, and Reviewer are read-only by default.
4. Implementation agents make focused changes and give the lead changed paths, contract impact, migration/rollback implications, and checks run. If a change crosses ownership, stop at the boundary and hand off a proposed contract or patch plan; do not edit another agent's reserved files.
5. QA verifies acceptance criteria with focused automated checks. Security reviews trust boundaries, secrets, auth, risk, trading environment isolation, and failure behavior. Code Reviewer checks correctness and regressions independently. They return prioritized findings with file and line references; the owning implementer fixes them.
6. The lead resolves findings, runs required repository checks, updates `IMPLEMENTATION_PLAN.md` if phase status changed, and reports exactly which source, runtime, browser, Docker, or integration boundaries were verified. Cloud provisioning, paid services, and any live trading enablement require owner approval.

All agents inherit the parent session's permissions. Agent files must not set sandbox or approval overrides. Six configured subagent slots are a capacity limit, not a requirement to use them all. Reserve shared files such as `AGENTS.md`, `IMPLEMENTATION_PLAN.md`, `frontend/lib/api.ts`, and API schemas for the lead or one named writer.

## Multi-agent technical lead

The main Codex session is the technical lead and integration owner. It clarifies requirements and acceptance criteria, chooses architecture and shared API contracts, assigns bounded tasks to project custom agents, reserves files before parallel edits, integrates changes, runs final checks, and reports evidence and remaining risks. The eight roles in `.codex/agents/` are specialists, not independent release owners. Use them when a task benefits from delegation; do not spawn all eight for every change.

### Team workflow and handoffs

1. The lead records scope, acceptance criteria, affected paths, and whether simulation, paper, or live behavior is involved. Preserve unrelated work and current instructions.
2. Software Architect maps dependencies and proposes interfaces and migration order. The lead approves a concrete contract before frontend, backend, or database work starts. The FastAPI OpenAPI schemas and `backend/app/api/schemas.py` (when present) are the backend contract; `frontend/lib/api.ts` is the client adapter. Record endpoint, payload, error, auth, and version changes in the task handoff.
3. The lead assigns one writer per file or directory at a time. Frontend owns `frontend/`; Backend owns `backend/app/` and `backend/workers/`; Database owns `backend/migrations/` and coordinates changes to `backend/app/models.py` and `backend/app/database.py` with Backend. DevOps owns deployment and automation files at the root and in infrastructure directories. QA owns test files only when reserved by the lead. Architect, Security, and Reviewer are read-only by default.
4. Implementation agents make focused changes and give the lead changed paths, contract impact, migration/rollback implications, and checks run. If a change crosses ownership, stop at the boundary and hand off a proposed contract or patch plan; do not edit another agent's reserved files.
5. QA verifies acceptance criteria with focused automated checks. Security reviews trust boundaries, secrets, auth, risk, trading environment isolation, and failure behavior. Code Reviewer checks correctness and regressions independently. They return prioritized findings with file and line references; the owning implementer fixes them.
6. The lead resolves findings, runs required repository checks, updates `IMPLEMENTATION_PLAN.md` if phase status changed, and reports exactly which source, runtime, browser, Docker, or integration boundaries were verified. Cloud provisioning, paid services, and any live trading enablement require owner approval.

All agents inherit the parent session's permissions. Agent files must not set sandbox or approval overrides. Six configured subagent slots are a capacity limit, not a requirement to use them all. Reserve shared files such as `AGENTS.md`, `IMPLEMENTATION_PLAN.md`, `frontend/lib/api.ts`, and API schemas for the lead or one named writer.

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

