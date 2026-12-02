# Integration map: how the addendum pieces fit into the existing six pages

Rule 1. There are exactly six routes (/, /topology, /diagnosis, /intelligence, /sources, /audit). No new route, no new top-level page, no floating panel, no modal that replaces a page. Every new piece lives in the page and the place named below.
Rule 2. The addendum PDF pages (docs/design/NEXUS-5G-screens-addendum.pdf) show the CHANGED or ADDED areas in context. They are not full replacements. Everything that exists in the current app or in docs/design/NEXUS-5G-screens.pdf and is not listed under REPLACE below stays exactly where it is. If a mock omits something that exists today (for example the digital twin or the alerts table on the Dashboard), keep it.
Rule 3. Reuse the existing components (GlassCard, DenseCard, StatusBadge, MetricTile, IncidentBar, Tabs, DataState, table styles, chip colours, tokens). Do not create a parallel style. New elements must handle loading, empty, error and disconnected states.
Rule 4. Everything is driven by the same state: the selected source, the incident in ?incident=, and the node in ?node=. Switching the source changes every page consistently (header label, incident bar label, chart subtitles, injection panel).
Rule 5. Page content must adapt to the source and the reasoner: a block that only makes sense for one mode is hidden in the other, never shown empty.

## 1. Dashboard (/)
KEEP: hero (incident title, risk number, interval), digital twin slice view with its 3D/2D behaviour, slice cards, recent alerts table, live telemetry chart, healthy state ("All systems nominal").
CHANGE: header source pill and incident bar label follow the selected source (Simulation data, Open5GS live, Open5GS recorded session, Uploaded data). Hero gets a "Real lab fault" chip only when the source is live and a ground-truth record exists. The Fault injection panel stays in the same card and position and becomes source-aware: it states "Acting on: <source>", lists what will run, adds Duration, shows the saved ground-truth ID, and gets the "Real faults, lab only" chip in live mode; in Simulation mode it behaves as today. Telemetry chart subtitle names the source.
ADD: a third bottom-row card "Real versus injected" next to the alerts table and the telemetry chart (three cards on wide screens, stacking below 1280px). Shown only when the source is live and ground truth exists; hidden otherwise.

## 2. Topology and twin (/topology)
KEEP: everything. CHANGE: the node detail panel shows the quality chip (measured, derived, substituted, unavailable) next to every metric; source label as above. ADD: nothing else.

## 3. Diagnosis (/diagnosis)
KEEP: incident summary, recommended action, safety gate result row and the escalated state, simulated before/after outcome card, remediation steps, links to audit.
CHANGE: the diagnosis card gets the reasoner chip ("LLM: ollama/<model>" or "Offline rules"), the schema-valid chip and the not-calibrated confidence label. When the LLM fails the same card shows the amber banner "LLM unavailable, showing Offline rules" and sets requires human review.
REPLACE: the existing evidence / graph-context area is replaced by the "Retrieved context · GraphRAG" graph card and the "Evidence given to the reasoner" table with IDs, as in addendum page 3.
ADD: a collapsible section at the bottom of the page "How this diagnosis was produced" containing the "reasoner receives and returns" and "reasoner chain" cards, collapsed by default.

## 4. Intelligence (/intelligence)
KEEP: the four tabs (Uncertainty, Causal evidence, Forecast, Provenance) and their order.
REPLACE: the content of the Causal evidence tab with the NOTEARS view of addendum page 4 (graph, edges table, comparison with the correlation graph, method and priors, per-slice runs, cross-slice voting, how the diagnosis uses it), always labelled "Plausible, not proven causal".
CHANGE: Uncertainty tab shows coverage and interval width for Simulation (easy), Simulation (hard) and Lab data; Forecast tab shows the updated method and results with the abrupt-fault caveat; Provenance tab shows the reasoner (provider and model) and the NOTEARS settings in the trace.

## 5. Data sources (/sources)
REPLACE: the current layout with addendum page 1, which contains the four source cards (selection is the source selector), the lab status card with Start lab / Stop lab / Check lab, the metric availability table, the Observatory, both upload zones, source health, and the new Diagnosis reasoner card. Keep any existing control that is not on the mock (for example the hosted-provider key status) inside the Diagnosis reasoner card.
Lab controls call the real lab scripts through the backend. Start, stop and check never run shell commands built from user input; they run fixed, allow-listed scripts only (T28).

## 6. Validation and audit (/audit)
KEEP: the four tabs (Offline benchmarks, Ablations, Live monitoring, Incident audit) and the existing incident history and decisions table with filter and Export JSON.
REPLACE: Offline benchmarks tab content with addendum page 5: the benchmark table (Simulation easy, Simulation hard, Lab data, Status), the diagnosis benchmark table, the forecast table, the safety gate benchmark and the "where each number comes from" card.
CHANGE: Ablations tab shows the ablation tables; Live monitoring shows the performance numbers (throughput, latencies, CPU, memory, UI update latency). Incident audit tab keeps its table and gains a Source column, a Reasoner column, and, when a provisional diagnosis was used, two linked rows (provisional and confirmed) for the same incident.

## Demo flow (must work as one story)
Demo A on the live lab, with the recorded real capture as the fallback: Data sources (lab running, source selected) -> Dashboard (inject real UPF congestion) -> incident bar appears and follows you -> Topology (upf_1 highlighted) -> Diagnosis (LLM diagnosis, GraphRAG context, safety gate passes, simulated outcome) -> Intelligence (NOTEARS edge used as evidence, interval) -> Validation and audit (decision stored with source and reasoner).
Demo B: Dashboard (inject a shared-router fault) -> Diagnosis (escalated, failing check named) -> audit entry.
Demo C: stop the LLM and repeat Demo A to show the fallback label and banner.
