# NEXUS-5G

Explainable 5G fault intelligence and safety-gated remediation. Everything runs on simulated data by
default, and remediation is simulated only. Course engineering project, built from scratch.

Status: Stage 0A (backend skeleton and API contracts). See [docs/PROGRESS.md](docs/PROGRESS.md).

## Requirements

Python 3.11, [uv](https://docs.astral.sh/uv/), Node 20 (the frontend arrives in Stage 0B).
Works natively on Windows, Linux and WSL2.

## Quick start

```powershell
cd backend
uv sync                      # install pinned dependencies
uv run alembic upgrade head  # create the local SQLite database
cd ..
python scripts/dev.py        # starts the backend, and the frontend once it exists
```

Then open http://127.0.0.1:8000/api/health. Copy `.env.example` to `.env` to change settings.
The backend binds to 127.0.0.1 only.

## Checks

```powershell
python scripts/check.py      # ruff, pytest, and frontend lint/test/build if present
cd backend; uv run pytest    # tests only
cd backend; uv run ruff check
cd backend; uv run python scripts/export_openapi.py   # refresh backend/openapi.json
```

## Layout

`backend/` API, schemas, migrations, tests. `config/` topology, safety and SLA files.
`docs/` decisions, roadmap, architecture. `scripts/` dev and check scripts.
`frontend/`, `scenarios/`, `fixtures/` are filled in by later stages.
