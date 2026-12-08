# NEXUS-5G

Explainable 5G fault intelligence and safety-gated remediation. The system watches (simulated) 5G
telemetry, scores nodes for faults, finds the source node, explains a diagnosis with evidence, checks the
proposed action against six safety constraints and, only if all pass, **simulates** the fix and records an
audit entry. Nothing real is ever changed. Course engineering project, built from scratch.

Simulation is the default data source and the primary demo. Open5GS is optional, and any recorded or
fallback data is labelled as such, never as live 5G telemetry.

## Requirements

Python 3.11, [uv](https://docs.astral.sh/uv/), Node 20 or newer, Git. Windows, Linux and WSL2 all work.
Commands below are PowerShell. First install downloads the CPU build of PyTorch (about 200 MB).
If PowerShell says running scripts is disabled when you call `npm`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
Optional, for the browser tests only: `cd frontend; npx playwright install chromium`.

## Install

```powershell
git clone <this repository> nexus-5g
cd nexus-5g
cd backend; uv sync; uv run alembic upgrade head; cd ..   # dependencies and the local SQLite database
cd frontend; npm ci; cd ..
copy .env.example .env                                     # optional; the defaults work
```

## Configuration

`.env` (see `.env.example`): `DATA_SOURCE` (`simulation` default, `open5gs_recorded`, `open5gs_live`),
`SIM_SEED` (42), `LLM_PROVIDER` (`auto` default: the local model when Ollama is running, otherwise offline rules),
`OLLAMA_URL`, `OLLAMA_MODEL`, `LLM_BUDGET_S`, optional `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`, `PROMETHEUS_URL` and `LAB_AGENT_URL` for the Open5GS lab. `SCORER=heuristic` forces the
heuristic fallback instead of the GRU. Thresholds live in `config/` (`safety.yaml`, `scoring.yaml`,
`sla.yaml`, `effects.yaml`, `topology.json`, `incidents.json`). Never commit a real key.

## Run

```powershell
python scripts/dev.py
```

Open http://127.0.0.1:5173. Backend health: http://127.0.0.1:8000/api/health, API docs at
http://127.0.0.1:8000/docs. The backend binds to 127.0.0.1 only.

## The real 5G lab (optional)

One command, on Windows with WSL2 Ubuntu (the first run installs everything, about 10 minutes):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\lab\up.ps1
```

Then `python scripts/dev.py`, open Data sources and click **Open5GS live**. Stop with
`scripts\lab\down.ps1`. Details, faults and troubleshooting: [docs/LAB_SETUP.md](docs/LAB_SETUP.md). Without a
lab, the **Open5GS recorded session** card replays a real capture, labelled as recorded.

## The local reasoner (optional, one command)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\ollama.ps1
```

It installs Ollama if missing, starts it and pulls `qwen2.5:3b` (about 2 GB). NEXUS-5G then uses it
automatically; without it the offline rules diagnose and the pages say "Offline rules". On a CPU-only laptop an
answer takes about 30 seconds; telemetry keeps flowing meanwhile.

## What you get

Six pages: **Dashboard** (live risk, slice view, fault injection, alerts, telemetry), **Topology and twin**
(isometric 3D with a 2D fallback, node detail, dependency neighbourhood), **Diagnosis** (root cause,
GraphRAG context, evidence given to the reasoner, similar incidents, six-check safety gate, simulated outcome), **Intelligence** (calibrated
interval, causal evidence, forecast, provenance), **Data sources** (simulation, Open5GS live and recorded,
CSV/JSON upload, observatory), **Validation and audit** (benchmarks with pass marks, live monitoring,
append-only decision history, JSON export). Every prediction shows its mechanism: `temporal_gru` or
`heuristic_fallback` (a third name, `mlp_checkpoint`, is reserved and not implemented); every diagnosis says "LLM" or "Offline rules"; every remediation
outcome says "Simulated".

## Demo steps (about two minutes, no network needed)

Full steps with expected output are in [docs/DEMO.md](docs/DEMO.md). The steps below are those of the offline
rules; with Ollama running, choose **Offline rules** in Data sources first (the model's answers vary). Short version:

1. `python scripts/dev.py`, open http://127.0.0.1:5173, wait for "Live".
2. Demo A: on the Dashboard inject **Congestion** on `upf_1`, severity 0.8. Within about 20 s the alert
   raises INC-001, Diagnosis shows "UPF congestion at upf_1", all six checks pass and `scale_capacity`
   is simulated.
3. Demo B: clear, then inject **Congestion** on `router_1`. The gate fails "Blast radius 9 exceeds 4" and
   the incident is escalated to human review, with no simulation.
4. Open **Validation and audit** for the benchmark results and the audit records (a provisional and a final entry per incident).

Headless version: `uv run --project backend python scripts/demo.py demo_a` (and `demo_b`) against the
running backend.

## Tests and evidence

```powershell
python scripts/check.py                  # ruff, pytest, API type drift, lint, vitest, build
cd frontend; npm run e2e:lifecycle       # Demo A and B in a real browser (also: e2e, e2e:follow, e2e:open5gs, e2e:validation)
cd backend; uv run python ../scripts/run_benchmarks.py --with-tests   # writes results/benchmarks.json
cd backend; uv run python ../scripts/run_ablations.py                 # results/ablations.json
cd frontend; npm run e2e:demo                                         # the whole demo story across all six pages
powershell -File scripts\clean_clone_test.ps1                         # fresh clone, README steps only, Demo A (commit first)
```

Results, method and limits: [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md). Every item of the
final checklist mapped to evidence: [docs/COMPLETION.md](docs/COMPLETION.md).

## Documentation

[ARCHITECTURE](docs/ARCHITECTURE.md), [DATASET](docs/DATASET.md), [MODEL](docs/MODEL.md),
[EVALUATION_REPORT](docs/EVALUATION_REPORT.md), [API](docs/API.md), [DEMO](docs/DEMO.md),
[COMPLETION](docs/COMPLETION.md), [DECISIONS](docs/DECISIONS.md), [LAB_SETUP](docs/LAB_SETUP.md) (Open5GS),
[PROGRESS](docs/PROGRESS.md).

## Honest limits

All headline numbers are from a seeded simulator, which is far easier than a real network. The system
classifies current faults and scores risk; it does not predict future faults. Confidence is not
calibrated, intervals cover the model's own score, relationships between metrics are plausible rather than
causal, and remediation is simulated only. The Open5GS lab is software on one laptop with a simulated
radio (UERANSIM), and its labelled dataset is small; lab results are reported beside the simulator's in
[the evaluation report](docs/EVALUATION_REPORT.md).

## Layout

`backend/` API, simulator, detection, ML, diagnosis, benchmarks, tests. `frontend/` React + Vite +
TypeScript. `config/` thresholds, topology, incident knowledge base. `scenarios/` seeded scenario files with
expected outputs. `results/` committed evaluation outputs. `fixtures/` recorded real lab capture. `data/lab/` labelled lab sessions. `scripts/` dev,
check, evaluation and demo scripts. `docs/` everything else.
