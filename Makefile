.PHONY: dev build test lint typecheck stop logs
dev:
	docker compose up --build
build:
	docker compose build
test:
	cd backend && pytest
lint:
	cd backend && ruff check .
typecheck:
	cd backend && mypy app
	cd frontend && npm run typecheck
stop:
	docker compose down
logs:
	docker compose logs -f

