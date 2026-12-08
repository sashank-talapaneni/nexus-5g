# NEXUS-5G: project source document

> **How to use this document (note for the chatbot).**
> 1. Answer questions about NEXUS-5G only from this document. Do not add facts, numbers or features from elsewhere.
> 2. If something is not covered here, say plainly "This document does not cover that" instead of guessing.
> 3. When asked to "explain this project step by step", walk through the numbered sections in order, 1 to 17.
> 4. Keep every number exactly as written. A "missed" result stays missed; never round it up into a pass.
> 5. Define terms in plain words when you first use them. The glossary in section 17 helps.

Sources: the repository docs, `results/*.json` and `config/`, as of the final close-out on 2026-12-07. Decision numbers such as "T45" refer to entries in docs/DECISIONS.md.

---

## 1. What NEXUS-5G is, and the problem it solves

NEXUS-5G is a course engineering project, built from scratch, that watches the health measurements of a small 5G
network, decides which component is faulty, explains why, proposes a fix, checks that fix against six safety rules
and, only if every rule passes, **simulates** the fix and writes a permanent audit record. Nothing real is ever
changed. The default data comes from a seeded simulator. A real software 5G lab (Open5GS with a simulated radio) was
also built and recorded on one laptop.

**Why 5G fault diagnosis is hard.** A 5G network is a chain of connected parts. When one fails, symptoms spread to
the parts that depend on it, so the component that *looks* worst is often not the one that *caused* the problem.
Measurements are noisy, some go missing, and faults can overlap.

**Why uncertainty and explanation matter.** An automated system that acts on a wrong guess can make an outage worse.
So NEXUS-5G attaches an uncertainty interval to each risk score, shows the evidence behind each diagnosis, labels
which mechanism produced every number, and never acts directly: a fix is only simulated, and anything risky is sent
to a human. The project's goal (roadmap section 23) is to reproduce an incident, explain every important decision,
demonstrate a safe rejection, and back the results with evidence.

What it does **not** claim (decision T17): it does not predict future faults, does not give guaranteed confidence,
does not prove causes, and does not control a network on its own. Approved wording is "fault classification / risk
score", "calibrated interval", "plausible relationship" and "simulated remediation".

---

## 2. A 5G primer

- **5G core**: the central software of a mobile network. It handles who is connected, sets up data sessions and
  forwards user traffic to the internet or to services.
- **RAN (Radio Access Network)**: the radio side. A **gNB** (the 5G base station) talks to phones over radio. In the
  lab the radio and phones are simulated by a program called **UERANSIM**. A **UE** (user equipment) is a phone or
  device.
- **AMF (Access and Mobility Management Function)**: the core function that registers devices and tracks them.
  **SMF (Session Management Function)** sets up data sessions. In this project AMF and SMF run only in the real lab
  as Open5GS services; they are not scored nodes.
- **UPF (User Plane Function)**: the core function that actually carries user data packets between the radio side
  and the outside network. It is a common place for congestion.
- **Router**: transport equipment that moves traffic between the gNB and the UPF.
- **App**: the application service at the end of the path.
- **Slice**: a virtual network carved out of the shared physical one, with its own quality targets. Three standard
  kinds are used: **eMBB** (enhanced mobile broadband, high data rates), **URLLC** (ultra-reliable low-latency
  communication, very fast responses) and **mMTC** (massive machine-type communication, many small devices).
- **KPI (key performance indicator)**: a health measurement. **SLA (service level agreement)**: the limit a KPI must
  stay within.
- **Telemetry**: the stream of KPI measurements.

**The 12 nodes used here** (`config/topology.json`): three slices, each with four nodes in a line,
`gnb -> router -> upf -> app`:

| Slice | Nodes |
|---|---|
| eMBB | `gnb_1`, `router_1`, `upf_1`, `app_1` |
| URLLC | `gnb_2`, `router_2`, `upf_2`, `app_2` |
| mMTC | `gnb_3`, `router_3`, `upf_3`, `app_3` |

The three routers are also linked to each other in a full mesh (the "router fabric", T33), so a router fault can
reach all three slices.

**The 6 KPIs** (canonical units, T5): `cpu` (fraction 0-1), `memory` (fraction 0-1), `latency_ms` (milliseconds),
`packet_loss` (fraction 0-1), `throughput_mbps` (megabits per second) and `prb_utilization` (fraction 0-1). A **PRB
(physical resource block)** is a unit of radio capacity; PRB utilisation is how much of it is in use. Every value
carries a quality label: `measured`, `derived`, `substituted` or `unavailable`. A missing value is `null`, never
invented (T6).

**SLA limits per slice** (`config/sla.yaml`): eMBB latency 50 ms, loss 0.02, utilisation 0.85; URLLC 10 ms, 0.001,
0.70; mMTC 200 ms, 0.05, 0.90.

**The five fault types** (T36): `congestion`, `cpu_overload`, `packet_loss`, `vnf_degradation` (a virtual network
function slowly getting worse, for example memory growth) and `latency_spike`.

---

## 3. The whole system in one picture

The backend is a "modular monolith" (one program with clear internal modules): FastAPI (a Python web framework)
serves the API and a WebSocket (a live push connection to the browser), SQLite stores records, PyTorch runs the
neural model, and React with Vite builds the frontend. The architecture has seven layers: data sources, ingestion
and storage, fault intelligence, network context, incident diagnosis, decision and remediation, operator experience.

Walkthrough of one incident, from telemetry in to audit trail out (module in brackets, under `backend/app/`):

1. **Telemetry arrives** every 5 seconds: the collector (`collector.py`) polls the source (`sim/`,
   `ingest/open5gs.py` or `uploads.py`).
2. **Validation and normalisation**: values are checked and converted to canonical units and quality labels
   (`ingest/validator.py`).
3. **Storage and broadcast**: frames go to SQLite (`storage.py`, `db.py`) and to the browser over `/ws` (`ws.py`).
4. **Windowing**: the last 12 readings of each node form a window (`detect/`, `ml/features.py`).
5. **Scoring**: the active mechanism (the GRU, or the heuristic fallback) gives each node a risk score
   (`ml/scorer.py`, `ml/model.py`, `detect/`).
6. **Alerting**: an alert is raised after 2 consecutive ticks at or above the threshold and cleared after 3 below
   (T40). Alerts within 2 hops of each other join one incident, numbered `INC-001`, `INC-002`, ... (T41).
7. **Uncertainty and evidence**: a conformal interval and feature-level explanations are attached
   (`ml/calibration.py`, `ml/aux_rf.py`).
8. **Localisation**: the topology service ranks which node the fault started at (`topology/`).
9. **Metric graph**: learned NOTEARS edges suggest how abnormal metrics relate (`causal/`).
10. **Retrieval**: GraphRAG finds similar past incidents (`diagnosis/graphrag.py`, `diagnosis/kb.py`).
11. **Diagnosis**: offline rules or the local LLM produce a structured root-cause hypothesis
    (`diagnosis/providers.py`, `diagnosis/llm.py`, `diagnosis/context.py`).
12. **Candidate action** from the five-action catalogue (`diagnosis/actions.py`, `config/effects.yaml`).
13. **Safety gate**: six checks (`diagnosis/safety.py`, `config/safety.yaml`).
14. **Simulation or escalation**: a permitted action is simulated (`diagnosis/simulator.py`); otherwise the incident
    goes to human review.
15. **Audit**: the decision and outcome are written to an append-only table (`storage.save_audit`), coordinated by
    `diagnosis/orchestrator.py`.
16. **Display**: the six frontend pages show the incident, evidence and audit history.

---

## 4. Data sources, and what is real versus simulated

1. **Simulation (default and primary demo).** A seeded simulator (`backend/app/sim`, seed 42 by default) produces
   all 12 nodes x 6 KPIs every 5 seconds and injects the five fault types with known ground truth (which node, which
   fault, when). Same seed, same data, every time. A separate "hard" family (T93) adds 2x or 3x noise, bursts of
   missing values, drift, slow onsets and two overlapping faults.
2. **Open5GS live.** Reads the real lab through Prometheus (a metrics database that scrapes counters). If the lab is
   unreachable the system stores **nothing**; after 3 failed polls the card says "Open5GS live: disconnected" and
   offers "Switch to simulation (not live)". Switching is always the user's choice, never automatic (T62).
3. **Open5GS recorded session.** `fixtures/open5gs_session.jsonl` is a real capture from the lab (healthy, a UPF
   congestion on `upf_1`, recovery). It replays through the same mapping code as live data and is always labelled
   "Open5GS recorded session", never "live".
4. **Upload.** CSV or JSON telemetry files up to 10 MB, strictly validated, accepted or rejected as a whole. They are
   stored as a separate source "Uploaded data" and never mixed into the live stream (T56).
5. **The real lab.** Open5GS (open-source 5G core software) plus UERANSIM (simulated radio and phones) on WSL2 Ubuntu
   on one Windows laptop, started with one script (`scripts\lab\up.ps1`). Each of the 12 nodes is a separate network
   namespace (an isolated network stack inside Linux) with its own counters, linked as the topology says. Slices use
   link capacities of 100, 40 and 12 Mbit/s. Prometheus collects the counters. All 12 nodes report all 6 KPIs:
   latency is **measured** with UDP echo probes; CPU, memory, loss and throughput are **derived** from each node's
   counters; router CPU and memory are **substituted**; PRB utilisation is derived on gNBs from the simulated link and
   substituted elsewhere (docs/OPEN5GS_METRICS.md).
   **45 labelled sessions** were planned by seed 42 before recording (five fault types on 8 nodes each, plus 5 healthy):
   16 train, 6 validation, 11 calibration and 12 test (10 faults, 2 healthy). Two earlier recordings were discarded
   because a laptop sleep left the radio link dead (T79, T80).

**Real versus simulated, plainly:**
- Simulated: the default data, Demo A and B faults, the lab radio (UERANSIM), and **every** remediation outcome.
- Real: the lab's Open5GS core, its counters and probes, and the recorded capture: software on one laptop, not a
  carrier network.
- The live lab was last run on 2026-12-03 (`docs/evidence/lab_live_demo.json`); later checks used the recorded capture.

---

## 5. Detection

**Window.** One sample is one node's last 12 readings (12 ticks x 5 s = 60 s) of the 6 KPIs (T39).

**The model: CausalAttentionGRU** (`backend/app/ml/model.py`). A **GRU (gated recurrent unit)** is a neural network
that reads a sequence step by step and remembers what came before. This one has 2 GRU layers (hidden size 48), then
4-head temporal self-attention with a causal mask (each step may look only at itself and earlier steps), a residual
connection with LayerNorm, and a sigmoid output giving a risk score between 0 and 1 for the last step. "Causal" here
means only that mask; it has nothing to do with proving causes. Each node is scored on its own; there is no graph
neural network.

**Input: 18 channels per step**: 6 baseline-relative z-scores (how far each KPI is from the node's own quiet
baseline, transformed with `asinh(z/5)`), 6 raw values standardised by the **scaler** (stored mean and standard
deviation from training data), and 6 masks (1 if a value exists). Missing values are forward-filled at most 2 steps
for the model only, then set to 0 with mask 0.

**Labels** come from the injected fault intensity at the window's last tick: positive if at least 0.25, negative if
below 0.05, excluded in between (T51).

**Models:**
- `gru_v1` (`gru_v1-e51f1fb3`): trained on the easy simulator only. Kept for comparison.
- `gru_v2` (`gru_v2-4cfb9b65`): the simulator model in use. Trained on easy, hard and lab train splits plus an
  augmented copy with extra noise and missing runs; Adam, 14 epochs, seed 42, CPU. Width 48 was chosen over 64 on
  validation data only.
- `gru_lab` (`gru_lab-2b0d3251`): `gru_v2` fine-tuned on lab train sessions, with a bias correction so healthy
  windows score near 0 (T78). It serves lab sources because it beat `gru_v2` on lab validation alert F1 (0.92 vs
  0.91), although the heuristic is better on the lab test set (see section 13).

**Model files** (`backend/models/gru_v2/`) carry SHA-256 hashes; the loader refuses the model if a file is missing,
a hash differs, or the feature order or window length differs, and then falls back.

**Mechanisms (always shown beside every score). Two run; a third name is reserved:**
- `temporal_gru`: the GRU scored the window.
- `heuristic_fallback`: the checkpoint is unusable, or this one window cannot be scored by the GRU. The heuristic is
  a noisy-OR over metric deviations from a rolling quiet baseline (T40). `SCORER=heuristic` forces it.
- `mlp_checkpoint`: a reserved name in the API's list (from the roadmap). It **is not implemented and is never
  produced**; no such model exists (T104).

A third detector, the **threshold baseline** (simple SLA breach rules), is used only for comparison.

---

## 6. Uncertainty

**Split conformal prediction** is a method that turns any model's score into an interval with an average coverage
promise. You hold out a **calibration set**, measure how wrong the model is on each window (here `|label - score|`),
and take the value `q` below which 90% of those errors fall. The interval for a new window is score ± q. The promise
is: on data like the calibration data, about 90% of intervals contain the true label, **on average, not for every
single window**.

Settings: target 90%, pass mark 87% to 93% coverage on held-out test data, at least 1,000 calibration windows.
`gru_v2` was calibrated on 216,821 pooled easy, hard and lab windows, `q = 0.00118`.

**Real coverage results:**

| Set | Coverage | Fault / clean windows | Mean width | Pass mark 87-93% |
|---|---|---|---|---|
| Easy, 145,719 test windows | 95.1% | 97.5% / 94.5% | 0.0014 | **Missed** (over-covers) |
| Hard, 159,268 test windows | 86.8% | 88.0% / 86.2% | 0.0015 | **Missed** (under-covers) |
| Lab (`gru_lab`, own 1,819 calibration windows), 2,071 test windows | 88.7% | 66.7% / 89.9% | 0.0014 | Met overall |

Why: one width fitted to a mixture over-covers the easy part and under-covers the hard part (`gru_v1`, calibrated
on easy data only, covered 90.7% on easy). The method was not changed afterwards (T96). On the lab, fault windows (about 5% of
the data) are covered only 66.7% of the time. The interval is nearly a single point because scores sit near 0 or 1:
that is sharpness on a simulator, not certainty. The safety gate's uncertainty check (width at most 0.30) is tested
with an injected wide interval (0.62 escalates). Diagnosis confidence is a separate heuristic, always labelled
"confidence, not calibrated".

---

## 7. Explanation

- **Drivers (occlusion)**: each metric is set back to its baseline to see how much the score drops.
- **Attention strip**: the GRU's last-step attention over the 12 steps, shown as a hint about focus, with a
  disclaimer that it is not an explanation.
- **SHAP on an auxiliary forest**: SHAP (SHapley Additive exPlanations) gives each input feature a share of a
  prediction. It is applied to a separate 60-tree random forest trained on 18 summary features of the same windows,
  **not to the GRU**, and every output says "Explains the auxiliary random forest, not the GRU" (T53).
- **NOTEARS causal graph**: NOTEARS is a method that learns a directed graph of which metric may drive which, with a
  smooth constraint that forbids cycles (h(W) = trace(exp(W∘W)) - d = 0). Settings fixed before the first run: L1
  0.02, edge threshold 0.3, 200 bootstraps, seed 42, run per slice. Physically impossible directions are masked (for
  example latency cannot drive CPU). An edge is kept if it appears in at least half the bootstraps in at least 2 of 3
  slices. Edges are labelled "Plausible, not proven causal". On the simulator data the NOTEARS graph agrees with the
  older correlation graph on only 2 of 6 edges, which is reported as it came out (T83).
- **GraphRAG**: retrieval-augmented generation over a graph. A knowledge graph (built with `networkx`, saved to
  SQLite) holds 30 written incidents (`config/incidents.json`, clearly synthetic) and 29 real lab incidents (from
  train, validation and calibration sessions, never test), linked to fault, component, symptom, action and topology
  nodes. Retrieval picks 3 seed incidents by symptom-signature similarity, adds up to 2 that share at least 2
  observed symptoms, the incident the offline rules cite, and the topology neighbourhood (T84).
- **Topology and localisation**: candidates are the nodes abnormal in the incident. Each is ranked by a weighted sum
  of onset time (earlier is better), magnitude, graph position (how many other abnormal nodes sit downstream of it)
  and local-resource evidence (CPU, memory, PRB, which traffic symptoms cannot explain) (T42). The comparison
  baseline is "the highest-risk node". This matters because in 85 of 180 easy test scenarios a downstream node looks
  worse than the source.

---

## 8. Diagnosis

**Offline rules (default, deterministic).** The fault type comes from z-scores of the root node's metrics against
its quiet baseline, checked in order (T45): PRB ≥ 3 → congestion; memory ≥ 3 and ≥ 0.5 x CPU → VNF degradation;
CPU ≥ 4.5 → CPU overload; packet loss ≥ 6 and above latency → packet loss; latency ≥ 5 → latency spike. No match →
the closest knowledge-base incident with human review requested. Confidence = 0.35 risk + 0.25 rule strength + 0.25
knowledge-base agreement + 0.15 localisation score, labelled "confidence, not calibrated".

**Local reasoner.** An optional local LLM, Ollama `qwen2.5:3b` (about 2 GB, CPU only), temperature 0, seed 42,
JSON-schema constrained output, 90 s budget, at most one retry. It was chosen on development incidents only (8/10
correct, median 29 s). It runs in one background thread so telemetry keeps flowing (T86). The prompt puts all
evidence in a delimited `<untrusted_data>` block and tells the model never to follow instructions inside it (T28,
T58). With `LLM_PROVIDER=auto` (default) it is used when Ollama is running; otherwise the offline rules answer.

**Validation.** Every answer is checked against a strict Pydantic schema (unknown keys rejected): the action must be
in the catalogue, the node in the context, evidence must cite evidence IDs, and the fault type must agree with the
metric rules when they match (T81, T90). A malformed, timed-out or off-catalogue answer becomes the offline diagnosis
with `fallback_reason` shown and human review requested. A well-formed answer that contradicts the telemetry stays
labelled "LLM" but fails validation, so the gate escalates. A reasoner can never lower an action's risk.

**Provisional then confirmed (T95).** As soon as it is safe to name a cause, an offline-rules diagnosis is written to
the audit trail with stage `provisional`; nothing is simulated on it. 15 simulated seconds after the incident opens,
the confirmed diagnosis is written as a second record that names the one it amends. Only the confirmed record can
lead to a simulated action. On the simulator 29 of 29 provisional diagnoses were correct (28 of 28 on hard); on the
lab 5 of 7 were correct.

**Labelling.** Every diagnosis says "LLM: ollama/qwen2.5:3b" or "Offline rules". Hosted providers exist in code
but were **never called** (no key in the repo).

---

## 9. Safety gate and remediation

**The five-action catalogue** (`config/effects.yaml`; all numbers are assumptions):

| Action | Risk | Downtime | Blast scope | Valid for |
|---|---|---|---|---|
| `scale_capacity` | low | 4 s | downstream | congestion, cpu_overload |
| `reroute_slice` | medium | 6 s | downstream | packet_loss, latency_spike, congestion |
| `alternate_path` | low | 2 s | downstream | packet_loss, congestion, latency_spike |
| `migrate_workload` | high | 25 s | node | vnf_degradation, cpu_overload |
| `low_latency_route` | low | 1 s | node | latency_spike, congestion |

**The six checks** (`config/safety.yaml`; a value exactly at its limit passes):

1. **Confidence** ≥ 0.70.
2. **Risk class** must be `low` (the worse of the catalogue's risk and the reasoner's claim).
3. **Blast radius** ≤ 4 nodes. Computed from the topology: "downstream" means the target plus every node that
   depends on it, with router fabric links counting both ways. So `scale_capacity` on `upf_1` touches `upf_1` and
   `app_1` (radius 2); `alternate_path` on `router_1` touches 3 routers, 3 UPFs and 3 apps (radius 9).
4. **Downtime** ≤ 10 s.
5. **Uncertainty**: interval width ≤ 0.30 (reported "not evaluated" if no calibration exists).
6. **Action valid**: the action is an approved response to the diagnosed fault, and the reasoner's output passed
   validation.

Any failure → **escalated to human review**, and the summary states the reason of every failed check.

**Simulation only.** A permitted action is applied to the node's current metrics using the multiplication factors
in `effects.yaml` (for example `scale_capacity` multiplies latency by 0.45) to give before and after values. The
result type is `Literal[True]` for "simulated", so a non-simulated result cannot even be constructed. Nothing ever
touches Open5GS configuration, routes or real resources.

**Audit trail.** `audit_decisions` is append-only: one row per decision (`AUD-0001`, ...) with the diagnosis, action,
decision, reason, all six check results and the simulation. `audit_events` holds the timeline. Nothing is ever
edited; `GET /api/audit/export` returns it all as JSON.

---

## 10. Forecasting and time to breach

The forecast estimates each KPI 1, 3 and 5 minutes ahead with a **damped linear trend** (a straight-line trend that
fades with time constant 1,200 s) over the last 24 samples, using real timestamps. It extrapolates only if both
halves of the window show the trend, and is unavailable when sample spacing is irregular or there are fewer than 12
samples (T54).

**Time to breach** is the estimated time until a KPI crosses its slice's SLA limit. It uses separate fits (T94): a
hinge fit (flat, then a ramp) over the last 60 samples for latency, and a Theil-Sen slope (a robust median-based
line) over the last 24 for packet loss and PRB utilisation. Forecasts are labelled "Estimate"; a suggested preventive
action is a suggestion only.

Results are in section 13. A trend cannot anticipate an abrupt fault. On live lab data the forecast is often
unavailable: about 3 s gaps after late polls block 680 of 1,125 sliding windows (60%).

---

## 11. The app: six pages and the (i) explain layer

A top pill navigation bar has exactly six sections. A persistent incident bar (incident ID, fault, risk, source,
elapsed time) stays on every page, and the source label is always visible in the header. The look is "aurora glass"
(dark violet background, violet accent, rose = fault, amber = warning). Every data component handles loading, empty,
error and disconnected states, and "Reduce motion" is respected.

1. **Dashboard** (`/`): risk hero with mechanism badge and interval, slice cards, fault-injection panel (simulation
   only), recent alerts, live telemetry chart.
2. **Topology and twin** (`/topology`): an isometric 3D view of the 12 nodes (fixed orthographic camera, click to
   select), falling back to a 2D graph if WebGL fails or runs under 20 fps for 3 s;
   node detail and "why this node".
3. **Diagnosis** (`/diagnosis`): root cause with "LLM" or "Offline rules" label, evidence table, retrieved GraphRAG
   context, similar incidents, validation checklist, candidate action, the six-check gate table (value, limit,
   result), and the simulated before/after card or the amber "Escalated to human review" chip.
4. **Intelligence** (`/intelligence`): four tabs: Uncertainty (score, interval, calibration windows; measured coverage per set is on Validation > Offline benchmarks), Causal
   evidence (NOTEARS chain, "plausible relationship"), Forecast (history, dashed projection, SLA line, time to
   breach), Provenance (7-step trace, checkpoint identity, attention strip, metric-change table).
5. **Data sources** (`/sources`): the four source cards, lab Start / Stop / Check buttons, reasoner selection,
   uploads, source health, metric availability, and the Observatory (compares two sources' distributions; divergence
   is not proof of validity).
6. **Validation and audit** (`/audit`): tabs Offline benchmarks (pass-mark table with easy, hard and lab, misses
   shown as missed), Ablations, Live monitoring (never mixed with offline numbers), Incident audit (history with
   filter and Export JSON).

**The (i) explain layer** (T101, T102). One glossary of 73 terms (`frontend/src/explain/glossary.ts`), each with a
definition, why it matters and what it is in this project. (i) icons sit beside labels on all six pages. Live
explanations are fixed templates filled with the incident's own numbers (for example "value 9, limit ≤ 4"), so they
always match the screen. An optional **Rephrase** button, shown only when the local model is selected and running,
asks the model to reword the template; the reply is accepted only if it keeps every figure, adds none, adds no
forbidden claim and keeps every meaning word (such as not, beyond, within, escalated). Otherwise the template stays,
with "Local model text not used, showing template text."

---

## 12. Demos

All three demos use **Offline rules** so every run is the same (`$env:LLM_PROVIDER = "offline"`), and all data is
simulated unless the label says otherwise.

**Demo A: permitted, simulated.** On the Dashboard inject **Congestion** on `upf_1` (severity 0.8). Expected:
within about 20 s an alert raises **INC-001**; Diagnosis shows "UPF congestion at upf_1", label "Offline rules";
action `scale_capacity`; blast radius 2 (`upf_1`, `app_1`); all six checks pass; "Permitted for simulation"; a
**Simulated** before/after card. The audit shows a Provisional and then a Permitted record. Headless:
`uv run --project backend python scripts/demo.py demo_a` (scenario `congestion_upf1`, expected decision `permitted`,
no failed checks).

**Demo B: escalated.** Clear, then inject **Congestion** on `router_1`. Expected: action `alternate_path`; failed
check **Blast radius**; reason "**Blast radius 9 exceeds 4**"; amber "Escalated to human review"; no simulation;
**INC-002**. This arises from the topology, not from a flag. Headless: `scripts/demo.py demo_b` (scenario
`shared_router_fault`).

**Demo C: fallback.** In Data sources click **Open5GS live** with no lab running. Expected: no frames are stored;
after three failed polls the card reads "**Open5GS live: disconnected**" in amber; press "**Switch to simulation (not
live)**" and simulation runs labelled "not live 5G telemetry". The reasoner fallback is the companion case: without
Ollama, or when the model fails, diagnoses are labelled "Offline rules" with the fallback reason shown.

With the real model instead (`npm run e2e:demo`), Demo A was escalated on Risk class because the model rated the
action medium: the gate uses the worse risk claim.

---

## 13. Results

Easy and hard are held-out simulator seeds (9001-9003 and 29001-29003, 183 scenarios each); lab is the 12 held-out
lab sessions. Nothing was tuned on test sets after reading them. Source: docs/FINAL_RESULTS.md and
`results/benchmarks.json`, `lab_eval.json`, `diagnosis_llm.json`, `explain_llm.json`.

| Metric | Result (easy / hard / lab) | Pass mark | Met or missed |
|---|---|---|---|
| Detection F1, temporal GRU | 0.999 / 0.977 / 0.951 | ≥ 0.85 | Met |
| Detection ROC-AUC | 1.000 / 0.989 / 0.979 | ≥ 0.95 | Met |
| False-positive rate | 0.09% / 2.68% / 4.6% | ≤ 5% | Met |
| GRU F1 over the best baseline | +0.013 / +0.031 / −0.007 | ≥ +0.03 | Missed on easy and lab |
| Localisation Top-1 / Top-3 | 1.00/1.00 / 0.63/0.83 / 0.70/1.00 | ≥ 0.80 / ≥ 0.95 | Missed on hard and lab |
| Localisation beats highest-risk baseline (Top-1) | 1.00 vs 0.90 / 0.63 vs 0.56 / 0.70 vs 1.00 | above baseline | Missed on lab |
| Calibration windows | 216,821 (lab 1,819) | ≥ 1,000 | Met |
| Coverage at 90% target | 95.1% / 86.8% / 88.7% | 87% to 93% | Missed on easy and hard |
| Correct cause, offline rules | 30/30 / 30/30 / 6/10 | ≥ 0.80 | Missed on lab |
| Action in catalogue, valid output | 100% / 100% / 7/10 | 100% | Missed on lab |
| Correct cause, local LLM vs rules (40 held-out) | 29/40 vs 36/40 | comparison only | LLM worse than rules |
| Safety gate boundary cases | 40/40 (26 unsafe rejected, 14 safe accepted) | 100% | Met |
| Forecast MAE gain vs persistence, +1/+3/+5 min | +47.2/+30.9/+5.8% (easy) / +36.9/+26.8/+4.2% (hard) | ≥ 10% at each | Missed at +5 min |
| Time to breach within ±60 s | 88% (22/25) / 28% (9/32) | ≥ 70% | Met on fresh easy seeds only |
| Fault injection to alert, median GRU / heuristic | 0/5 s / 5/15 s / 2.5/5 s | ≤ 5 s | Missed on hard (heuristic) |
| Injection to audit p95, first record / decision | 20/25 s / 20/30 s / 25/25 s | ≤ 15 s | Missed |
| UI update after a frame | median 17 ms, p95 26 ms | ≤ 1,000 ms | Met |
| Backend line coverage | safety 100.0%, ingestion 94.2%, scoring 94.1%, rest 95.7% | ≥ 90% / ≥ 70% | Met |
| Failure scenarios (roadmap 16.2) | 10/10 | pass | Met |
| Rephrase with the real local model | 2 of 3 accepted (17.7 s, 3.4 s); 1 rejected for a flipped meaning (1.9 s); injected changed figure rejected; injected hang fell back at 90.4 s | numbers unchanged or template kept | Met |
| Conformance (slides / roadmap / integration / honesty) | 49 PASS 5 FAIL / 43 PASS / 11 PASS / 5 PASS | all PASS | 5 slide-12 labels not built |

"MAE" is mean absolute error; "persistence" means predicting that the last value stays the same. "ROC-AUC" measures
how well scores separate faulty from healthy (1.0 is perfect). "F1" balances precision and recall.

**More detail worth knowing.** Easy-set detection F1: threshold 0.747, heuristic 0.986, GRU 0.999. Lab detection F1:
threshold 0.873, heuristic **0.958**, `gru_v2` 0.938, `gru_lab` 0.951. Reasoner benchmark (40 held-out incidents,
30 simulated + 10 lab): offline rules 36/40 (30/30, 6/10); LLM with full evidence 29/40 (24/30, 5/10), median 27 s,
p95 52 s; without GraphRAG 26/40, without topology 33/40, without causal edges 31/40. The LLM's six simulated misses
(two congestion read as latency spike, four VNF degradations read as CPU overload) all failed validation and were
escalated, so none was acted on. Ablations: topology context raises correct cause and node from 28/30 to 30/30;
retrieved incidents give no accuracy gain (30/30 either way) but change confidence, so the gate permits 13 of 30
instead of 4; without the gate, 26 of 26 unsafe safety cases and 15 of 15 shared-router incidents would have run.

**Honest limitations:**
- The primary demo runs on simulated data, and every remediation is simulated.
- The simulator is far easier than a real network. Hard-set Top-1 localisation falls from 1.00 to 0.63.
- On the lab the heuristic beats the GRU, and lab diagnosis is 6/10.
- Conformal coverage misses its band on easy and hard; on the lab it covers only 66.7% of fault windows.
- The local LLM is worse and slower than the rules. Latency figures for it come from three sittings, one interrupted,
  so its p95 is not a clean measurement.
- The safety gate checks the action, not whether the diagnosis is true: 2 of 10 lab cases were wrong and still
  permitted, for both reasoners.
- Forecasting extends trends and cannot anticipate abrupt faults.
- The decision record (p95 25-30 s) misses the 15 s mark; the faster provisional record is never acted on. Diagnosing
  sooner was tested: at 5 s, 5 of 30 congestion cases were mislabelled, so the 15 s wait was kept (T66).
- 40 reasoner cases and 12 lab test sessions are small samples; one lab session moves a rate by 0.1.
- Safety thresholds are assumptions; the 40 safety cases test that the gate implements its policy, not that the
  policy is right.

---

## 14. Engineering

**Stack.** Backend: Python 3.11, FastAPI, SQLAlchemy 2 + SQLite, Alembic, `uv`, Ruff, pytest, PyTorch 2.5.1 (CPU),
scikit-learn, shap. Frontend: React 18, Vite, strict TypeScript, Tailwind, TanStack Query, Zustand, Recharts,
three.js. Pydantic schemas in `backend/app/schemas/` are the single API contract; TypeScript
types are generated from them (`npm run gen:api`), and `check.py` fails if they drift.

**Tests and counts** (2026-12-07): **589 pytest** tests collected (587 passed, 1 skipped, 1 expected failure, which
is a coverage pass mark that is genuinely missed) and **166 vitest** tests, all passing. Browser end-to-end tests
with Playwright: `e2e`, `e2e:lifecycle` (Demo A and B), `e2e:follow`, `e2e:open5gs`, `e2e:validation`,
`e2e:latency`, `e2e:demo`, `e2e:explain`, `e2e:explain-llm`, `e2e:lab`. `python scripts/check.py` runs ruff check,
ruff format, pytest, API type drift, npm lint, vitest and build; the final run passed all seven steps. Backend line
coverage 95.2% overall. A clean-clone test (`scripts/clean_clone_test.ps1`) cloned the repo, ran only the README
steps and Demo A, and passed on 2026-12-07 ("AUD-0002 scale_capacity permitted and simulated").

**CI.** A GitHub Actions workflow (`.github/workflows/ci.yml`) runs on every push and pull request on Ubuntu: installs
with `uv sync --frozen`, checks the API types and runs `scripts/check.py`. The final commits have not been pushed yet,
so CI on them has not been checked.

**Audits and the bugs they caught.** Every stage ended with an audit. Real problems found and fixed include:
- The Audit page showed invented benchmark numbers as passed results; replaced with "Not measured" (T35).
- A second fault soon after the first was blamed on the first fault's nodes; localisation now ignores earlier
  incidents (T48).
- GRU labelling caused alerts for about 12 ticks after a fault (false-positive rate 15.5%); fixed to 0.0% (T51).
- The first lab model raised false alarms on 84% of healthy ticks; fixed with a bias correction (T78).
- A laptop sleep left the radio link dead while registration looked healthy, spoiling 36 sessions; the lab now
  requires real user data (T79).
- The safety summary hid the blast-radius reason behind a model's risk claim, and uncited model evidence was shown;
  both fixed (T90).
- The live poller skipped slots, and unscored nodes were drawn as "nominal" (T91).
- Windows line endings changed a model file's hash, so Linux CI silently fell back to the heuristic; fixed (T92).
- The rephrase kept "2.0%" but turned "beyond its SLA limit" into "at its SLA limit"; meaning words are now
  checked (T102).
- A test run stalled for over an hour; a 300 s per-test timeout was added (T103).
- The Observatory called a source with 0 stored frames "real Open5GS data"; a browser test counted audit rows too early.

---

## 15. Key decisions and why

- **T0, built from scratch.** No code was copied from an earlier project; the contribution is the student's.
- **T2/T3, one program, one contract.** A FastAPI monolith is simple to install; generated types stop UI drift.
- **T8/T19, offline-first reasoner.** The demo must never depend on network, quota or a key. LLM output is validated
  and never executed.
- **T10, safety thresholds as stated assumptions.** Conservative course policy, all in one config file.
- **T18, scope freeze.** Removed features (Hopfield allocator, cloud export, contextual bandit, multi-round debate)
  are never built.
- **T20/T62, honest sources.** Recorded data is never called live; an unreachable source gives no data, and the
  switch to simulation is a user action.
- **T43/T93, held-out evaluation.** Tuning seeds and test seeds are separate; the hard set was frozen before any
  model saw it.
- **T44, blast radius from topology.** Demo B happens because of the network's structure, not a hard-coded flag.
- **T66, keep the 15 s dwell.** A faster but wrong diagnosis is not an improvement, so the speed target is reported
  as missed.
- **T74/T78, model choice on validation only.** The GRU stays on the lab even though the heuristic tested better.
- **T81, an LLM answer must agree with the telemetry,** otherwise it is escalated, so wrong answers stay visible in
  benchmarks.
- **T85/T89, `qwen2.5:3b` and no further tuning.** Smallest model that was accurate and quick enough; tuning against
  the same confusions would be fitting noise.
- **T95, provisional then confirmed.** Early information without acting on thin evidence.
- **T96, never move a pass mark.** Missed coverage is reported, and the tests are marked expected failures.
- **T100, slide 12 labels reported, not built.** Labels on a schematic slide (link, interface and configuration
  faults, event logs, two extra actions, action success probability, AMF overload) have no counterpart in the roadmap;
  building them means re-training and re-running every benchmark. CONFORMANCE.md lists them as FAIL with steps.

---

## 16. How to run it from a clean clone (Windows PowerShell)

Requirements: Python 3.11, `uv`, Node 20 or newer, Git. The first install downloads the CPU build of PyTorch
(about 200 MB). If PowerShell blocks `npm`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

```powershell
git clone https://github.com/sashank-talapaneni/nexus-5g.git nexus-5g
cd nexus-5g
cd backend; uv sync; uv run alembic upgrade head; cd ..
cd frontend; npm ci; cd ..
copy .env.example .env            # optional; defaults work
python scripts/dev.py             # backend :8000 and frontend :5173
```

Open http://127.0.0.1:5173 and wait for "Live". Health: http://127.0.0.1:8000/api/health; API docs:
http://127.0.0.1:8000/docs. The backend binds to 127.0.0.1 only.

Deterministic demo and checks:

```powershell
$env:LLM_PROVIDER = "offline"; python scripts/dev.py
uv run --project backend python scripts/demo.py demo_a      # in a second window; also demo_b
python scripts/check.py                                     # all tests and checks
cd frontend; npx playwright install chromium; npm run e2e:lifecycle
```

Optional extras: the local reasoner `powershell -ExecutionPolicy Bypass -File scripts\ollama.ps1` (installs Ollama
and pulls `qwen2.5:3b`); the real lab `powershell -ExecutionPolicy Bypass -File scripts\lab\up.ps1` (needs WSL2
Ubuntu, about 10 minutes the first time, about 8 GB free memory), stopped with `scripts\lab\down.ps1`;
`SCORER=heuristic` forces the fallback detector.

---

## 17. Glossary and likely questions

### Glossary

- **Ablation**: removing one part to see how much it helps.
- **AMF**: Access and Mobility Management Function, registers devices (lab only, not scored).
- **Audit trail**: the append-only record of every decision.
- **Baseline**: a simpler method used for comparison.
- **Blast radius**: number of nodes an action would touch, computed from the topology.
- **Calibration set**: held-out data used to set the conformal interval width.
- **Catalogue**: the five approved actions.
- **Conformal prediction (split)**: a method giving intervals with an average coverage target.
- **Coverage**: share of intervals that contain the true label.
- **Easy / hard set**: the original simulator / a noisier version with gaps, drift and overlapping faults.
- **eMBB, URLLC, mMTC**: the three slice types (broadband, low latency, many devices).
- **Escalation**: sending an incident to a human instead of acting.
- **F1**: a score combining precision and recall.
- **gNB**: 5G base station.
- **GraphRAG**: retrieval of similar incidents through a knowledge graph.
- **GRU**: gated recurrent unit, a neural network for sequences.
- **Ground truth**: the known injected fault, node and time.
- **Held-out**: data never used for training or tuning.
- **Heuristic scorer**: noisy-OR of deviations from a rolling baseline.
- **Hysteresis**: 2 ticks to raise an alert, 3 to clear it.
- **Incident**: a group of related alerts, `INC-001` onward.
- **KPI**: key performance indicator, a health measurement.
- **LLM**: large language model; here the local `qwen2.5:3b` through Ollama.
- **Localisation**: finding the node where a fault started.
- **MAE**: mean absolute error.
- **Mechanism**: which method produced a score (`temporal_gru`, `heuristic_fallback`; `mlp_checkpoint` not implemented).
- **NOTEARS**: a method that learns an acyclic directed graph between metrics.
- **Ollama**: a program that runs language models locally.
- **Open5GS**: open-source 5G core software.
- **Persistence baseline**: forecasting that the last value stays the same.
- **Prometheus**: a metrics collection database.
- **PRB**: physical resource block, a unit of radio capacity.
- **Provisional / confirmed record**: early diagnosis never acted on / the 15 s diagnosis that can lead to action.
- **Pydantic**: Python library that validates data against a schema.
- **RAN**: radio access network.
- **ROC-AUC**: how well scores separate faulty from healthy windows.
- **Safety gate**: the six checks every action must pass.
- **Scaler**: stored mean and standard deviation used to standardise inputs.
- **SHAP**: a method that shares a prediction among input features (used on the auxiliary forest).
- **Slice**: a virtual network with its own quality targets.
- **SLA**: the limit a KPI must stay within.
- **Theil-Sen**: a robust line fit using median slopes.
- **Tick**: one 5-second step of telemetry.
- **Time to breach**: estimated time until a KPI crosses its SLA limit.
- **Top-1 / Top-3**: whether the true source node is ranked first / in the first three.
- **UE**: user equipment, a phone or device.
- **UERANSIM**: software that simulates the radio, gNB and phones.
- **UPF**: user plane function, carries user data.
- **VNF degradation**: a virtual network function slowly getting worse.
- **Window**: a node's last 12 readings of the 6 KPIs.
- **WSL2**: Windows Subsystem for Linux, used to run the lab.

### Fifteen likely questions

1. **Is this a real 5G network?** The demo is simulated. A real Open5GS + UERANSIM lab ran on one laptop (45
   recorded sessions, live Demo A on 2026-12-03), with a simulated radio.
2. **Does it fix the network?** No. Every fix is simulated with assumed factors and labelled "Simulated".
3. **Does it predict future faults?** No. It classifies current faults and scores risk; forecasts are trend
   estimates labelled "Estimate".
4. **Did every pass mark pass?** No. The misses are marked "Missed" in the section 13 table with their real values,
   for example coverage 95.1% (easy) and 86.8% (hard), and lab diagnosis 6/10.
5. **Why use rules if you have an LLM?** The rules got 36/40 and the local model 29/40, and the rules are fast.
6. **Was a hosted model like GPT or Claude used?** No. Only the local Ollama model was called; no key is in the repo.
7. **Is the GRU better than simpler methods?** Slightly on the hard set (+0.031 F1), barely on easy (+0.013), and
   worse than the heuristic on the lab (0.951 vs 0.958).
8. **Why keep the GRU on the lab then?** It won on validation data; switching after seeing test results would be
   tuning on the test set.
9. **How reliable is the uncertainty interval?** Coverage is an average: 88.7% overall on the lab but 66.7% on fault
   windows, and outside the band on easy and hard.
10. **Does SHAP explain the GRU?** No. It explains an auxiliary random forest and says so.
11. **Is the NOTEARS graph causal proof?** No. Edges are "plausible, not proven causal".
12. **Why was Demo B rejected?** `alternate_path` on `router_1` would touch 9 nodes, more than the limit of 4.
13. **Can the safety gate stop a wrong diagnosis?** Not always. It checks the action; 2 of 10 lab cases were wrong and
    still permitted.
14. **What happens if the lab or the model is down?** No fake data: the source shows "disconnected" and offers a
    labelled switch to simulation; a failed model answer falls back to the offline rules with the reason shown.
15. **What was not built?** The five slide 12 schematic labels (T100), any hosted model benchmark, and a live-lab
    re-run after the final changes.
