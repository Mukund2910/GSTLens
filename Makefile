.PHONY: dev dev-full test test-unit test-integration test-load migrate migrate-check lint install clean

install:
	pip install -e ".[dev]"

dev:
	docker-compose -f docker-compose.yml -f docker-compose.dev.yml up

# Start backend (Docker Compose) + frontend (Vite) for manual end-to-end testing.
# Waits up to 30s for the backend /health probe before launching the dev server.
dev-full:
	docker-compose up -d
	@echo "→ waiting for backend /health (30s timeout)"
	@for i in $$(seq 1 30); do \
	  if curl -sf http://localhost:8000/health >/dev/null 2>&1; then \
	    echo "→ backend ready"; break; \
	  fi; \
	  if [ $$i -eq 30 ]; then \
	    echo "✗ backend did not become healthy after 30s — check: docker-compose logs api"; exit 1; \
	  fi; \
	  sleep 1; \
	done
	@[ -d frontend/node_modules ] || (echo "→ installing frontend dependencies" && cd frontend && npm install)
	@echo "→ starting Vite dev server — open http://localhost:5173"
	cd frontend && npm run dev

# `test` runs the migration-drift check first so a new model column without a
# matching migration fails the build instead of slipping through to staging.
test: migrate-check
	pytest tests/ -v --cov=src --cov-report=term-missing

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v

test-load:
	locust -f tests/load/test_100_concurrent.py --headless -u 100 -r 10 -t 60s

migrate:
	alembic upgrade head

# Schema drift check: applies the migration head to an ephemeral SQLite DB,
# then asks Alembic whether the live SQLAlchemy metadata still matches. If
# someone adds a column to a model without generating a migration, this
# target exits non-zero and the test target fails before pytest even runs.
migrate-check:
	@echo "→ alembic check (schema drift)"
	@rm -f .alembic_drift_check.sqlite
	@GSTIA_DATABASE_URL='sqlite:///./.alembic_drift_check.sqlite' alembic upgrade head
	@GSTIA_DATABASE_URL='sqlite:///./.alembic_drift_check.sqlite' alembic check
	@rm -f .alembic_drift_check.sqlite

lint:
	ruff check src/ tests/
	mypy src/

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	rm -rf .pytest_cache .coverage htmlcov dist build .alembic_drift_check.sqlite
