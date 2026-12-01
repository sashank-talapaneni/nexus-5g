# Stage 0A plan: backend skeleton, contracts, CI

## Files
- `backend/pyproject.toml`, `uv.lock` (Python 3.11, pinned deps), `alembic.ini`, `backend/migrations/`
- `backend/app/`: `main.py` (health + /ws stub), `settings.py`, `logging_config.py`, `db.py`, `models.py`, `config_loader.py`
- `backend/app/schemas/`: enums, telemetry, prediction, alert, incident, graph, diagnosis, safety, audit, source, forecast
- `config/`: `topology.json`, `safety.yaml`, `sla.yaml`
- `backend/scripts/export_openapi.py` -> `backend/openapi.json`
- `scripts/dev.py`, `scripts/check.py`, `.github/workflows/ci.yml`
- `README.md`, `docs/ARCHITECTURE.md`

## Interfaces
Pydantic v2 schemas are the single API contract (T2, T31). Metrics are nullable value + quality (T5, T6).
Config loaders validate with Pydantic and are the only readers of `config/`.

## Tests
health, schema validation (valid, wrong units, null with quality), config loading, topology integrity (edges, T13 IDs, shared router fabric), OpenAPI export, DB migration.

## Gate
`uv run pytest`, `uv run ruff check`, backend starts, /api/health responds, openapi.json exists, CI valid.
