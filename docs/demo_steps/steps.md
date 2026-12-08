# NEXUS-5G demo walkthrough: step-by-step screenshots

Captured 2026-12-09 at 1440x900 with Playwright, following [DEMO_GUIDE.md](../DEMO_GUIDE.md) Part 4 in order.
App started with `uv run python scripts/dev.py`, `LLM_PROVIDER=offline` (diagnoses say **Offline rules**),
Simulation source for the scripted part, a fresh database (so incidents start at INC-001), Ollama stopped.
Reduce motion was ticked (DEMO_GUIDE Part 3, step 6). The combined PDF is
[NEXUS5G_demo_walkthrough.pdf](NEXUS5G_demo_walkthrough.pdf).

Differences from DEMO_GUIDE.md found while capturing:

- **Demo B reset (Step 5).** The guide says press **Clear** in the incident bar. That button only deselects the
  incident; the upf_1 fault keeps running for its 300 s, and no new incident opened for router_1 within 60 s.
  Use **Clear faults** in the Fault injection card, wait until INC-001 resolves and the bar disappears, then
  inject on router_1 (step 08 below).
- **Recorded session.** The recording needs about 5 minutes at normal speed before its UPF congestion raises
  an incident, and the incident bar did not switch to it by itself (step 18).
- **Known limits.** The Validation and audit page has no section named "Known limits"; the misses are shown
  in the pass-mark table instead (step 19).

## 01. Dashboard

![01_dashboard_before_fault.png](01_dashboard_before_fault.png)

- **Click:** Open http://127.0.0.1:5173 (the app opens on Dashboard). Tick Reduce motion in the header.
- **On screen:** Dashboard (top pill nav) · Reduce motion (checkbox) · header pill Simulation data · link status Live
- **What appears:** No active incident, "All systems nominal", "12 of 12 nodes reporting", highest risk 0.00 with the temporal_gru badge and Calibrated chip, three healthy slice cards (eMBB, URLLC, mMTC), the 3D digital twin.
- **Say:** "This is a simulated 5G core with 3 slices and 12 nodes reporting 6 measurements every 5 s; a GRU scores each node and the temporal_gru badge always says which mechanism produced the score."

## 02. Dashboard

![02_fault_injection_box.png](02_fault_injection_box.png)

- **Click:** Scroll to the Fault injection card. Set Fault type, Node and Severity; leave Duration at 300 s. Do not press Inject yet.
- **On screen:** Fault injection card · Fault type = Congestion · Node = upf_1 · Duration = 300 s · Severity slider = 0.8 · Inject fault
- **What appears:** Chip Simulation only, "Acting on: Simulation", and the plan box "What will run: Simulated congestion generator on upf_1, severity 0.8, for 300 s".
- **Say:** "For Demo A I inject congestion on a user-plane function, upf_1, at severity 0.8; the panel says exactly what will run and that it is simulation only."

## 03. Dashboard

![03_incident_banner_INC-001.png](03_incident_banner_INC-001.png)

- **Click:** Press Inject fault, then scroll back to the top.
- **On screen:** Inject fault (violet button) · incident bar INC-001
- **What appears:** Within seconds the incident bar shows INC-001 UPF congestion at upf_1 (eMBB), Risk 1.00, temporal_gru, Calibrated, Simulated. The progress chips read Detected > Diagnosed > Safety gate > Action simulated, and the hero tiles switch to upf_1's values.
- **Say:** "The alert fires, the persistent incident bar shows INC-001, and the pipeline has already detected, diagnosed, checked and simulated the fix."

## 04. Topology and twin

![04_topology_twin_upf_1.png](04_topology_twin_upf_1.png)

- **Click:** Click Topology and twin in the top nav, then click upf_1 (in the twin or in the ranked-source table below it).
- **On screen:** Topology and twin (nav) · 3D isometric / 2D graph toggle · node upf_1
- **What appears:** The twin with upf_1 marked "fault · ranked source" and its neighbours highlighted (4 faults, 1 warning); the node-detail panel for upf_1 with CPU, memory, latency, packet loss, throughput and PRB, each marked "measured", plus Active incident INC-001 · ranked source.
- **Say:** "The system ranks where the fault started, not just where it shows: upf_1 is the ranked source and its neighbours are only affected."

## 05. Diagnosis

![05_diagnosis_demo_a_cause_evidence.png](05_diagnosis_demo_a_cause_evidence.png)

- **Click:** Click Diagnosis in the top nav.
- **On screen:** Diagnosis (nav) · label Offline rules · Action: scale_capacity · In approved catalogue
- **What appears:** Diagnosis card: suspected component upf_1, probable fault "UPF congestion at upf_1 (eMBB)", Offline rules, Confidence 0.90 (not calibrated), Action scale_capacity in the approved catalogue, the supporting evidence rows, the GraphRAG retrieved-context graph and the numbered evidence table (E1 to E17).
- **Say:** "The offline rules name UPF congestion at upf_1 from the numbered evidence listed here, and the proposed action comes from the approved catalogue."

## 06. Diagnosis

![06_diagnosis_demo_a_safety_outcome.png](06_diagnosis_demo_a_safety_outcome.png)

- **Click:** Scroll down on Diagnosis to the Safety gate.
- **On screen:** Safety gate · chip Permitted for simulation · Estimated outcome · Simulated, not a real change
- **What appears:** All six checks pass: Confidence 0.897 >= 0.70, Risk class low, Blast radius 2 <= 4, Downtime 4 s <= 10 s, Uncertainty 0.001 <= 0.30, Action valid yes. Candidate action scale_capacity (Simulated only) and the Estimated outcome table, e.g. latency 33.9 ms to 15.3 ms.
- **Say:** "All six safety checks pass, so the fix is simulated and the before/after is an estimate; nothing real is changed."

## 07. Diagnosis

![07_diagnosis_info_popover.png](07_diagnosis_info_popover.png)

- **Click:** Scroll back to the top and click the (i) beside the word Diagnosis.
- **On screen:** (i) icon next to Diagnosis
- **What appears:** Popover "Diagnosis" with "Why it matters here", "In this project" and a "Right now" paragraph that explains this incident in plain words (symptoms, top SHAP features, learned edges, gate result). Press Esc to close it.
- **Say:** "Every term has an (i) that explains it in plain language and, for this incident, says exactly why the system reached this answer."

## 08. Dashboard

![08_demo_b_before_inject_router_1.png](08_demo_b_before_inject_router_1.png)

- **Click:** Click Dashboard. In the Fault injection card press Clear faults and wait until the incident bar is gone (INC-001 resolves). Then set Node = router_1 (Fault type Congestion, Severity 0.8). Do not press Inject yet.
- **On screen:** Dashboard (nav) · Clear faults · Node = router_1 · Fault type = Congestion · Severity 0.8
- **What appears:** No incident bar, all slices healthy, "Cleared 1 fault." under the buttons, recent alerts for INC-001 marked cleared, and the plan "Simulated congestion generator on router_1, severity 0.8, for 300 s".
- **Say:** "Now Demo B: the same kind of fault, but on a shared router."

## 09. Dashboard

![09_demo_b_incident_banner_INC-002.png](09_demo_b_incident_banner_INC-002.png)

- **Click:** Press Inject fault and scroll to the top.
- **On screen:** Inject fault · incident bar INC-002
- **What appears:** Incident bar INC-002 Router congestion at router_1 (shared fabric, slices URLLC, eMBB, mMTC) with the amber Escalated chip. The progress chips end in "! Escalated to human review", and all three slices show Fault.
- **Say:** "A shared router touches every slice, and this time the pipeline stops at the gate and escalates."

## 10. Diagnosis

![10_demo_b_diagnosis_escalated.png](10_demo_b_diagnosis_escalated.png)

- **Click:** Click Diagnosis and scroll to the Safety gate.
- **On screen:** Diagnosis (nav) · Safety gate · chip Escalated to human review
- **What appears:** Amber line "Blast radius 9 exceeds 4: the action would touch app_1, app_2, app_3, router_1, router_2, router_3, upf_1, upf_2, upf_3. Escalated to human review. Failing check: Blast radius. Nothing is simulated." Blast radius 9 vs <= 4 shows Fail. Candidate action alternate_path, and there is no Estimated outcome card.
- **Say:** "The fix would touch 9 components, more than the limit of 4, so the gate refuses it and hands it to a person; this is the safe rejection."

## 11. Diagnosis

![11_demo_b_blast_radius_popover.png](11_demo_b_blast_radius_popover.png)

- **Click:** Click the (i) on the Blast radius row of the Safety gate.
- **On screen:** (i) icon next to Blast radius
- **What appears:** Popover "Blast radius check": it must be 4 or fewer, counted from the topology graph. "Right now: Blast radius fails: value 9, limit <= 4" lists the nine components. Press Esc to close it.
- **Say:** "Three routers, three UPFs and three apps: the popover shows exactly which nine components the action would have touched."

## 12. Intelligence

![12_intelligence_uncertainty.png](12_intelligence_uncertainty.png)

- **Click:** Click Intelligence in the top nav; the Uncertainty tab opens first.
- **On screen:** Intelligence (nav) · Uncertainty (tab)
- **What appears:** Node scored router_1, point estimate 1.000, 90% interval 1.00 to 1.00 and 216,821 calibration windows, with the note "Not a guarantee. Measured coverage is on Validation > Offline benchmarks." The coverage per set (easy, hard, lab) is shown in step 19.
- **Say:** "Each score carries a 90% split-conformal interval calibrated on held-out windows; how often it really covers the answer is measured per set on the Validation page."

## 13. Intelligence

![13_intelligence_forecast.png](13_intelligence_forecast.png)

- **Click:** Click the Forecast tab.
- **On screen:** Forecast (tab) · chip Estimate
- **What appears:** "Forecast for router_1" with the chip Estimate: measured latency (solid), dashed projection to +5 min and the dotted amber eMBB SLA line at 50 ms. Below are the projection table and the slice SLA checks (no breach projected).
- **Say:** "The forecast extends the recent trend; it is labelled an estimate, not a prediction that a fault will happen."

## 14. Intelligence

![14_intelligence_causal_graph.png](14_intelligence_causal_graph.png)

- **Click:** Click the Causal evidence tab.
- **On screen:** Causal evidence (tab) · chip Plausible, not proven causal
- **What appears:** "Learned metric graph · NOTEARS" with six metrics and weighted edges (e.g. cpu to memory 0.72); abnormal metrics are outlined in rose. The Edges table gives weight and stability; the comparison with the correlation graph shows 2/6 agreement.
- **Say:** "This graph is learned from data with NOTEARS and is labelled plausible, not proven causal; it is supporting evidence for the diagnosis."

## 15. Data sources

![15_demo_c_open5gs_live_disconnected.png](15_demo_c_open5gs_live_disconnected.png)

- **Click:** Click Data sources in the top nav, then click the Open5GS live card (the lab is not running). Wait for three failed polls.
- **On screen:** Data sources (nav) · Open5GS live card · header pill Open5GS live: disconnected · Switch to simulation (not live)
- **What appears:** Header pill "Open5GS live: disconnected" in amber. The Open5GS live card shows Disconnected: "Prometheus ... is unreachable ... No frames are being stored and nothing is substituted." Lab status says "The lab is down", and Metric availability says "No frames stored for this source yet".
- **Say:** "Demo C: if the real lab isn't there, the system says so, stores nothing and substitutes nothing."

## 16. Data sources

![16_demo_c_switched_to_simulation.png](16_demo_c_switched_to_simulation.png)

- **Click:** Press Switch to simulation (not live) on the Open5GS live card.
- **On screen:** Switch to simulation (not live)
- **What appears:** Simulation card "Degraded · selected" with "Fallback: Open5GS live was unavailable. This is simulated data, not live 5G telemetry" and the chip "Fallback: not live telemetry". The header pill is back to Simulation data, and Metric availability shows the Simulation data rows as measured.
- **Say:** "Switching back is the user's choice, and the fallback stays labelled as simulated, never as live 5G telemetry."

## 17. Data sources

![17_data_sources_recorded_session.png](17_data_sources_recorded_session.png)

- **Click:** Click the Open5GS recorded session card and wait about 5 minutes for the replay to reach its UPF congestion (the capture is 56 samples at 5 s, replayed in a loop).
- **On screen:** Open5GS recorded session card · chips Real capture and Recorded, never live · header pill Open5GS recorded session
- **What appears:** The recorded card is selected ("Real capture, 2026-12-03T06:05:35Z. 56 samples at 5 s, replayed in a loop. Recorded, never live.", with Last frame). Metric availability shows per-KPI quality (measured, derived, substituted), and the Observatory compares the recording with the simulation shadow.
- **Say:** "This is a real capture from our Open5GS lab replayed through the same pipeline; every value says whether it was measured, derived or substituted, and it is never called live."

## 18. Diagnosis

![18_recorded_session_demo_a_diagnosis.png](18_recorded_session_demo_a_diagnosis.png)

- **Click:** When the recording raises its incident (INC-003), click Diagnosis. If the incident bar still shows INC-002, open http://127.0.0.1:5173/diagnosis?incident=INC-003.
- **On screen:** Diagnosis (nav) · incident bar INC-003 · Open5GS recorded session
- **What appears:** Incident bar INC-003 UPF congestion at upf_1 (eMBB), source Open5GS recorded session. The diagnosis says "UPF congestion at upf_1 (eMBB)", Offline rules, Confidence 0.88, Action scale_capacity in approved catalogue, gate Permitted for simulation, and evidence from the real capture.
- **Say:** "Demo A re-run on real recorded lab data reaches the same answer: UPF congestion at upf_1, scale_capacity, permitted for simulation."

## 19. Validation and audit

![19_validation_pass_mark_table.png](19_validation_pass_mark_table.png)

- **Click:** Click Data sources > Simulation card to return to simulation, then click Validation and audit; the Offline benchmarks tab opens first.
- **On screen:** Validation and audit (nav) · Offline benchmarks (tab) · Detection, localisation and calibration
- **What appears:** The pass-mark table with Target, Simulation (easy), Simulation (hard), Lab data and Status. Passes are green, partial passes amber (e.g. "Pass on hard set only") and misses rose (e.g. "Missed on hard and lab sets" for localisation, "Missed" for the 15 s audit time, "Missed at +5 min on fresh seeds").
- **Say:** "Every pass mark is shown on the easy, hard and lab sets, and the ones we missed stay marked as missed."

## 20. Validation and audit

![20_validation_benchmark_tables.png](20_validation_benchmark_tables.png)

- **Click:** Scroll down on Offline benchmarks.
- **On screen:** Diagnosis benchmark · Forecast versus last-value baseline · Safety gate benchmark · Where each number comes from
- **What appears:** Diagnosis benchmark (Offline rules 0.90 correct cause, 30/30 simulated and 6/10 lab, vs LLM variants), forecast vs last-value baseline, safety gate benchmark (40/40 boundary cases, 26/26 unsafe rejected, 14/14 safe accepted) and the result files each number is read from.
- **Say:** "The offline rules beat the local LLM on correct cause, the gate rejected every unsafe case, and every number on this page is read from a stored result file."

## 21. Validation and audit

![21_audit_trail.png](21_audit_trail.png)

- **Click:** Click the Incident audit tab.
- **On screen:** Incident audit (tab) · Incident history and decisions · Filter: all faults · All decisions · Export JSON
- **What appears:** INC-001 Provisional, no action, then Permitted (confirmed, amends AUD-0001); INC-002 Escalated with "Blast radius 9 exceeds 4 ..."; INC-003 (Open5GS recorded) Provisional then Permitted. Below is the audit record with every check and the event timeline.
- **Say:** "Every decision is recorded with each check, its reasoner and its data source, so any incident can be traced end to end; it detects, explains and only simulates safe fixes."
