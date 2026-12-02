# Stage 5 plan: 3D twin, provenance, observatory, uploads, hosted LLM, Data sources

Interfaces first (Pydantic in `backend/app/schemas/`, then `npm run gen:api`), then implementation, then UI, then tests.

## Backend
| File | What |
|---|---|
| `schemas/provenance.py`, `app/provenance.py` | `Provenance` (7 steps + checkpoint identity + attention + disclaimer). `GET /api/incidents/{id}/provenance` |
| `schemas/observatory.py`, `app/observatory.py` | Active vs shadow telemetry: source composition, per-metric histograms on shared bins, Jensen-Shannon divergence (base 2, 0..1), simulated/real/uploaded kind, disclaimer. `GET /api/observatory` |
| `app/uploads.py`, `schemas/upload.py`, migration 0005 | Strict CSV/JSON/topology parsing, 10 MB cap, unit checks, all-or-nothing store as source `upload`. `POST /api/upload/telemetry`, `POST /api/upload/topology`, `GET /api/uploads` (raw body + `filename` query, so no multipart dependency) |
| `diagnosis/llm.py` | Anthropic / OpenAI / Ollama providers over httpx. Prompt builder: untrusted data is JSON-escaped inside one delimited block with an instruction never to follow it. Output goes through the existing Pydantic validation and offline fallback. `GET/PUT /api/llm` |
| `app/monitoring.py` | Live monitoring (ingestion rate, fault-to-alert latency, WS clients, app CPU/memory) and metric availability. `GET /api/monitoring`, `GET /api/metrics/availability` |

## Frontend
- `components/twin/` : `fallback.ts` (WebGL detection + FpsMonitor, pure, tested), `layout.ts` (positions), `ThreeScene.tsx` (R3F, orthographic fixed isometric camera, pan + 0.6x-1.6x zoom, no rotate), `Twin.tsx` (chooses 3D or 2D, shows "3D unavailable, showing 2D view").
- Dashboard (slice view) and Topology use `Twin`; selection goes through `useSelectedNode` (`?node=`).
- Intelligence Provenance tab reads `/provenance`. Sources page fully wired (cards, uploads, health, availability, Observatory, LLM setting). Audit Live monitoring tab reads `/monitoring`.

## Tests
- pytest: provenance completeness, JSD, observatory kinds, upload bad files (wrong type, huge, malicious-looking, bad units, percent values, duplicate), atomic store, prompt injection stays inside the data block, provider fallback, LLM enable rules.
- vitest: fallback logic, selection sync, Twin fallback message, Sources upload errors.
- Playwright `e2e/follow.mjs`: one incident from Dashboard to Diagnosis, Topology, remediation card and Audit without losing it.
