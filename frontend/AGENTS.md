# Frontend ownership

The Frontend Engineer owns `frontend/` when assigned by the lead. Use existing shadcn/ui primitives in `components/ui`; add missing primitives through the shadcn CLI. Keep brokerage credentials and risk decisions out of the browser. Treat `lib/api.ts` as the client adapter to the agreed FastAPI contract; coordinate changes to it with the lead and Backend Engineer. Run `npm run typecheck` and any available lint/test scripts, reporting absent scripts explicitly. Do not modify backend files.
