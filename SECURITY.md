# Security and Threat Model

## Current posture

This local MVP holds no broker secrets and cannot place paper or live orders. Passwords use Argon2, sessions use hashed opaque tokens in HTTP-only SameSite cookies, state changes require a CSRF token, and records are owned by the authenticated user. CORS is restricted to configured origins, inputs are schema validated, money uses decimal arithmetic, every order passes risk checks, idempotency suppresses duplicate requests, and bounded authenticated event queues prevent a slow WebSocket client from causing unbounded memory growth.

## Trust boundaries

- Browser input, strategy rules, market/news documents, AI output, and WebSocket messages are untrusted.
- Brokerage and market-data secrets must remain server-side and must be encrypted at rest.
- Broker events are authoritative but still require signature/transport validation and lifecycle validation.
- AI services may provide advice only and must never receive execution credentials or broker tools.

## Before any network deployment

Complete role-management endpoints, rate limiting, encrypted brokerage credentials, TLS termination, secret rotation, dependency/container scanning, hardened PostgreSQL permissions, Redis authentication/network isolation, and sensitive-log redaction. Production configuration already refuses insecure session cookies.

## Live-trading gate

Live mode remains disabled until server configuration, dedicated credentials, administrator authorization, explicit acknowledgment, risk limits, connectivity testing, reconciliation, durable audit logs, and an operational emergency kill switch are independently verified. A frontend toggle is never sufficient.

Stop orders and risk limits cannot guarantee maximum losses during gaps, slippage, outages, or execution failures.

