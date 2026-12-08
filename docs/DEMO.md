# Demo script (about 8 minutes, Offline rules)

Everything below uses **Offline rules** as the reasoner, so every step is the same on every run. All data is
simulated unless the source label says otherwise.

## Setup (before the audience arrives)

```powershell
$env:LLM_PROVIDER = "offline"
python scripts/dev.py            # backend :8000 and frontend :5173
```

Open http://127.0.0.1:5173 at 1440 px wide. Check: header pill **Simulation data**, "12 of 12 nodes reporting",
link **Live**. Tick **Reduce motion** in the header if the 3D twin feels slow (or the projector is slow).

- **Reset between demos:** press **Clear faults** in the Fault injection box, then wait until the previous incident
  resolves and the incident bar disappears (or restart `dev.py`). **Clear** in the incident bar only hides the
  incident; the fault keeps running and no new incident opens.
- **Recorded real session:** after you select **Open5GS recorded session** on Data sources it takes about 5 minutes
  before its incident appears. Select it at the start of the session, before presenting, and switch back to
  **Simulation** once its incident is listed (incident numbers then shift by one: Demo A becomes INC-002); or open
  that incident directly with `?incident=<id>`, for example http://127.0.0.1:5173/diagnosis?incident=INC-003.
- Headless rehearsal: `uv run --project backend python scripts/demo.py demo_a` and `demo_b`.

## The six pages, in order

| Time | Page | Do | Say |
|---|---|---|---|
| 0:00 | Dashboard | Point at the hero tiles, slice cards, twin and the `temporal_gru` badge | "This is a simulated 5G core: 3 slices, 12 nodes, 6 measurements each, every 5 s. A GRU scores each node's last 12 readings, and the badge always says which mechanism produced the score." |
| 0:45 | Dashboard | **Demo A**: Fault type **Congestion**, Node **upf_1**, press **Inject fault** | "I inject congestion on a user-plane function. Watch the alert and the incident bar." |
| 1:30 | Topology and twin | Click `upf_1` | "The system ranks where the fault started, not just where it shows, and highlights its neighbours." |
| 2:00 | Diagnosis | Read root cause, evidence rows, the six gate checks, **Permitted for simulation**, `scale_capacity`, the **Simulated** card | "The rules name UPF congestion at upf_1 from the evidence listed here. All six safety checks pass, so the fix is simulated. Nothing real is changed." |
| 3:15 | Dashboard → Diagnosis | **Clear faults** in the Fault injection box, wait for INC-001 to resolve, then **Demo B**: **Congestion** on **router_1** | "Now a fault on a shared router." |
| 3:45 | Diagnosis | Read the amber chip **Escalated to human review** and "Blast radius 9 exceeds 4" | "The fix would touch 9 components, more than the limit of 4. The gate refuses it and sends it to a person. This is the safe rejection." |
| 4:30 | Intelligence | Uncertainty tab (score, interval, calibration windows; coverage per set is on Validation > Offline benchmarks), then Forecast tab | "Each score has a 90% conformal interval. The forecast extends the recent trend. It is an estimate, not a prediction that a fault will happen." |
| 5:15 | Data sources | **Demo C**: click the **Open5GS live** card (no lab running) | "If the real lab is not there, the system says so." |
| 5:45 | Data sources | Wait for **"Open5GS live: disconnected"** (amber), press **Switch to simulation (not live)** | "After three failed polls it stores nothing, turns amber and offers simulation, labelled as not live 5G telemetry." |
| 6:30 | Validation and audit | Incident audit tab: INC-001 (Provisional, then Permitted) and INC-002 (Escalated); then Offline benchmarks | "Every decision is recorded with each check. The pass-mark table shows easy, hard and lab results, including the ones we missed." |
| 7:30 | — | Close | "It detects, explains and only simulates safe fixes. The limits are simulated data and simulated remediation." |

## Where to click (i) and what to say

- **Diagnosis card, (i) beside "Diagnosis"**: "Every term has an (i). This box explains the current value from this incident's own numbers."
- **Blast radius row, (i)** during Demo B: read the Right now line ("value 9, limit ≤ 4"). "The explanation comes from a fixed template, so the numbers always match the screen."
- **Confidence, (i)**: "This is the reasoner's own estimate. It is not calibrated, and the UI says so."
- **GraphRAG card, "How to read this graph"** (below "Most similar past incidents"): use it if someone asks what the
  boxes, numbers and dashed lines mean. "It is supporting evidence for the reasoner, not proof of cause."
- **Validation, (i) beside Precision**: use it if someone asks what a metric means.

With Offline rules there is no Rephrase button. It appears only when the local model is selected and running. It
takes 2 to 18 s, is labelled "local model", and falls back to the template with a warning if the reply changes a
number or a meaning word, or exceeds 90 s (`results/explain_llm.json`).

## If asked

1. **Did you meet every pass mark?** No. Missed: GRU margin over the baseline on easy data (+0.013, target +0.03),
   conformal coverage (95.1% easy, 86.8% hard, target 87-93%), hard localisation Top-1 0.63, forecast +5 min gain
   (5.8%, target 10%), hard time to breach (28%), injection to audit p95 (20 s first record, 25 s decision; target 15 s). They are shown as
   missed on the Offline benchmarks tab.
2. **Why use rules if you have an LLM?** On 40 held-out incidents the local model got 29 right and the rules 36. The
   model's wrong answers failed validation and were escalated, so none was acted on. The rules are the default.
3. **Is this a real 5G network?** The demo is simulated. A real Open5GS and UERANSIM lab was run on this laptop
   (45 recorded sessions, live Demo A on 2026-12-03), and a recorded real session replays with the label "Recorded,
   never live".
4. **Did you use a hosted model like GPT or Claude?** No. Only a local model through Ollama was ever called. No API
   key is in the repository.
5. **How well does the interval cover actual faults?** On the lab, overall coverage is 88.7%, but only 66.7% on fault
   windows, because faults are about 5% of the data. It is an average, not a guarantee for one window.
6. **What is simulated?** The default data, all faults in Demos A and B, and every remediation. Nothing ever
   changes Open5GS configuration, routes or real resources.
