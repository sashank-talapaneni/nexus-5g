# NEXUS-5G architecture

Source: roadmap section 3. A modular monolith: FastAPI hosts the backend and WebSocket, SQLite stores
operational records, PyTorch runs the neural model, React and Vite provide the frontend (T2, T22).
Open5GS is optional; simulation is the default and primary source.

## Seven layers

```
+--------------------------------------------------------------------------+
| 01 Data sources                                                          |
|    Open5GS . UERANSIM . Prometheus . Simulation . CSV/JSON               |
+------------------------------------+-------------------------------------+
                                     v
+--------------------------------------------------------------------------+
| 02 Ingestion and storage                                                 |
|    Validation . Normalisation . SQLite . WebSocket                       |
+------------------------------------+-------------------------------------+
                                     v
+--------------------------------------------------------------------------+
| 03 Fault intelligence                                                    |
|    Temporal GRU . Heuristic fallback . Conformal calibration             |
+------------------------------------+-------------------------------------+
                                     v
+--------------------------------------------------------------------------+
| 04 Network context                                                       |
|    Causal metric graph . Topology graph . Forecasting                    |
+------------------------------------+-------------------------------------+
                                     v
+--------------------------------------------------------------------------+
| 05 Incident diagnosis                                                    |
|    Incident memory . GraphRAG . LLM . Structured evidence                |
+------------------------------------+-------------------------------------+
                                     v
+--------------------------------------------------------------------------+
| 06 Decision and remediation                                              |
|    Safety constraints . Human escalation . Action simulation             |
+------------------------------------+-------------------------------------+
                                     v
+--------------------------------------------------------------------------+
| 07 Operator experience                                                   |
|    Dashboard . Topology . 3D twin . Provenance . Audit . Validation      |
+--------------------------------------------------------------------------+
```

Several components run in parallel: the frontend reads telemetry and audit records independently,
forecasting works without an active incident, and graph context is retrieved before diagnosis.

## Incident lifecycle (reference contract for integration tests)

1. Telemetry arrives from the selected source.
2. Measurements are validated and converted to the canonical format.
3. Frames are persisted with timestamps, node identities and source evidence.
4. Recent observations are grouped by node and slice.
5. The active prediction mechanism computes component risk.
6. An alert is generated when alert conditions are met.
7. Uncertainty and feature-level evidence are attached where available.
8. The topology service identifies the affected component and its dependencies.
9. The metric graph supplies plausible relationships between abnormal measurements.
10. Incident retrieval finds relevant historical examples.
11. The diagnostic engine produces a structured root-cause hypothesis.
12. The remediation engine identifies a candidate action.
13. The safety gate evaluates confidence, risk, blast radius and downtime.
14. A permitted action is simulated; otherwise the incident is escalated.
15. The decision and simulated outcome are recorded.
16. The frontend shows the incident, evidence and audit history.

## Where things live (Stage 0A)

| Concern | Location |
|---|---|
| API contract (single source of truth) | `backend/app/schemas/` (Pydantic v2) |
| OpenAPI export | `backend/scripts/export_openapi.py` to `backend/openapi.json` |
| Settings from env | `backend/app/settings.py` (keys in `.env.example`) |
| Database and migrations | `backend/app/db.py`, `models.py`, `backend/migrations/` |
| Topology, safety, SLA config | `config/` read through `backend/app/config_loader.py` |
| Dev and check scripts | `scripts/dev.py`, `scripts/check.py` |
