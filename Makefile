.PHONY: dev test migrate deploy lint install clean

install:
	pip install -e ".[dev]"

dev:
	docker-compose -f docker-compose.yml -f docker-compose.dev.yml up

test:
	pytest tests/ -v --cov=src --cov-report=term-missing

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v

test-load:
	locust -f tests/load/test_100_concurrent.py --headless -u 100 -r 10 -t 60s

migrate:
	alembic upgrade head

lint:
	ruff check src/ tests/
	mypy src/

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	rm -rf .pytest_cache .coverage htmlcov dist build
