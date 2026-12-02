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

## Stage 3: diagnose, gate, simulate, audit

```
Incident (opened by detection, localised)  ->  IncidentOrchestrator.run()
  1. context      diagnosis/context.py     affected node = ranked source; baseline-vs-now deviation of each metric;
                                           compact graph (1-hop neighbours + anomalous nodes, max 8); KB retrieval
  2. diagnosis    diagnosis/providers.py   provider output -> Pydantic validation -> fallback to offline + human review
  3. safety gate  diagnosis/safety.py      six checks, each with value, limit, pass, reason
  4. simulation   diagnosis/simulator.py   only when permitted; before/after from config/effects.yaml; always "simulated"
  5. audit        storage.save_audit       incident, diagnosis, audit events and one append-only decision record
```

The orchestrator runs automatically 15 simulated seconds after an incident opens (`DIAGNOSE_AFTER_S`), once
localisation has settled, and again on request (`POST /api/incidents/{id}/diagnose`, which appends a new
decision and never edits an old one). Status moves `open -> simulated` (permitted) or `open -> escalated`.

### Retrieval (T9, T24)

`config/incidents.json` holds 30 synthetic incidents. Text is turned into a 512-bucket vector by hashing
word unigrams and bigrams (blake2b, signed, log-weighted, L2-normalised); similarity is the cosine. No model,
no network, no FAISS, so the ranking is identical on every machine.

### Providers (T8, T19)

`DiagnosisProvider` is a small protocol (`kind`, `label`, `diagnose(ctx)`). The `offline` provider is
deterministic rules over the root node's metric deviations plus the retrieved incidents. Any provider's
output is validated against `ProviderOutput` (roadmap 11.3/11.4 fields, unknown keys rejected, action must be
one of the five catalogue actions). A malformed result or a thrown exception becomes the offline
diagnosis with `requires_human_review = true` and `validation_passed = false`, and the safety gate then
refuses to trust it. A provider can never lower an action's risk: the gate uses the worse of the catalogue's
risk and the provider's claim. Nothing a provider returns is executed.

### How blast radius is computed (why Demo B happens by itself)

The safety gate does not read a flag such as "shared fabric". It asks the topology which nodes the chosen
action would touch, using the action's `blast_scope` in `config/effects.yaml`:

- `downstream`: the target node plus every node that depends on it. Traffic flows `gnb -> router -> upf -> app`,
  and router fabric links count in both directions, so the three routers form one dependency group.
- `node`: the target node only.

Examples with the shipped topology (12 nodes, three slices, routers in a full mesh, T33):

| Fault and action | Nodes touched | Radius | Limit | Result |
|---|---|---|---|---|
| Congestion on `upf_1`, `scale_capacity` | `upf_1`, `app_1` | 2 | 4 | permitted (Demo A) |
| Congestion on `router_1`, `alternate_path` | 3 routers, 3 UPFs, 3 apps | 9 | 4 | **escalated** (Demo B) |
| Latency spike on `gnb_2`, `low_latency_route` | `gnb_2` (node scope) | 1 | 4 | permitted |
| Packet loss on `gnb_1`, `alternate_path` | everything behind the gNB | 10 | 4 | escalated |

Change the topology (for example remove a router fabric link) and the radius, and so the decision, changes
with it. The limit lives in `config/safety.yaml` (`max_blast_radius: 4`, an assumption to validate in
Stage 7). The other five checks are confidence (>= 0.70), risk class (must be low), downtime (<= 10 s, from
the action's assumed downtime), uncertainty (interval width <= 0.30; reported as "not evaluated" while
calibration is unavailable, T46) and action validity (the action must be an approved response to the
diagnosed fault and the provider output must have passed validation). Any failure means escalate.

### Simulator

`config/effects.yaml` lists, per action, the multiplicative or additive effect on the target node's metrics,
its risk, downtime and written assumptions. The simulator applies them to the node's current metrics and
returns before and after values. Missing metrics stay null. `ActionSimulation.simulated` is typed
`Literal[True]`, so a non-simulated result cannot be constructed. The numbers are assumptions, not predictions
of a real network, and the UI says so.

### Audit store

`audit_decisions` (append-only) holds one row per decision: incident, fault, node, mechanism, diagnosis label,
action, decision, reason, failed checks, all six constraint results, the full diagnosis and the simulation.
`audit_events` holds the timeline (alert raised, incident opened, diagnosis created, safety evaluated, action
simulated or escalated to human). Timestamps are the time the record was written (UTC); data timestamps are
in each event's `details`. `GET /api/audit/export` returns everything as JSON.
