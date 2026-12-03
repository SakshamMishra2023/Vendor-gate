.PHONY: setup data seed bench dev test preflight

PYTHON := .venv/Scripts/python.exe
PIP := .venv/Scripts/pip.exe

setup:
	python -m venv .venv
	$(PIP) install -r backend/requirements-dev.txt
	cd frontend && npm install

data:
	$(PYTHON) scripts/build_reference_data.py

seed:
	$(PYTHON) scripts/seed_db.py

bench:
	$(PYTHON) scripts/bench_providers.py --calls 30

dev-api:
	cd backend && ../.venv/Scripts/uvicorn.exe app.main:app --reload --port 8000

dev-ui:
	cd frontend && npm run dev

test:
	cd backend && ../.venv/Scripts/pytest.exe tests -v

preflight:
	$(PYTHON) scripts/bench_providers.py --dry-run
