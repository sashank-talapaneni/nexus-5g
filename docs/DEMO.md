# Demo package

Three demos plus an offline fallback. All use simulated data unless stated. Start with
`python scripts/dev.py` and open http://127.0.0.1:5173. Reset between demos with **Clear faults** on the
Dashboard (or restart). Timings are simulation time unless marked wall clock; the app runs one tick per 5 s
of simulated time in real time, so allow about 20 s.

## Which reasoner is answering

If Ollama is running, the app uses the local model automatically and Diagnosis says `LLM: ollama/<model>`. It
usually answers in 15 to 35 seconds on a CPU laptop (benchmark median 27 s, slowest 86 s during a run that later
froze the laptop), and the answer can differ from run to run. In the browser walkthrough of 2026-12-07 the safety gate
**escalated** Demo A on Risk class instead of permitting it; in other runs it was permitted. On the held-out benchmark
the model is weaker than the rules (29/40 against 36/40). Some of the benchmark's latency figures come from an
interrupted run (EVALUATION_REPORT 18).

**For a presentation that must follow the steps below exactly**, choose **Offline rules** in Data sources first (or
start with `$env:LLM_PROVIDER="offline"`). Show the model afterwards as a second pass. To show the fallback, quit
Ollama and inject another fault. The scripted checks (`scripts/demo.py`) switch to the rules themselves.

## Explaining terms with the (i) icons

Every technical term and key number has a small **(i)** icon next to its label (Stage 11, T101). Click it, or
Tab to it and press Enter, to open a short explanation: what the term means, why it matters on this screen, and what
it is in this project (simulated or real). Esc or a click outside closes it. On the Diagnosis card, the safety gate
decision, each gate check, confidence, the interval and the forecast, the popover also has a **Right now** box that
explains the current value from the incident's own numbers, for example "Blast radius fails: value 9, limit ≤ 4".
That text comes from fixed templates. When the local model is selected and running, the box shows a **Rephrase with
local model** button. It only runs when you press it, can take up to 90 s, is labelled "local model", and falls back
to the template text if the model fails or changes a number. With Offline rules the button is not shown.

## Demo A: UPF congestion, permitted and simulated

Headless check: `uv run --project backend python scripts/demo.py demo_a` (expects the outcome below, exit 0).

1. Dashboard: all nominal, source label "Simulation data", mechanism badge `temporal_gru`.
2. Fault injection panel: fault **Congestion**, node **upf_1**, severity **0.8**, press **Inject fault**.
3. Expected: an alert for `upf_1`, then incident **INC-001** in the incident bar (about 0 to 5 s after the
   injection); the twin highlights `upf_1` in rose and its neighbours.
4. About 20 s after injection open **Diagnosis**. Expected: root cause **"UPF congestion at upf_1 (eMBB)"**,
   label **Offline rules**, "confidence, not calibrated", evidence rows (PRB utilization, latency, ...) with
   source tags, three similar knowledge-base incidents.
5. Safety gate: six rows (Confidence, Risk class, Blast radius 2 (limit 4), Downtime 4 s (limit 10 s),
   Uncertainty, Action valid), all passed, chip **Permitted for simulation**.
6. Candidate action **scale_capacity**; the before and after card is labelled **Simulated**.
7. **Validation and audit**: two linked records for INC-001. `AUD-0001` is **Provisional, no action** (the early
   diagnosis, T95); `AUD-0002` is **Permitted** and says it amends `AUD-0001`, with the six check results. The
   record card lists both entries and what changed.

## Demo B: shared router fault, safe rejection

Headless: `uv run --project backend python scripts/demo.py demo_b`.

1. Clear the previous fault. Inject **Congestion** on **router_1**, severity **0.9**.
2. Expected: incident opens at the router; Diagnosis shows the router as the source.
3. Safety gate: **Blast radius 9 (limit 4): failed**. Summary starts "Blast radius 9 exceeds 4: the action
   would touch router_1, router_2, router_3, upf_1, upf_2, upf_3, app_1, app_2, app_3". The chip is amber
   **Escalated to human review**, the outcome card is hidden, nothing is simulated.
4. Audit page: a provisional entry and then decision **Escalated**, failed check Blast radius, event
   `escalated_to_human`.

## Demo C: Open5GS pathway (live if available, otherwise recorded)

1. Data sources, click the card **Open5GS recorded session** (the cards are the source selector). Expected
   header pill: **"Open5GS recorded session"**, card chips **Real capture** and **Recorded, never live**. The
   committed capture is a real lab session with a UPF congestion in it; it replays through the live mapping
   code and raises its own incident on `upf_1`. The label never says live. Metric availability shows which
   metrics are derived or substituted. Fault injection is disabled on a recording.
2. With the lab (docs/LAB_SETUP.md): start it (`scripts\lab\up.ps1`), choose **Open5GS live**, wait about two
   minutes for a healthy baseline, then inject **Congestion** on `upf_1` from the Dashboard. These are real
   faults inside the lab; remediation stays simulated. Fault to alert was 6 s in one recorded run and 37 s in
   the other (`docs/evidence/lab_live_demo.json`), so do not promise a time.
3. Failure path (works without a lab): choose Open5GS live with nothing listening. After three failed polls
   the card reads **"Open5GS live: disconnected"**, the pill is amber and no frames are stored. Press
   **Switch to simulation (not live)**: simulation resumes and is labelled "not live 5G telemetry".

## Offline fallback demo (no network, no checkpoint, no LLM)

This is the path when Ollama is not running: the diagnosis provider is the offline rules. To show the fallbacks:

1. Heuristic scoring: `$env:SCORER="heuristic"; python scripts/dev.py`. Expected: mechanism badge
   **heuristic_fallback** everywhere, "Calibration unavailable" instead of an interval, and Demo A still
   works end to end (the uncertainty check reads "not evaluated").
2. LLM unavailable: start with the model, then quit Ollama and inject a fault. Diagnosis shows
   **Offline rules**, the amber banner "LLM unavailable, showing Offline rules" with the reason, and human review.
3. Recorded replay: Demo C step 1 needs no lab.
4. Browser without WebGL: add `?twin=2d`; the 2D topology is a full page, so the demo never depends on 3D.

## Presenter script (3 minutes)

Dashboard (10 s) -> inject UPF congestion (Demo A, 40 s) -> Diagnosis walk through evidence and the six
checks (60 s) -> inject router fault (Demo B, 30 s) -> read the rejection reason aloud -> Validation and
audit: the pass-mark table with easy, hard and lab columns, including the misses (30 s). State the limits:
simulator data, simulated remediation.
