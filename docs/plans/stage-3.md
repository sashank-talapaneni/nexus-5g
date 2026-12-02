# Stage 3 plan: diagnose, gate, simulate, audit

Decisions: T44-T49 (see DECISIONS.md). Gate: Demo A (UPF congestion, permitted) and Demo B (shared router fault,
escalated) work end to end through the UI; the unsafe action is rejected with the exact reason; every decision is
in the audit trail; the golden-path test passes.

## Backend (backend/app)
- `config/incidents.json` (30 synthetic incidents, 6 per fault type), `config/effects.yaml` (actions, assumptions,
  recommendations), `config/safety.yaml` (+ `on_missing_interval`). Loaders in `config_loader.py`.
- `diagnosis/kb.py` hashing embeddings + cosine retrieval; `context.py` GraphRAG context; `providers.py`
  `DiagnosisProvider` protocol, `OfflineProvider`, `ProviderOutput` validation and fallback; `actions.py`
  catalogue + topology blast radius; `safety.py` `SafetyGate`; `simulator.py`; `orchestrator.py`.
- Schemas (additive): `Diagnosis` gains `provider_label`, `fault_type`, `abnormal_metrics`, `action_rationale`;
  `AuditDecision`; API envelopes `AuditDecisionsResponse`, `AuditEventsResponse`, `AuditExport`.
- Storage: migration 0004 `audit_decisions`; `save_audit`, `list_decisions`, `list_audit_events`.
- `DetectionEngine.node_evidence()` (baseline vs now, z per metric); localisation ignores episodes that ended before
  the incident opened (bug found while testing two faults in a row).
- Runtime wiring: orchestrator runs inside the tick under the runtime lock; WebSocket `incident` messages carry the
  diagnosis. API: `POST /api/incidents/{id}/diagnose`, `GET /api/audit/decisions|events|export`.
- `app/demo.py` + `scripts/demo.py demo_a|demo_b`: replay a scenario through the API and compare with `expected`.
- Scenario files `congestion_upf1.json` (Demo A) and `shared_router_fault.json` (Demo B) have `expected` filled in.

## Frontend
- Diagnosis page fully wired (real incident; states: pending, permitted, escalated, failed validation, empty,
  error); incident bar reads the real incident and follows a new incident when the selected one is over;
  Dashboard lifecycle strip (`IncidentProgress`); Audit page history from `/api/audit/decisions` with filters,
  audit record panel and Export JSON.

## Tests
- pytest: `test_kb`, `test_providers` (incl. 16 malformed outputs), `test_safety` (every constraint at, below and
  above its boundary, 4+ violations each, 12 valid cases), `test_simulator`, `test_orchestrator` (golden path,
  Demo B exact reason, restart persistence, append-only, export, regression for stale localisation).
- Vitest: `stage3.test.tsx` (Diagnosis states, progress strip, Audit table, filter, export, error/empty).
- Playwright: `npm run e2e:lifecycle` (Demo A then Demo B through the UI, audit table, filter, Export JSON).
