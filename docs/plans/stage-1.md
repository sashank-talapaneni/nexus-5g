# Stage 1 plan: data pipeline

Decisions: T36 (FaultType = the 5 generator kinds), T37 (ground truth labels), T38 (runtime/collector/API shape).

## Backend (backend/app)
- `sim/` clock.py (own clock, 5 s), baseline.py (seeded per-node RNG, load-driven metrics), faults.py (5 generators, envelope, propagation with attenuation + delay + optional downstream_gain), engine.py (Simulator: step, inject, clear, ground truth, frame hash), scenarios.py (loader for `scenarios/*.json`).
- `ingest/` adapters.py (SourceAdapter protocol + SimulationAdapter), validator.py (raw dict -> frame or reject reason), service.py (validate, dedupe, persist, store rejects).
- `models.py` + migration 0002: telemetry_frames (renamed), ground_truth, topology, diagnoses, ingestion_rejects; alerts, incidents, audit_events already exist.
- `storage.py` repository helpers; `runtime.py` (wires everything), `collector.py` (interval + speed multiplier, `tick_once`), `ws.py` (hub).
- `schemas/api.py`: StateResponse, InjectRequest/Response, ClearResponse, TelemetryResponse, StreamMessage models.
- API: /api/state?since=, /api/telemetry, /api/topology, /api/sim/inject|clear|step, /api/sources/status, /ws.

## Frontend
- `api/client.ts` typed fetch; `live/` store + WebSocket hook (backoff reconnect, catch up via /api/state?since=); Dashboard live (slice cards, Recharts chart, injection panel, source label, DataState); Layout source label from live state.

## Tests
- pytest: determinism hash, fault direction, propagation, masked-downstream scenario, scenarios loader, ingestion validation, storage round trip, WS broadcast and recovery, API, migrations.
- vitest: dashboard with mocked fetch/WS, reconnect hook. Playwright e2e: inject from Dashboard, telemetry changes.
