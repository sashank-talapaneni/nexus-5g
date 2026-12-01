# NEXUS-5G

Explainable 5G fault intelligence and safety-gated remediation. Everything runs on simulated data by
default, and remediation is simulated only. Course engineering project, built from scratch.

Status: Stage 0 complete (backend contracts plus the frontend shell with all six pages on typed mock data). See [docs/PROGRESS.md](docs/PROGRESS.md).

## Requirements

Python 3.11, [uv](https://docs.astral.sh/uv/), Node 20 or newer.
Works natively on Windows, Linux and WSL2.

## Quick start

```powershell
cd backend
uv sync                      # install pinned dependencies
uv run alembic upgrade head  # create the local SQLite database
cd ..
cd frontend; npm ci; cd ..   # first time only (dev.py also does this)
python scripts/dev.py        # starts the backend and the frontend, prints both URLs
```

Open http://127.0.0.1:5173 for the app (add `?incident=INC-001` to see the incident state, or press
"Inject fault" on the dashboard). Backend health: http://127.0.0.1:8000/api/health. Copy `.env.example` to `.env` to change settings.
The backend binds to 127.0.0.1 only.

## Checks

```powershell
python scripts/check.py      # ruff, pytest, API type drift, frontend lint/test/build
cd backend; uv run pytest    # tests only
cd backend; uv run ruff check
cd backend; uv run python scripts/export_openapi.py   # refresh backend/openapi.json
cd frontend; npm run gen:api   # regenerate TypeScript API types (CI fails if this changes the file)
cd frontend; npm test          # Vitest + React Testing Library
cd frontend; npm run screenshots   # Playwright, 1440x1100, needs the app running; writes docs/design/screenshots/
```

## Layout

`backend/` API, schemas, migrations, tests. `config/` topology, safety and SLA files.
`docs/` decisions, roadmap, architecture. `scripts/` dev and check scripts.
`frontend/` React + Vite + TypeScript + Tailwind (mock data until Stage 1). `scenarios/`, `fixtures/` are filled in by later stages.
