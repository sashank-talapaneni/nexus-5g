# Slide 12 diagram: replacement labels

The slide 12 methodology figure has five labels with nothing built behind them (docs/CONFORMANCE.md rows "Slide 12
fig.", decision T100). Use the labels below instead: each one names something that exists and is tested. One line
per label, with the file that proves it. Box names follow the figure from left to right.

## 1. Data collection

- **Telemetry inputs: CPU, memory, latency, throughput, packet loss, PRB utilisation (6 KPIs, 12 nodes)**: `backend/app/schemas/telemetry.py`, `docs/OPEN5GS_METRICS.md`
- **Sources: simulation (default), Open5GS live, Open5GS recorded session, CSV/JSON upload**: `backend/app/ingest/adapters.py`, `backend/app/uploads.py`
- **Lab state read from Open5GS and UERANSIM (registration, PDU sessions on 3 slices)** (replaces "Event and system logs"): `scripts/lab/status.sh`, `docs/evidence/lab_registration.txt`

## 2. Preprocessing

- **Validate units, keep missing metrics as null with a quality flag**: `backend/app/ingest/validator.py`
- **Training scaler applied at inference; sliding window of the last 12 readings**: `backend/app/ml/features.py`, `backend/app/detect/windows.py`

## 3. Detection

- **GRU with temporal attention → fault-risk score (mechanism `temporal_gru`, fallback `heuristic_fallback`)**: `backend/app/ml/model.py`, `backend/app/ml/scorer.py`
- **Split conformal interval at 90% on held-out calibration windows**: `backend/app/ml/calibration.py`
- **Fault types: congestion, CPU overload ("Node overload"), packet loss, latency spike, VNF degradation** (replaces "Link failure", "Interface failure", "Configuration error"): `backend/app/schemas/enums.py` (`FaultType`), `backend/app/sim/faults.py`, `scripts/lab/faults.sh`

## 4. Explanation

- **NOTEARS metric graph (plausible, not proven causal)**: `backend/app/causal/notears.py`
- **Topology graph, localisation of the source node and its neighbours**: `backend/app/topology/graph.py`, `backend/app/detect/localise.py`
- **GraphRAG: similar past incidents plus graph context**: `backend/app/diagnosis/graphrag.py`, `config/incidents.json`
- **Reasoner: offline rules or local `ollama/qwen2.5:3b`, validated JSON, catalogue only**: `backend/app/diagnosis/providers.py`, `backend/app/diagnosis/llm.py`
- **Example incident: UPF congestion at upf_1 (Demo A)** (replaces "AMF overload"): `backend/app/demo.py`, `backend/tests/test_orchestrator.py`

## 5. Safety gate and remediation

- **Five-action catalogue: scale_capacity, reroute_slice, alternate_path, migrate_workload, low_latency_route** (replaces "Restart overloaded service", "Update configuration"): `backend/app/schemas/enums.py` (`ActionName`), `config/effects.yaml`
- **Six gate checks: Confidence ≥ 0.70, Risk class, Blast radius ≤ 4, Downtime ≤ 10 s, Uncertainty (interval width ≤ 0.30), Action valid** (replaces "Action success probability"): `backend/app/diagnosis/safety.py`, `config/safety.yaml`
- **Outcome: permitted → simulated before/after; any check fails → escalated to human review**: `backend/app/diagnosis/simulator.py`, `backend/tests/test_safety.py`
- **Simulated only, never a real change**: `backend/app/schemas/safety.py` (`simulated: Literal[True]`)

## 6. Output

- **Audit trail: append-only record per incident (provisional, then permitted or escalated, with each check)**: `backend/app/models.py` (`audit_events`, `audit_decisions`), `frontend/src/pages/Audit.tsx`
- **Dashboard, isometric 3D twin with 2D fallback, Diagnosis page**: `frontend/src/pages/Dashboard.tsx`, `frontend/src/components/IsoTwin.tsx`, `frontend/src/pages/Diagnosis.tsx`
- **(i) explain layer: 73-term glossary, live template explanations, optional labelled local-model rephrase**: `frontend/src/explain/glossary.ts`, `frontend/src/explain/live.ts`, `frontend/src/components/InfoTip.tsx`, `backend/app/diagnosis/rephrase.py`
- **Performance against the threshold baseline (precision, recall, F1, ROC-AUC)**: `frontend/src/components/DetectionCompare.tsx`, `results/benchmarks.json`

## The five labels these replace

| Old label | Replacement | Why |
|---|---|---|
| Link failure, Interface failure, Configuration error | The five built fault types | Roadmap 6.3 fixes five faults (T100) |
| Event and system logs | Lab state (registration, PDU sessions) | Logs are not collected as data |
| Restart overloaded service, Update configuration | The five-action catalogue | Roadmap 13.2 fixes five actions |
| Action success probability | The six gate checks | The simulator gives an estimated before/after, not a probability |
| AMF overload | UPF congestion at upf_1 | AMF is not a scored node in the roadmap 6.3 topology |
